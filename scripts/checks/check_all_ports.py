"""
Quick check: we've only ever mapped ports 5132/5133 in our label map, but
just spotted a reference to 5134 in an OCR snippet. Scanning every
active_browser_tab.url across the whole dataset to see the full real list
of ports in use, so we know if we're missing an app entirely.

Usage:
    python3 scripts/checks/check_all_ports.py --data-root task-mining-data/AI_Engineer/dataset_b
"""

import argparse
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import orjson


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", required=True)
    args = parser.parse_args()

    data_root = Path(args.data_root)
    port_counts = Counter()
    port_titles = {}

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
                    if not url.startswith("http"):
                        continue
                    port = urlparse(url).port
                    if port is None:
                        continue
                    port_counts[port] += 1
                    title = tab.get("title")
                    if title and port not in port_titles:
                        port_titles[port] = title

    print("all ports seen, by event count:\n")
    for port, count in port_counts.most_common():
        print(f"  port {port}: {count:6d} events   title seen: {port_titles.get(port)}")


if __name__ == "__main__":
    main()
