"""
We built the mock portal assuming a single click processes a row, but never
actually checked that against the real recorded sequence. This just dumps
every event that happens on the payroll-items route, in order, for one
session -- clicks, form inputs, dialogs, OCR snapshots -- so we can read
what a person actually did to process one item, instead of assuming.

Usage:
    python3 scripts/checks/trace_payroll_workflow.py --data-root task-mining-data/AI_Engineer/dataset_b
"""

import argparse
from pathlib import Path
from urllib.parse import urlparse

import orjson


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--route", default="payroll-items")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--max-events", type=int, default=60)
    args = parser.parse_args()

    data_root = Path(args.data_root)
    session_dirs = sorted(p for p in data_root.iterdir() if p.is_dir() and p.name.startswith("ses_"))

    for session_dir in session_dirs:
        for chunk_dir in sorted(session_dir.glob("chunk_*")):
            events_path = chunk_dir / "events.jsonl"
            if not events_path.exists():
                continue

            events = []
            with open(events_path, "rb") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        e = orjson.loads(line)
                    except Exception:
                        continue
                    events.append(e)
            events.sort(key=lambda e: e.get("timestamp_ms", 0))

            on_route_events = []
            for e in events:
                ctx = e.get("context") or {}
                tab = ctx.get("active_browser_tab") or {}
                url = tab.get("url") or ""
                if "#/" not in url:
                    continue
                if url.split("#/")[-1] != args.route:
                    continue
                if args.port is not None:
                    from urllib.parse import urlparse
                    if urlparse(url).port != args.port:
                        continue
                on_route_events.append(e)
            if len(on_route_events) < 10:
                continue

            print(f"session: {session_dir.name}  chunk: {chunk_dir.name}")
            print(f"found {len(on_route_events)} events on route '{args.route}', showing up to {args.max_events}\n")
            print("=" * 70)

            for e in on_route_events[:args.max_events]:
                et = e.get("event_type")
                ts = e.get("timestamp_iso")
                payload = e.get("payload") or {}

                if et == "browser_click":
                    elem = payload.get("element") or {}
                    tag = elem.get("tag")
                    text = elem.get("text")
                    attrs = elem.get("attributes") or {}
                    non_null_attrs = {k: v for k, v in attrs.items() if v}
                    print(f"[{ts}] CLICK  tag={tag}  text={text!r}  attrs={non_null_attrs}")

                elif et == "browser_form_input":
                    elem = payload.get("element") or {}
                    print(f"[{ts}] FORM_INPUT  field={elem}  value_len={payload.get('value_length')}")

                elif et == "browser_navigation":
                    print(f"[{ts}] NAV  {payload.get('previous_url')} -> {payload.get('page_title')}")

                elif et == "screenshot_smart":
                    extracted = (e.get("context") or {}).get("extracted_text") or {}
                    text = (extracted.get("text") or "").strip()
                    print(f"[{ts}] SCREENSHOT  ocr_snippet={text[:120]!r}")

                elif et in ("clipboard_change", "shortcut", "dialog_opened", "dialog_closed"):
                    print(f"[{ts}] {et.upper()}  {payload}")

            print("\n" + "=" * 70)
            return

    print(f"couldn't find a session with a decent stretch on route '{args.route}'")


if __name__ == "__main__":
    main()
