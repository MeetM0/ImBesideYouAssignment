"""
Segmentation v0.

The idea: (port, route) changes give us a pretty reliable primary boundary
between different business processes -- we validated this pretty hard
yesterday against gt.jsonl and it held up (each app has its own port, and
each app's route slugs map to a stable real-world process, even though the
same slug string means something different on a different port).

The catch is that a single route-visit often covers MORE than one actual
case -- we found ~77% of route-runs contain 2+ distinct case executions in
gt.jsonl. So route alone isn't fine-grained enough. Inside a route-run we
also look for clipboard activity, paste/copy shortcuts, and idle gaps as
weaker signals that a new case has started, and cluster them so a handful
of nearby signals count as one boundary instead of several.

Sessions with no browser_navigation events at all (no browser extension
data) get skipped here -- that's the ~11% of sessions that need a separate
fallback approach, not handled by this script.

Run + score against ground truth:
    python3 scripts/pipeline/06_segment_v0.py --data-root task-mining-data/AI_Engineer/dataset_a --score

Run only, write output (for Dataset B, no ground truth to score against):
    python3 scripts/pipeline/06_segment_v0.py --data-root task-mining-data/AI_Engineer/dataset_b --out segments.jsonl
"""

import argparse
import bisect
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import orjson
from tqdm import tqdm

# knobs -- these are the first things to tune once we see how the scoring looks
IDLE_GAP_MS = 5000
CLUSTER_WINDOW_SEC = 5.0
MIN_BOUNDARY_SCORE = 2.0
WEIGHT_CLIPBOARD = 0.7
WEIGHT_PASTE_COPY_SHORTCUT = 1.5
WEIGHT_IDLE_GAP = 0.5

BREADCRUMB_RE = re.compile(r"ダッシュボード\s*/\s*([^\n]+)")


