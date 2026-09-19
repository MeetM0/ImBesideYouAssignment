"""
For every distinct label in segments.jsonl, find one segment that actually
has a screenshot in its time window and copy that image into its own
folder, named after the label. Gives a quick visual "what does this process
even look like" browse instead of digging through raw session folders.

Usage:
    python3 scripts/pipeline/11_isolate_task_screenshots.py --data-root task-mining-data/AI_Engineer/dataset_b --segments segments.jsonl
"""

import argparse
import re
import shutil
from datetime import datetime
from pathlib import Path

import orjson
from tqdm import tqdm


def parse_iso(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def safe_filename(label):
    # Japanese characters are fine on both Mac and most filesystems, just
    # strip anything that would actually break as a path (slashes etc.)
    cleaned = re.sub(r'[\\/:*?"<>|]', "_", label)
    return cleaned.strip()


def load_segments(path):
    segments = []
    with open(path, "rb") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            segments.append(orjson.loads(line))
    return segments


def find_screenshot_for_segment(data_root, session_id, start, end):
    """Look through the session's chunks for a screenshot_smart event inside [start, end)."""
    session_dir = data_root / session_id
    if not session_dir.exists():
        return None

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
                if e.get("event_type") != "screenshot_smart":
                    continue
                ts_iso = e.get("timestamp_iso")
                if not ts_iso:
                    continue
                ts = parse_iso(ts_iso)
                if not (start <= ts < end):
                    continue
                fref = (e.get("payload") or {}).get("file_reference") or {}
                fname = fref.get("filename")
                if not fname:
                    continue
                candidate = chunk_dir / "screenshots" / fname
                if candidate.exists():
                    return candidate
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--segments", required=True)
    parser.add_argument("--out", default="docs/analysis/process_screenshots")
    args = parser.parse_args()

    data_root = Path(args.data_root)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    segments = load_segments(args.segments)
    print(f"loaded {len(segments)} segments")

    # group segments by label so we can try a few candidates per label if
    # the first one doesn't happen to have a screenshot nearby
    by_label = {}
    for seg in segments:
        by_label.setdefault(seg["label"], []).append(seg)

    print(f"{len(by_label)} distinct labels to find screenshots for\n")

    found_log = []
    missing = []

    for label, segs in tqdm(by_label.items(), desc="finding screenshots"):
        found = None
        for seg in segs[:15]:  # don't go through every single segment, 15 tries is plenty
            start = parse_iso(seg["start"])
            end = parse_iso(seg["end"])
            shot = find_screenshot_for_segment(data_root, seg["session_id"], start, end)
            if shot:
                found = (shot, seg)
                break

        if not found:
            missing.append(label)
            continue

        shot_path, seg = found
        ext = shot_path.suffix
        dest_name = safe_filename(label) + ext
        dest_path = out_dir / dest_name
        shutil.copy(shot_path, dest_path)
        found_log.append((label, seg["session_id"], seg["start"], str(shot_path), str(dest_path)))

    print(f"\ncopied {len(found_log)} screenshots to {out_dir}")
    if missing:
        print(f"\nno screenshot found for {len(missing)} label(s) (tried up to 15 segments each):")
        for label in missing:
            print(f"  - {label}")

    # small manifest so you know exactly which session/segment each screenshot came from
    manifest_path = out_dir / "_manifest.csv"
    with open(manifest_path, "w") as f:
        f.write("label,session_id,segment_start,source_screenshot,copied_to\n")
        for row in found_log:
            f.write(",".join(f'"{x}"' for x in row) + "\n")
    print(f"wrote manifest to {manifest_path}")


if __name__ == "__main__":
    main()

