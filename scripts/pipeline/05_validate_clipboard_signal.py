"""
For each session, count how many DISTINCT case executions occur (per gt.jsonl:
count of process_started lines with a case_id), versus how many clipboard_change
events actually occur in the real events.jsonl around the same time window.

Also checks proximity: for each gt case_id's process_started timestamp, is there
a real clipboard_change event within a few seconds of it? This tells us whether
clipboard activity is a reliable proxy signal for "a new case just started."

Usage:
    python3 scripts/pipeline/05_validate_clipboard_signal.py --data-root task-mining-data/AI_Engineer/dataset_a
"""

import argparse
import bisect
from datetime import datetime, timedelta
from pathlib import Path

import orjson
from tqdm import tqdm


def parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def load_gt_case_starts(session_dir: Path):
    gt_path = session_dir / "gt.jsonl"
    if not gt_path.exists():
        return []
    starts = []
    seen = set()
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
                case_id = rec.get("case_id")
                ts = rec.get("ts_utc")
                if case_id and ts and case_id not in seen:
                    seen.add(case_id)
                    starts.append(parse_iso(ts))
    starts.sort()
    return starts


def load_clipboard_times(session_dir: Path):
    times = []
    for chunk_dir in sorted(p for p in session_dir.iterdir() if p.is_dir() and p.name.startswith("chunk_")):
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
                if e.get("event_type") == "clipboard_change":
                    ts_iso = e.get("timestamp_iso")
                    if ts_iso:
                        times.append(parse_iso(ts_iso))
    times.sort()
    return times


def nearest_distance(sorted_times, target, window_sec=10):
    if not sorted_times:
        return None
    idx = bisect.bisect_left(sorted_times, target)
    candidates = []
    if idx < len(sorted_times):
        candidates.append(abs((sorted_times[idx] - target).total_seconds()))
    if idx > 0:
        candidates.append(abs((sorted_times[idx - 1] - target).total_seconds()))
    if not candidates:
        return None
    best = min(candidates)
    return best if best <= window_sec else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=str, required=True)
    parser.add_argument("--window-sec", type=float, default=10.0,
                         help="Max seconds between a case start and nearest clipboard event to count as a match")
    args = parser.parse_args()

    data_root = Path(args.data_root)
    session_dirs = sorted(p for p in data_root.iterdir() if p.is_dir() and p.name.startswith("ses_"))

    total_case_starts = 0
    total_matched = 0
    distances = []

    total_sessions_with_data = 0
    case_count_totals = []
    clipboard_count_totals = []

    for session_dir in tqdm(session_dirs, desc="Checking clipboard correlation"):
        case_starts = load_gt_case_starts(session_dir)
        if not case_starts:
            continue
        clipboard_times = load_clipboard_times(session_dir)

        total_sessions_with_data += 1
        case_count_totals.append(len(case_starts))
        clipboard_count_totals.append(len(clipboard_times))

        for cs in case_starts:
            total_case_starts += 1
            d = nearest_distance(clipboard_times, cs, window_sec=args.window_sec)
            if d is not None:
                total_matched += 1
                distances.append(d)

    print("\n" + "=" * 70)
    print("CLIPBOARD-AS-CASE-BOUNDARY-SIGNAL VALIDATION")
    print("=" * 70)
    print(f"\nSessions with gt data: {total_sessions_with_data}")
    print(f"Total distinct case starts (ground truth): {total_case_starts}")
    print(f"Total clipboard_change events across those sessions: {sum(clipboard_count_totals)}")
    print(f"\nAvg case starts per session: {sum(case_count_totals)/len(case_count_totals):.1f}")
    print(f"Avg clipboard events per session: {sum(clipboard_count_totals)/len(clipboard_count_totals):.1f}")

    match_pct = 100 * total_matched / total_case_starts if total_case_starts else 0
    print(f"\nCase starts with a clipboard_change event within {args.window_sec}s: "
          f"{total_matched} / {total_case_starts} ({match_pct:.1f}%)")

    if distances:
        distances.sort()
        n = len(distances)
        print(f"\nDistance (seconds) from case start to nearest clipboard event, when matched:")
        print(f"  median: {distances[n//2]:.2f}s")
        print(f"  p90: {distances[int(n*0.9)]:.2f}s")
        print(f"  max: {distances[-1]:.2f}s")


if __name__ == "__main__":
    main()
