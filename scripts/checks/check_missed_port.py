"""
Port 5134 showed up with 2476 events but zero presence in our label map or
final ranking. Need to know: what routes does it actually have, does it
ever have OCR breadcrumb text to label them properly, and did any segments
in segments.jsonl end up covering it (even as a raw placeholder) or did it
just fall through the cracks entirely.

Usage:
    python3 scripts/checks/check_missed_port.py --data-root task-mining-data/AI_Engineer/dataset_b --segments segments.jsonl --port 5134
"""

import argparse
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import orjson

BREADCRUMB_RE = re.compile(r"ダッシュボード\s*/\s*([^\n]+)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--segments", required=True)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()

    data_root = Path(args.data_root)

    routes = Counter()
    routes_with_ocr = Counter()
    breadcrumb_labels = Counter()
    nav_event_count = 0

    for session_dir in sorted(p for p in data_root.iterdir() if p.is_dir() and p.name.startswith("ses_")):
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
                    if not url.startswith("http") or urlparse(url).port != args.port:
                        continue

                    if e.get("event_type") == "browser_navigation":
                        nav_event_count += 1

                    route = url.split("#/")[-1] if "#/" in url else "(no route)"
                    routes[route] += 1

                    text = ((ctx.get("extracted_text") or {}).get("text") or "").strip()
                    if text:
                        routes_with_ocr[route] += 1
                        m = BREADCRUMB_RE.search(text)
                        if m:
                            breadcrumb_labels[(route, m.group(1).strip())] += 1

    print(f"port {args.port} -- routes seen:\n")
    for route, count in routes.most_common():
        ocr_count = routes_with_ocr.get(route, 0)
        print(f"  {route:30s}  total={count:5d}  with_ocr={ocr_count:4d}")

    print(f"\nbrowser_navigation events on this port: {nav_event_count}")

    print(f"\nbreadcrumb labels actually found for this port:")
    if breadcrumb_labels:
        for (route, label), count in breadcrumb_labels.most_common():
            print(f"  route={route}  ->  {label}   ({count}x)")
    else:
        print("  none -- this port never had OCR text with a breadcrumb match, which is why our label map missed it entirely")

    # check segments.jsonl coverage
    port_str = f"port{args.port}_"
    covered = 0
    with open(args.segments, "rb") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            seg = orjson.loads(line)
            if seg["label"].startswith(port_str):
                covered += 1

    print(f"\nsegments.jsonl entries labeled with a port{args.port}_ placeholder: {covered}")
    print("(if this is 0 despite real events existing on this port, those events never became their own")
    print(" route-runs at all -- likely because they never triggered a browser_navigation event, so they")
    print(" got silently absorbed into whatever OTHER route-run was active at the time)")


if __name__ == "__main__":
    main()

