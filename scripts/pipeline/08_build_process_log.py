"""
Turns segments.jsonl into something we can actually analyze.

For each segment we already know the process label and the time window --
this script fills in the rest: how long it took, roughly which apps got
touched during it (a cheap stand-in for "how was this case handled, and does
it differ from other cases with the same label"), and who did it (via
machine_id, since that's the closest thing we have to an operator id in the
raw events -- Dataset B has no gt.jsonl to pull a real operator name from).

Also builds a session-level event log (case = session, activity = process
label, ordered by start time) and runs it through pm4py to get a directly-
follows graph -- mostly useful as a report visual showing which processes
tend to happen back to back in a single working session.

Usage:
    python3 scripts/pipeline/08_build_process_log.py --data-root task-mining-data/AI_Engineer/dataset_b --segments segments.jsonl
"""

import argparse
from datetime import datetime
from pathlib import Path

import orjson
import pandas as pd
import pm4py
from tqdm import tqdm


def parse_iso(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def load_segments(path):
    segments = []
    with open(path, "rb") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            segments.append(orjson.loads(line))
    return segments


def apps_touched_in_window(events_by_session, session_id, start, end):
    """Pull the distinct app names that were active during this segment's window."""
    apps = set()
    for e in events_by_session.get(session_id, []):
        ts_iso = e.get("timestamp_iso")
        if not ts_iso:
            continue
        ts = parse_iso(ts_iso)
        if start <= ts < end:
            app_name = ((e.get("context") or {}).get("active_app") or {}).get("app_name")
            if app_name:
                apps.add(app_name)
    return tuple(sorted(apps))


def operator_for_session(events_by_session, session_id):
    """Just grab machine_id off the first event -- one machine per session in this data."""
    events = events_by_session.get(session_id)
    if not events:
        return None
    return (events[0].get("source") or {}).get("machine_id")


def load_all_session_events(data_root):
    """Load every session's events once, keyed by session_id, so we're not re-reading files per segment."""
    events_by_session = {}
    session_dirs = sorted(p for p in data_root.iterdir() if p.is_dir() and p.name.startswith("ses_"))
    for session_dir in tqdm(session_dirs, desc="loading raw events"):
        events = []
        for chunk_dir in sorted(session_dir.glob("chunk_*")):
            events_path = chunk_dir / "events.jsonl"
            if not events_path.exists():
                continue
            with open(events_path, "rb") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        events.append(orjson.loads(line))
                    except Exception:
                        continue
        events.sort(key=lambda e: e.get("timestamp_ms", 0))
        events_by_session[session_dir.name] = events
    return events_by_session


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--segments", required=True)
    parser.add_argument("--out-table", default="docs/analysis/process_table.csv")
    parser.add_argument("--out-dfg", default="docs/analysis/session_dfg.png")
    args = parser.parse_args()

    data_root = Path(args.data_root)
    segments = load_segments(args.segments)
    print(f"loaded {len(segments)} segments")

    events_by_session = load_all_session_events(data_root)

    rows = []
    for seg in tqdm(segments, desc="building process table"):
        start = parse_iso(seg["start"])
        end = parse_iso(seg["end"])
        duration_sec = (end - start).total_seconds()
        apps = apps_touched_in_window(events_by_session, seg["session_id"], start, end)
        operator = operator_for_session(events_by_session, seg["session_id"])

        rows.append({
            "session_id": seg["session_id"],
            "label": seg["label"],
            "start": start,
            "end": end,
            "duration_sec": duration_sec,
            "apps_touched": "|".join(apps),
            "operator": operator,
        })

    df = pd.DataFrame(rows)
    out_table_path = Path(args.out_table)
    out_table_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_table_path, index=False)
    print(f"\nwrote process table to {out_table_path} ({len(df)} rows)")

    # session-level trace log for pm4py -- case = session, activity = process label
    pm_log = df.rename(columns={
        "session_id": "case:concept:name",
        "label": "concept:name",
        "start": "time:timestamp",
    })[["case:concept:name", "concept:name", "time:timestamp"]].copy()
    pm_log["time:timestamp"] = pd.to_datetime(pm_log["time:timestamp"], utc=True)
    pm_log = pm_log.sort_values(["case:concept:name", "time:timestamp"])

    print("\nbuilding directly-follows graph...")
    dfg, start_activities, end_activities = pm4py.discover_dfg(
        pm_log, case_id_key="case:concept:name",
        activity_key="concept:name", timestamp_key="time:timestamp"
    )

    out_dfg_path = Path(args.out_dfg)
    pm4py.save_vis_dfg(dfg, start_activities, end_activities, str(out_dfg_path))
    print(f"wrote process flow diagram to {out_dfg_path}")


if __name__ == "__main__":
    main()
