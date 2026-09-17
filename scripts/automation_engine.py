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
"""

import argparse
import csv
from datetime import datetime
from pathlib import Path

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


def write_note(log_path, note_text):
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(note_text + "\n")


def run_process(page, route, config, log_dir):
    print(f"\n--- {route} ({config['label']}) ---")
    page.goto(f"{BASE_URL}/pages/{route}")
    page.wait_for_selector("#items-table")

    processed = []

    # keep clicking process buttons until none are left -- the page
    # re-renders after each one, so we just loop rather than collecting
    # every button up front
    while True:
        buttons = page.query_selector_all(".process-btn")
        if not buttons:
            break

        button = buttons[0]
        item_id = button.get_attribute("data-item-id")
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--process", required=True,
                         help="one of: " + ", ".join(PROCESSES.keys()) + ", or 'all'")
    parser.add_argument("--log-dir", default="docs/automation_logs")
    args = parser.parse_args()

    Path(args.log_dir).mkdir(parents=True, exist_ok=True)

    routes = list(PROCESSES.keys()) if args.process == "all" else [args.process]
    for route in routes:
        if route not in PROCESSES:
            print(f"unknown process '{route}', skipping")
            continue

    summary_path = Path(args.log_dir) / "run_summary.csv"
    all_processed = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)  # headed so you can actually watch it work
        page = browser.new_page()

        for route in routes:
            if route not in PROCESSES:
                continue
            processed = run_process(page, route, PROCESSES[route], args.log_dir)
            for row in processed:
                row["process"] = route
                row["processed_at"] = datetime.now().isoformat()
                all_processed.append(row)

        browser.close()

    if all_processed:
        file_exists = summary_path.exists()
        with open(summary_path, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["process", "id", "employee_id", "name", "change_type", "amount", "flag", "processed_at"])
            if not file_exists:
                writer.writeheader()
            writer.writerows(all_processed)
        print(f"\nwrote run summary to {summary_path} ({len(all_processed)} items processed)")
    else:
        print("\nnothing was processed")


if __name__ == "__main__":
    main()
