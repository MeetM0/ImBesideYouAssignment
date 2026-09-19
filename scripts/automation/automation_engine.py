"""
The actual automation. One engine, driven by a small config per process --
extending to a new process should just mean adding a config entry, not
writing new automation logic.

What it does, per process:
  1. open the process's page
  2. find every row still marked 未処理
  3. click its process button
  4. write a note in the same templated format we found real workers using
     (Notepad_log.txt stands in for the real Notepad file)
  5. log what got processed

Run against the mock portal (scripts/mock_portal_server.py must be running
first):

    python3 scripts/automation_engine.py --process payroll-items
    python3 scripts/automation_engine.py --process all
    python3 scripts/automation_engine.py --process all --browser msedge
"""

import argparse
import csv
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:5000"

# One entry per process we're actually automating. note_template uses the
# same fields every row already has (id, employee_id, name, change_type,
# amount) -- matches the real templated notes we found in the OCR data.
PROCESSES = {
    "payroll-items": {
        "label": "経費精算・給与変更",
        "note_template": "給与変更登録。変更種別：{change_type}。対象：{name}（{employee_id}）。確認完了。",
    },
    "inventory-adjustments": {
        "label": "在庫管理",
        "note_template": "在庫調整登録。品番：{id}　品名：{name}　調整数：{amount}個。区分：{change_type}。",
    },
    "leave-requests": {
        "label": "勤怠・休暇申請",
        "note_template": "休暇申請処理完了。申請種別：{change_type}。対象：{name}。日数：{amount}。",
    },
    "purchase-orders": {
        "label": "発注管理",
        "note_template": "発注管理処理。{change_type}：{name}　合計 {amount}円。発注書確認・登録完了。",
    },
    "it-requests": {
        "label": "IT申請",
        "note_template": "IT申請処理完了。申請種別：{change_type}。申請者：{name}。情報システム部へ転送済み。",
    },
}


def open_browser(p, channel=None):
    # use a browser that's already on the machine so nobody has to
    # download bundled chromium just to run this
    channels = [channel] if channel else ["msedge", "chrome"]
    for ch in channels:
        try:
            return p.chromium.launch(channel=ch, headless=False)  # headed so you can actually watch it work
        except Exception:
            continue

    # last resort: bundled chromium, but only if it's actually installed
    try:
        return p.chromium.launch(headless=False)
    except Exception:
        print("\nNo usable browser found -- tried Microsoft Edge, Chrome, and bundled Chromium.")
        print("Install the bundled browser with:\n")
        print("    playwright install chromium\n")
        print("then run this script again & restart the server.")
        sys.exit(1)


def write_note(log_path, note_text):
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(note_text + "\n")


def run_process(page, route, config, log_dir):
    print(f"\n--- {route} ({config['label']}) ---")
    page.goto(f"{BASE_URL}/pages/{route}")
    page.wait_for_selector("#items-table")

    processed = []
    seen = set()  # item ids we've already clicked, so a stuck row can't loop forever

    # keep clicking process buttons until none are left -- the page
    # re-renders after each one, so we just loop rather than collecting
    # every button up front
    while True:
        buttons = page.query_selector_all(".process-btn")
        if not buttons:
            break

        button = buttons[0]
        item_id = button.get_attribute("data-item-id")

        # if the same id is still there after we clicked it, something's
        # wrong with the page -- stop instead of writing duplicate notes
        if item_id in seen:
            print(f"  {item_id} didn't clear after click, stopping this page")
            break
        seen.add(item_id)

        row = page.query_selector(f'tr[data-item-id="{item_id}"]')
        cells = row.query_selector_all("td")
        row_data = {
            "id": cells[0].inner_text(),
            "employee_id": cells[1].inner_text(),
            "name": cells[2].inner_text(),
            "change_type": cells[3].inner_text(),
            "amount": cells[4].inner_text(),
            "flag": cells[5].inner_text(),
        }
        # matches the real recorded workflow exactly: fill the note field
        # before confirming, not just click-and-done
        note = config["note_template"].format(**row_data)
        note_field = page.query_selector(f"#pi-note-{item_id}")
        if note_field:
            note_field.fill(note)
            page.wait_for_timeout(150)

        button.click()
        page.wait_for_timeout(200)  # let the page re-render

        log_path = Path(log_dir) / f"{route}_notes.txt"
        write_note(log_path, note)
        flag_marker = " [NEEDS REVIEW]" if row_data["flag"] == "調整" else ""
        print(f"  processed {row_data['id']}{flag_marker} -- {note}")
        processed.append(row_data)

    return processed


def build_and_open_summary(all_processed, log_dir):
    """
    Turn the run into something a human actually wants to look at: a
    summary sheet (counts per process) and a needs-review sheet (just the
    調整-flagged items), then open it right away rather than leaving it
    buried in a log folder.
    """
    df = pd.DataFrame(all_processed)
    if df.empty:
        print("nothing processed -- skipping summary report")
        return

    summary = df.groupby("process").agg(
        items_processed=("id", "count"),
        needs_review=("flag", lambda x: (x == "調整").sum()),
    ).reset_index()
    summary["run_time"] = datetime.now().isoformat(timespec="seconds")

    needs_review = df[df["flag"] == "調整"].copy()

    report_path = Path(log_dir) / "automation_summary.xlsx"
    with pd.ExcelWriter(report_path, engine="openpyxl") as writer:
        summary.to_excel(writer, sheet_name="Summary", index=False)
        needs_review.to_excel(writer, sheet_name="Needs Review", index=False)
        df.to_excel(writer, sheet_name="All Processed", index=False)

    print(f"\nwrote summary report to {report_path}")

    # open it automatically -- os.startfile on windows (handles paths with
    # spaces properly), `open` on mac, xdg-open everywhere else
    try:
        if sys.platform == "darwin":
            subprocess.run(["open", str(report_path)])
        elif sys.platform.startswith("win"):
            os.startfile(str(report_path))
        else:
            subprocess.run(["xdg-open", str(report_path)])
    except Exception as e:
        print(f"(couldn't auto-open the report: {e} -- open it manually from {report_path})")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--process", required=True,
                        help="one of: " + ", ".join(PROCESSES.keys()) + ", or 'all'")
    parser.add_argument("--log-dir", default="docs/automation_logs")
    parser.add_argument("--browser", default=None,
                        help="msedge or chrome (default: try both, then bundled chromium)")
    args = parser.parse_args()

    Path(args.log_dir).mkdir(parents=True, exist_ok=True)

    requested = list(PROCESSES.keys()) if args.process == "all" else [args.process]
    routes = []
    for route in requested:
        if route in PROCESSES:
            routes.append(route)
        else:
            print(f"unknown process '{route}', skipping")

    summary_path = Path(args.log_dir) / "run_summary.csv"
    all_processed = []

    with sync_playwright() as p:
        browser = open_browser(p, args.browser)
        page = browser.new_page()

        for route in routes:
            processed = run_process(page, route, PROCESSES[route], args.log_dir)
            for row in processed:
                row["process"] = route
                row["processed_at"] = datetime.now().isoformat()
                all_processed.append(row)

        browser.close()

    if all_processed:
        file_exists = summary_path.exists()
        with open(summary_path, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["process", "id", "employee_id", "name",
                                                   "change_type", "amount", "flag", "processed_at"])
            if not file_exists:
                writer.writeheader()
            writer.writerows(all_processed)
        print(f"\nwrote run summary to {summary_path} ({len(all_processed)} items processed)")
        build_and_open_summary(all_processed, args.log_dir)
    else:
        print("\nnothing was processed")


if __name__ == "__main__":
    main()