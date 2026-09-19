"""
For each route-run (continuous stretch at one (port, route), bounded by
browser_navigation events), find every gt.jsonl record whose ts_utc falls inside
that window, plus the single gt record immediately preceding it (to capture
whatever case was active when the run began). Collect the distinct case_id
values from current_process context directly -- no interval reconstruction,
no assumptions about when a process "ends".

Usage:
    python3 scripts/pipeline/04_validate_route_vs_cases_v2.py --data-root task-mining-data/AI_Engineer/dataset_a
"""

import argparse
import bisect
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import orjson
from tqdm import tqdm


def parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def load_gt_records(session_dir: Path):
    """Return a time-sorted list of (ts, case_id) for every gt.jsonl line that has a case_id."""
    gt_path = session_dir / "gt.jsonl"
    if not gt_path.exists():
        return []

    records = []
    with open(gt_path, "rb") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = orjson.loads(line)
            except Exception:
                continue
            ts = rec.get("ts_utc")
            case_id = rec.get("case_id") or rec.get("task_id")  # task_started uses task_id == case_id in this schema
            if ts and case_id:
                records.append((parse_iso(ts), case_id))

    records.sort(key=lambda x: x[0])
    return records


def load_route_runs(session_dir: Path):
    navs = []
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
                navs.append((parse_iso(ts_iso), parsed.port, url.split("#/")[-1]))

    navs.sort(key=lambda x: x[0])

    runs = []
    for i, (ts, port, route) in enumerate(navs):
        end = navs[i + 1][0] if i + 1 < len(navs) else ts.replace(year=ts.year + 1)
        runs.append((ts, end, port, route))
    return runs


def cases_in_window(gt_times, gt_case_ids, run_start, run_end):
    """Distinct case_ids from gt records in [run_start, run_end), plus the one immediately before run_start."""
    lo = bisect.bisect_left(gt_times, run_start)
    hi = bisect.bisect_left(gt_times, run_end)

    cases = set(gt_case_ids[lo:hi])
    if lo > 0:
        cases.add(gt_case_ids[lo - 1])  # carry-in: whatever was active entering this run
    return cases


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=str, required=True)
    args = parser.parse_args()

    data_root = Path(args.data_root)
    session_dirs = sorted(p for p in data_root.iterdir() if p.is_dir() and p.name.startswith("ses_"))

    distinct_case_count_per_run = Counter()
    total_runs = 0
    examples_multi_case = []

    for session_dir in tqdm(session_dirs, desc="Validating sessions"):
        gt_records = load_gt_records(session_dir)
        if not gt_records:
            continue
        gt_times = [r[0] for r in gt_records]
        gt_case_ids = [r[1] for r in gt_records]

        route_runs = load_route_runs(session_dir)
        if not route_runs:
            continue

        for run_start, run_end, port, route in route_runs:
            cases = cases_in_window(gt_times, gt_case_ids, run_start, run_end)
            n = len(cases)
            bucket = str(n) if n <= 3 else "4+"
            distinct_case_count_per_run[bucket] += 1
            total_runs += 1

            if n >= 2 and len(examples_multi_case) < 12:
                examples_multi_case.append({
                    "session": session_dir.name, "port": port, "route": route,
                    "run_start": run_start.isoformat(), "run_end": run_end.isoformat(),
                    "case_ids": sorted(cases),
                })

    print("\n" + "=" * 70)
    print("ROUTE-RUN vs GROUND-TRUTH-CASE OVERLAP REPORT (v2 - current_process based)")
    print("=" * 70)
    print(f"\nTotal route-runs analyzed: {total_runs}")
    print("\nDistribution of distinct ground-truth cases per route-run:")
    for bucket in ["0", "1", "2", "3", "4+"]:
        count = distinct_case_count_per_run.get(bucket, 0)
        pct = 100 * count / total_runs if total_runs else 0
        print(f"  {bucket:>3} case(s): {count:5d} runs  ({pct:5.1f}%)")

    if examples_multi_case:
        print("\n" + "-" * 70)
        print("Example route-runs containing 2+ distinct cases:")
        for ex in examples_multi_case:
            print(f"\n  session={ex['session']}  port={ex['port']}  route={ex['route']}")
            print(f"    run: {ex['run_start']} -> {ex['run_end']}")
            print(f"    case_ids: {ex['case_ids']}")


if __name__ == "__main__":
    main()
