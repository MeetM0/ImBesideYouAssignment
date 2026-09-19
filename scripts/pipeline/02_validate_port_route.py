"""
Validate the (port, route) -> canonical label hypothesis across ALL of Dataset A,
not just a handful of spot-checked samples.

For every event that has both a browser tab URL and OCR extracted_text, we try to
pull a "breadcrumb" label out of the OCR text (pattern: "... / <label>"), then group
by (port, route) and measure how consistent the label is within each pair, across
distinct sessions (not just distinct events, since one page dwell can produce many
events with identical OCR text and would otherwise dominate the count).

Usage:
    python3 scripts/pipeline/02_validate_port_route.py --data-root task-mining-data/AI_Engineer/dataset_a
"""

import argparse
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

import orjson
from tqdm import tqdm

BREADCRUMB_RE = re.compile(r"ダッシュボード\s*/\s*([^\n]+)")


def extract_label(text: str) -> str | None:
    """Pull the breadcrumb-style label out of OCR text, if present."""
    m = BREADCRUMB_RE.search(text)
    if m:
        return m.group(1).strip()
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=str, required=True)
    args = parser.parse_args()

    data_root = Path(args.data_root)
    session_dirs = sorted(p for p in data_root.iterdir() if p.is_dir() and p.name.startswith("ses_"))

    # (port, route) -> label -> set of session_ids that showed this label
    pair_label_sessions = defaultdict(lambda: defaultdict(set))
    # (port, route) -> total qualifying event count (for volume context)
    pair_event_count = Counter()
    # (port, route) -> count of events with tab+OCR but NO breadcrumb match
    pair_unmatched = Counter()

    for session_dir in tqdm(session_dirs, desc="Scanning sessions"):
        for chunk_dir in session_dir.glob("chunk_*"):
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

                    ctx = e.get("context") or {}
                    tab = ctx.get("active_browser_tab") or {}
                    url = tab.get("url") or ""
                    if "#/" not in url:
                        continue

                    extracted = ctx.get("extracted_text") or {}
                    text = (extracted.get("text") or "").strip()
                    if not text:
                        continue

                    parsed = urlparse(url)
                    port = parsed.port
                    route = url.split("#/")[-1]
                    key = (port, route)

                    pair_event_count[key] += 1

                    label = extract_label(text)
                    if label:
                        pair_label_sessions[key][label].add(session_dir.name)
                    else:
                        pair_unmatched[key] += 1

    print("\n" + "=" * 70)
    print("(port, route) -> label CONSISTENCY REPORT")
    print("=" * 70)

    total_pairs = 0
    consistent_pairs = 0

    for key in sorted(pair_event_count.keys(), key=lambda k: (k[0] or 0, k[1])):
        port, route = key
        label_sessions = pair_label_sessions[key]
        total_pairs += 1

        if not label_sessions:
            print(f"\nport={port} route={route}: NO breadcrumb matches "
                  f"({pair_event_count[key]} qualifying events, "
                  f"{pair_unmatched[key]} unmatched)")
            continue

        # rank labels by number of DISTINCT SESSIONS that showed them (not raw event count)
        ranked = sorted(label_sessions.items(), key=lambda kv: -len(kv[1]))
        total_sessions_seen = len(set().union(*label_sessions.values()))
        top_label, top_sessions = ranked[0]
        top_share = len(top_sessions) / total_sessions_seen if total_sessions_seen else 0

        is_consistent = top_share >= 0.9 and len(ranked) <= 2
        if is_consistent:
            consistent_pairs += 1

        flag = "OK" if is_consistent else "*** INCONSISTENT ***"
        print(f"\nport={port} route={route}  [{flag}]")
        print(f"  sessions observed: {total_sessions_seen}, distinct labels: {len(ranked)}")
        for label, sessions in ranked[:5]:
            print(f"    {len(sessions):3d} sessions  ({100*len(sessions)/total_sessions_seen:5.1f}%)  {label}")
        if pair_unmatched[key]:
            print(f"  (also {pair_unmatched[key]} events with tab+OCR but no breadcrumb match)")

    print("\n" + "=" * 70)
    print(f"SUMMARY: {consistent_pairs} / {total_pairs} (port, route) pairs are consistent "
          f"(top label >=90% of sessions, <=2 distinct labels seen)")
    print("=" * 70)


if __name__ == "__main__":
    main()