def parse_iso(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def build_label_map(data_root):
    """
    Figure out what each (port, route) pair actually means by looking at the
    breadcrumb text in whatever OCR we have. Majority vote per pair -- we
    checked yesterday and the top label basically always dominates (~100% of
    sessions), so a simple most_common() is enough here.
    """
    pair_labels = defaultdict(Counter)

    session_dirs = sorted(p for p in data_root.iterdir() if p.is_dir() and p.name.startswith("ses_"))
    for session_dir in tqdm(session_dirs, desc="Building label map"):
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

                    text = ((ctx.get("extracted_text") or {}).get("text") or "").strip()
                    if not text:
                        continue

                    m = BREADCRUMB_RE.search(text)
                    if not m:
                        continue

                    port = urlparse(url).port
                    route = url.split("#/")[-1]
                    pair_labels[(port, route)][m.group(1).strip()] += 1

    return {key: counter.most_common(1)[0][0] for key, counter in pair_labels.items()}
def fallback_segment_by_window_title(session_dir, events):
    """
    No browser_navigation data for this session at all -- fall back to
    splitting on window/app title changes instead. Coarser than the route
    based approach, but better than dropping the session from the output
    entirely.
    """
    titles = []
    for e in events:
        if e.get("event_type") != "app_switch":
            continue
        ts_iso = e.get("timestamp_iso")
        new_app = (e.get("payload") or {}).get("new_app") or {}
        title = new_app.get("window_title")
        if ts_iso and title:
            titles.append((parse_iso(ts_iso), title))

    if not titles:
        # last resort -- one segment covering the whole session, unlabeled
        start = parse_iso(events[0]["timestamp_iso"])
        end = parse_iso(events[-1]["timestamp_iso"])
        return [{
            "session_id": session_dir.name,
            "start": start.isoformat().replace("+00:00", "Z"),
            "end": end.isoformat().replace("+00:00", "Z"),
            "label": "unlabeled_no_signal",
        }]

    segments = []
    for i, (ts, title) in enumerate(titles):
        end = titles[i + 1][0] if i + 1 < len(titles) else parse_iso(events[-1]["timestamp_iso"])
        segments.append({
            "session_id": session_dir.name,
            "start": ts.isoformat().replace("+00:00", "Z"),
            "end": end.isoformat().replace("+00:00", "Z"),
            "label": f"window_{title}",
        })
    return segments

def get_label(label_map, port, route):
    # fall back to a raw port/route string if we never saw breadcrumb text for
    # this pair -- keeps things usable on data we haven't seen OCR evidence for
    return label_map.get((port, route), f"port{port}_{route}")


def load_session_events(session_dir):
    """Read every chunk in a session and hand back one time-sorted list."""
    events = []
    for chunk_dir in sorted(p for p in session_dir.iterdir() if p.is_dir() and p.name.startswith("chunk_")):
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
    return events


def build_route_runs(events, session_end):
    """Turn browser_navigation events into a list of (start, end, port, route) stretches."""
    navs = []
    for e in events:
        if e.get("event_type") != "browser_navigation":
            continue
        ts_iso = e.get("timestamp_iso")
        tab = (e.get("context") or {}).get("active_browser_tab") or {}
        url = tab.get("url") or ""
        if not ts_iso or "#/" not in url:
            continue
        navs.append((parse_iso(ts_iso), urlparse(url).port, url.split("#/")[-1]))

    navs.sort(key=lambda x: x[0])

    runs = []
    for i, (ts, port, route) in enumerate(navs):
        end = navs[i + 1][0] if i + 1 < len(navs) else session_end
        runs.append((ts, end, port, route))
    return runs


def find_sub_boundaries(events, run_start, run_end):
    """
    Look inside one route-run for signs a new case started without the
    person navigating anywhere -- clipboard activity, paste/copy shortcuts,
    a longer-than-usual pause. Nearby hits get merged into one boundary
    rather than firing separately for basically the same moment.
    """
    candidates = []

    for e in events:
        ts_iso = e.get("timestamp_iso")
        if not ts_iso:
            continue
        ts = parse_iso(ts_iso)
        if not (run_start < ts < run_end):
            continue

        et = e.get("event_type")
        if et == "clipboard_change":
            candidates.append((ts, WEIGHT_CLIPBOARD))
        elif et == "shortcut":
            hint = (e.get("payload") or {}).get("action_hint")
            if hint in ("paste", "copy"):
                candidates.append((ts, WEIGHT_PASTE_COPY_SHORTCUT))

        gap = (e.get("correlation") or {}).get("ms_since_last_event")
        if gap is not None and gap >= IDLE_GAP_MS:
            candidates.append((ts, WEIGHT_IDLE_GAP))

    if not candidates:
        return []

    candidates.sort(key=lambda x: x[0])

    # group anything within CLUSTER_WINDOW_SEC of the previous point into the same cluster
    clusters = [[candidates[0]]]
    for ts, w in candidates[1:]:
        if (ts - clusters[-1][-1][0]).total_seconds() <= CLUSTER_WINDOW_SEC:
            clusters[-1].append((ts, w))
        else:
            clusters.append([(ts, w)])

    boundaries = []
    for cluster in clusters:
        if sum(w for _, w in cluster) >= MIN_BOUNDARY_SCORE:
            boundaries.append(cluster[len(cluster) // 2][0])  # rough midpoint

    return boundaries


def segment_session(session_dir, label_map):
    events = load_session_events(session_dir)
    if not events:
        return []

    last_ts = parse_iso(events[-1]["timestamp_iso"])
    route_runs = build_route_runs(events, session_end=last_ts)
    if not route_runs:
        return fallback_segment_by_window_title(session_dir, events)

    segments = []
    for run_start, run_end, port, route in route_runs:
        label = get_label(label_map, port, route)
        points = [run_start] + find_sub_boundaries(events, run_start, run_end) + [run_end]
        for i in range(len(points) - 1):
            segments.append({
                "session_id": session_dir.name,
                "start": points[i].isoformat().replace("+00:00", "Z"),
                "end": points[i + 1].isoformat().replace("+00:00", "Z"),
                "label": label,
            })

    return segments


def load_gt_case_starts(session_dir):
    gt_path = session_dir / "gt.jsonl"
    if not gt_path.exists():
        return []

    starts, seen = [], set()
    with open(gt_path, "rb") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = orjson.loads(line)
            except Exception:
                continue
            if rec.get("event") == "process_started":
                case_id = rec.get("case_id")
                ts = rec.get("ts_utc")
                if case_id and ts and case_id not in seen:
                    seen.add(case_id)
                    starts.append(parse_iso(ts))
    starts.sort()
    return starts


def score_session(segments, gt_starts, tolerance_sec=10.0):
    """
    Two numbers we actually care about:
    - recall: of the real case starts, how many have a predicted boundary nearby
    - precision: of our predicted boundaries, how many correspond to a real case start
    (rather than just noise from the secondary signals firing too eagerly)
    """
    if not segments or not gt_starts:
        return None

    pred_boundaries = sorted(set(
        [parse_iso(s["start"]) for s in segments] + [parse_iso(segments[-1]["end"])]
    ))

    def nearest_dist(sorted_list, target):
        idx = bisect.bisect_left(sorted_list, target)
        dists = []
        if idx < len(sorted_list):
            dists.append(abs((sorted_list[idx] - target).total_seconds()))
        if idx > 0:
            dists.append(abs((sorted_list[idx - 1] - target).total_seconds()))
        return min(dists) if dists else None

    matched_gt = 0
    for gt in gt_starts:
        d = nearest_dist(pred_boundaries, gt)
        if d is not None and d <= tolerance_sec:
            matched_gt += 1

    matched_pred = 0
    for pb in pred_boundaries:
        d = nearest_dist(gt_starts, pb)
        if d is not None and d <= tolerance_sec:
            matched_pred += 1

    return {
        "n_gt_cases": len(gt_starts),
        "n_pred_segments": len(segments),
        "recall": matched_gt / len(gt_starts),
        "precision": matched_pred / len(pred_boundaries) if pred_boundaries else 0,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--out", default=None, help="write segments.jsonl here")
    parser.add_argument("--score", action="store_true", help="score against gt.jsonl (dataset A only)")
    parser.add_argument("--tolerance-sec", type=float, default=10.0)
    args = parser.parse_args()

    data_root = Path(args.data_root)
    session_dirs = sorted(p for p in data_root.iterdir() if p.is_dir() and p.name.startswith("ses_"))

    print("building label map from OCR breadcrumbs...")
    label_map = build_label_map(data_root)
    print(f"got {len(label_map)} (port, route) -> label pairs\n")

    all_segments = []
    skipped_no_l3 = 0
    scores = []

    for session_dir in tqdm(session_dirs, desc="segmenting"):
        segments = segment_session(session_dir, label_map)
        if segments is None:
            skipped_no_l3 += 1
            continue
        all_segments.extend(segments)

        if args.score:
            gt_starts = load_gt_case_starts(session_dir)
            result = score_session(segments, gt_starts, tolerance_sec=args.tolerance_sec)
            if result:
                result["session_id"] = session_dir.name
                scores.append(result)

    print(f"\nskipped (no L3 data, needs fallback): {skipped_no_l3}")
    print(f"total segments: {len(all_segments)}")

    if args.out:
        out_path = Path(args.out)
        with open(out_path, "w") as f:
            for seg in all_segments:
                f.write(orjson.dumps(seg).decode() + "\n")
        print(f"wrote segments to {out_path}")

    if args.score and scores:
        avg_recall = sum(s["recall"] for s in scores) / len(scores)
        avg_precision = sum(s["precision"] for s in scores) / len(scores)
        avg_ratio = sum(s["n_pred_segments"] / s["n_gt_cases"] for s in scores) / len(scores)

        print(f"\nscoring (tolerance={args.tolerance_sec}s), {len(scores)} sessions")
        print(f"  avg recall:    {avg_recall*100:.1f}%")
        print(f"  avg precision: {avg_precision*100:.1f}%")
        print(f"  avg segments/case ratio: {avg_ratio:.2f}  (1.0 = about right, higher = over-splitting)")


if __name__ == "__main__":
    main()
