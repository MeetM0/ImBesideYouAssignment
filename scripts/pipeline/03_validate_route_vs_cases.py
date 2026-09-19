"""
For every continuous stretch a session spends at one (port, route) (bounded by
browser_navigation events), count how many DISTINCT ground-truth case executions
(from gt.jsonl) actually overlap that stretch in time.

If route-visits almost always contain exactly 1 case execution, (port, route) alone
is sufficient granularity for segmentation. If route-visits often contain 2+ case
executions, we need a finer within-route splitting step (e.g. based on case-ID
text changes, paste bursts, etc.) on top of the route-level boundaries.

Usage:
    python3 scripts/pipeline/03_validate_route_vs_cases.py --data-root task-mining-data/AI_Engineer/dataset_a
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import orjson
from tqdm import tqdm


def parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def load_gt_case_timeline(session_dir: Path):
    """Parse gt.jsonl into a list of (start, end, process_code, case_id) intervals."""
    gt_path = session_dir / "gt.jsonl"
    if not gt_path.exists():
        return []

    starts = []  # (ts, process_code, case_id)
    with open(gt_path, "rb") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = orjson.loads(line)
            except Exception:
                continue
            if rec.get("event") == "process_started":
                ts = rec.get("ts_utc")
                code = rec.get("process_code")
                case_id = rec.get("case_id")
                if ts and case_id:
                    # skip exact consecutive duplicates (known gt.jsonl quirk)
                    if starts and starts[-1][1] == code and starts[-1][2] == case_id:
                        continue
                    starts.append((parse_iso(ts), code, case_id))

    starts.sort(key=lambda x: x[0])

    intervals = []
    for i, (ts, code, case_id) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else ts.replace(year=ts.year + 1)  # open-ended for last
        intervals.append((ts, end, code, case_id))
    return intervals


def load_route_runs(session_dir: Path):
    """Build (start, end, port, route) runs from browser_navigation events across all chunks."""
    navs = []  # (ts, port, route)

    chunk_dirs = sorted(p for p in session_dir.iterdir() if p.is_dir() and p.name.startswith("chunk_"))
    for chunk_dir in chunk_dirs:
        events_path = chunk_dir / "events.jsonl"
        if not events_path.exists():
            continue
        with open(events_path, "rb") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = orjson.loads(line)
                except Exception:
                    continue
                if e.get("event_type") != "browser_navigation":
                    continue
                ts_iso = e.get("timestamp_iso")
                ctx = e.get("context") or {}
                tab = ctx.get("active_browser_tab") or {}
                url = tab.get("url") or ""
                if not ts_iso or "#/" not in url:
                    continue
                parsed = urlparse(url)
                port = parsed.port
                route = url.split("#/")[-1]
                navs.append((parse_iso(ts_iso), port, route))

    navs.sort(key=lambda x: x[0])

    runs = []
    for i, (ts, port, route) in enumerate(navs):
        end = navs[i + 1][0] if i + 1 < len(navs) else ts.replace(year=ts.year + 1)
        runs.append((ts, end, port, route))
    return runs


def overlaps(a_start, a_end, b_start, b_end) -> bool:
    return a_start < b_end and b_start < a_end


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=str, required=True)
    args = parser.parse_args()

    data_root = Path(args.data_root)
    session_dirs = sorted(p for p in data_root.iterdir() if p.is_dir() and p.name.startswith("ses_"))

    distinct_case_count_per_run = Counter()  # 1, 2, 3+ -> count of runs
    total_runs = 0
    sessions_with_no_nav = 0
    sessions_with_no_gt = 0

    examples_multi_case = []  # save a few for manual inspection

    for session_dir in tqdm(session_dirs, desc="Validating sessions"):
        case_intervals = load_gt_case_timeline(session_dir)
        if not case_intervals:
            sessions_with_no_gt += 1
            continue

        route_runs = load_route_runs(session_dir)
        if not route_runs:
            sessions_with_no_nav += 1
            continue

        for run_start, run_end, port, route in route_runs:
            overlapping_cases = set()
            for c_start, c_end, code, case_id in case_intervals:
                if overlaps(run_start, run_end, c_start, c_end):
                    overlapping_cases.add(case_id)

            n = len(overlapping_cases)
            bucket = str(n) if n <= 3 else "4+"
            distinct_case_count_per_run[bucket] += 1
            total_runs += 1

            if n >= 2 and len(examples_multi_case) < 10:
                examples_multi_case.append({
                    "session": session_dir.name,
                    "port": port,
                    "route": route,
                    "run_start": run_start.isoformat(),
                    "run_end": run_end.isoformat(),
                    "case_ids": sorted(overlapping_cases),
                })

    print("\n" + "=" * 70)
    print("ROUTE-RUN vs GROUND-TRUTH-CASE OVERLAP REPORT")
    print("=" * 70)
    print(f"\nSessions skipped (no gt.jsonl): {sessions_with_no_gt}")
    print(f"Sessions skipped (no browser_navigation events): {sessions_with_no_nav}")
    print(f"\nTotal route-runs analyzed: {total_runs}")
    print("\nDistribution of distinct ground-truth cases per route-run:")
    for bucket in ["0", "1", "2", "3", "4+"]:
        count = distinct_case_count_per_run.get(bucket, 0)
        pct = 100 * count / total_runs if total_runs else 0
        print(f"  {bucket:>3} case(s): {count:5d} runs  ({pct:5.1f}%)")

    if examples_multi_case:
        print("\n" + "-" * 70)
        print("Example route-runs containing 2+ distinct cases (for manual inspection):")
        for ex in examples_multi_case:
            print(f"\n  session={ex['session']}  port={ex['port']}  route={ex['route']}")
            print(f"    run: {ex['run_start']} -> {ex['run_end']}")
            print(f"    case_ids: {ex['case_ids']}")


if __name__ == "__main__":
    main()
