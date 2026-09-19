"""
Day 1 exploration: full-corpus stats across all Dataset A sessions.

Confirms (or refutes) findings from the single-chunk sample across every
session: event type distribution, idle-gap distribution, window title
diversity, OCR (extracted_text) coverage, and how often L3/browser-extension
data is actually available.

Usage:
    python3 scripts/pipeline/01_explore_dataset_a.py --data-root task-mining-data/AI_Engineer/dataset_a
"""

import argparse
import json
from collections import Counter
from pathlib import Path

import pandas as pd
from tqdm import tqdm

try:
    import orjson
    def loads(line):
        return orjson.loads(line)
except ImportError:
    def loads(line):
        return json.loads(line)


def iter_session_events(session_dir: Path):
    """Yield events from every chunk in a session, in chunk-name order."""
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
                    yield loads(line)
                except Exception as e:
                    print(f"  [WARN] bad JSON line in {events_path}: {e}")


def analyze_session(session_dir: Path) -> dict:
    event_type_counts = Counter()
    layer_counts = Counter()
    window_titles = Counter()
    gaps = []
    has_extracted_text = 0
    total_events = 0
    l3_event_count = 0
    clipboard_events = 0
    shortcut_action_hints = Counter()

    for e in iter_session_events(session_dir):
        total_events += 1
        event_type_counts[e.get("event_type", "UNKNOWN")] += 1
        layer_counts[e.get("layer", "UNKNOWN")] += 1

        if e.get("layer") == "L3":
            l3_event_count += 1

        if e.get("event_type") == "clipboard_change":
            clipboard_events += 1

        if e.get("event_type") == "shortcut":
            hint = e.get("payload", {}).get("action_hint")
            if hint:
                shortcut_action_hints[hint] += 1

        if e.get("event_type") == "app_switch":
            new_app = e.get("payload", {}).get("new_app", {})
            title = new_app.get("window_title") if isinstance(new_app, dict) else None
            if title:
                window_titles[title] += 1

        ctx = e.get("context", {}) or {}
        extracted = ctx.get("extracted_text")
        if extracted and (extracted.get("text") or "").strip():
            has_extracted_text += 1

        gap = (e.get("correlation", {}) or {}).get("ms_since_last_event")
        if gap is not None:
            gaps.append(gap)

    gaps_series = pd.Series(gaps) if gaps else pd.Series(dtype=float)

    return {
        "session_id": session_dir.name,
        "total_events": total_events,
        "n_chunks": len(list(session_dir.glob("chunk_*"))),
        "event_type_counts": dict(event_type_counts),
        "layer_counts": dict(layer_counts),
        "unique_window_titles": len(window_titles),
        "top_window_titles": window_titles.most_common(5),
        "extracted_text_pct": round(100 * has_extracted_text / total_events, 2) if total_events else 0,
        "l3_event_pct": round(100 * l3_event_count / total_events, 2) if total_events else 0,
        "l3_available": l3_event_count > 0,
        "clipboard_events": clipboard_events,
        "shortcut_action_hints": dict(shortcut_action_hints),
        "gap_p50_ms": float(gaps_series.median()) if len(gaps_series) else None,
        "gap_p95_ms": float(gaps_series.quantile(0.95)) if len(gaps_series) else None,
        "gap_max_ms": float(gaps_series.max()) if len(gaps_series) else None,
        "gaps_over_5s": int((gaps_series > 5000).sum()) if len(gaps_series) else 0,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=str, required=True,
                         help="Path to dataset_a folder (containing ses_* directories)")
    parser.add_argument("--out", type=str, default="docs/analysis/day1_dataset_a_stats.json",
                         help="Where to write the full per-session JSON results")
    args = parser.parse_args()

    data_root = Path(args.data_root)
    session_dirs = sorted(p for p in data_root.iterdir() if p.is_dir() and p.name.startswith("ses_"))

    print(f"Found {len(session_dirs)} sessions under {data_root}")

    results = []
    for session_dir in tqdm(session_dirs, desc="Analyzing sessions"):
        try:
            results.append(analyze_session(session_dir))
        except Exception as e:
            print(f"  [ERROR] failed on {session_dir.name}: {e}")

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\nFull per-session results written to {out_path}")

    # ---- Cross-session summary ----
    df = pd.DataFrame(results)

    print("\n" + "=" * 60)
    print("CROSS-SESSION SUMMARY")
    print("=" * 60)

    print(f"\nTotal sessions analyzed: {len(df)}")
    print(f"Total events across all sessions: {df['total_events'].sum():,}")
    print(f"Sessions with multiple chunks: {(df['n_chunks'] > 1).sum()} / {len(df)}")

    print(f"\nL3 (browser extension) availability:")
    print(f"  Sessions with ANY L3 events: {df['l3_available'].sum()} / {len(df)} "
          f"({100 * df['l3_available'].mean():.1f}%)")

    print(f"\nOCR (extracted_text) coverage per session:")
    print(f"  mean: {df['extracted_text_pct'].mean():.2f}%  "
          f"min: {df['extracted_text_pct'].min():.2f}%  "
          f"max: {df['extracted_text_pct'].max():.2f}%")

    print(f"\nUnique window titles per session:")
    print(f"  mean: {df['unique_window_titles'].mean():.1f}  "
          f"min: {df['unique_window_titles'].min()}  "
          f"max: {df['unique_window_titles'].max()}")

    print(f"\nIdle gap stats (ms), aggregated across session-level medians:")
    print(f"  median of per-session p50 gap: {df['gap_p50_ms'].median():.1f}")
    print(f"  median of per-session p95 gap: {df['gap_p95_ms'].median():.1f}")
    print(f"  median of per-session max gap: {df['gap_max_ms'].median():.1f}")
    print(f"  total gaps > 5s across all sessions: {df['gaps_over_5s'].sum()}")

    # aggregate window titles across ALL sessions to see full portal vocabulary
    all_titles = Counter()
    for r in results:
        for title, count in r["top_window_titles"]:
            all_titles[title] += count
    print(f"\nTop 15 window titles across ALL sessions (proxy for portal/app catalog):")
    for title, count in all_titles.most_common(15):
        print(f"  {count:6d}  {title}")

    # aggregate event types across all sessions
    all_event_types = Counter()
    for r in results:
        for et, count in r["event_type_counts"].items():
            all_event_types[et] += count
    print(f"\nEvent type totals across ALL sessions:")
    for et, count in all_event_types.most_common():
        print(f"  {count:8d}  {et}")

    # save summary CSV for easy spreadsheet inspection
    summary_csv_path = out_path.parent / "day1_dataset_a_summary.csv"
    df.drop(columns=["event_type_counts", "layer_counts", "top_window_titles",
                      "shortcut_action_hints"]).to_csv(summary_csv_path, index=False)
    print(f"\nPer-session summary CSV written to {summary_csv_path}")


if __name__ == "__main__":
    main()
