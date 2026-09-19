"""
For the 5 processes we're building automation for, pull OCR text specifically
from the segments where Notepad or Word got touched (not the Edge-alone
majority) and print several examples per process. Point is to actually see
whether this is a fill-in-a-template pattern (case id, amount, category,
fixed sentence -- like the one memo we already saw) or genuinely free-form
writing that would need something smarter than string formatting.

Usage:
    python3 scripts/checks/check_notepad_word_pattern.py --data-root task-mining-data/AI_Engineer/dataset_b --table docs/analysis/process_table.csv
"""

import argparse
from datetime import datetime
from pathlib import Path

import orjson
import pandas as pd

TARGET_LABELS = ["経費精算・給与変更", "在庫管理", "勤怠・休暇申請", "発注管理", "IT申請"]


def parse_iso(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def get_ocr_text_in_window(data_root, session_id, start, end):
    session_dir = data_root / session_id
    if not session_dir.exists():
        return []

    snippets = []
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
                    e = orjson.loads(line)
                except Exception:
                    continue
                ts_iso = e.get("timestamp_iso")
                if not ts_iso:
                    continue
                ts = parse_iso(ts_iso)
                if not (start <= ts < end):
                    continue
                text = ((e.get("context") or {}).get("extracted_text") or {}).get("text", "")
                text = text.strip()
                if text:
                    snippets.append(text)
    return snippets


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--table", required=True)
    parser.add_argument("--examples-per-label", type=int, default=4)
    args = parser.parse_args()

    data_root = Path(args.data_root)
    df = pd.read_csv(args.table)

    for label in TARGET_LABELS:
        subset = df[df["label"] == label]
        # only the rows where something other than pure Edge got touched
        non_edge_alone = subset[
            subset["apps_touched"].str.contains("Notepad|Word", na=False)
        ]

        print("=" * 70)
        print(f"{label}  ({len(non_edge_alone)} / {len(subset)} segments touch Notepad/Word)")
        print("=" * 70)

        shown = 0
        for _, row in non_edge_alone.iterrows():
            if shown >= args.examples_per_label:
                break
            start = pd.to_datetime(row["start"], utc=True).to_pydatetime()
            end = pd.to_datetime(row["end"], utc=True).to_pydatetime()
            snippets = get_ocr_text_in_window(data_root, row["session_id"], start, end)
            # only print segments that actually gave us OCR text -- some won't
            notepad_word_snippets = [s for s in snippets if len(s) < 400]  # memos are short, filter out big table dumps
            if notepad_word_snippets:
                print(f"\n[{row['session_id']}]  apps: {row['apps_touched']}")
                for s in notepad_word_snippets[:2]:
                    print(f"    {s}")
                shown += 1

        if shown == 0:
            print("  (no short OCR snippets found in these segments -- may need a wider check)")
        print()


if __name__ == "__main__":
    main()
