"""
Same segmenter as 06, but instead of hardcoded knobs we try a handful of
configs back to back and print F1 for each, so tuning is based on actual
numbers instead of one-off guesses.

The label map and raw candidate-signal extraction don't depend on the
weights/thresholds, so we build those once per session and just re-cluster
under each config -- keeps this fast even though we're testing several
configs.

Usage:
    python3 scripts/pipeline/07_tune_segmenter.py --data-root task-mining-data/AI_Engineer/dataset_a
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

BREADCRUMB_RE = re.compile(r"ダッシュボード\s*/\s*([^\n]+)")

CONFIGS = {
    "run1_loose (baseline)": dict(idle_gap_ms=4000, cluster_window_sec=4.0, min_score=1.5,
                                   w_clipboard=1.0, w_paste_copy=1.2, w_idle=0.8),
    "run2_strict (baseline)": dict(idle_gap_ms=6000, cluster_window_sec=8.0, min_score=2.5,
                                    w_clipboard=0.8, w_paste_copy=1.2, w_idle=0.8),
    "narrow_window_higher_score": dict(idle_gap_ms=6000, cluster_window_sec=4.0, min_score=2.0,
                                        w_clipboard=1.0, w_paste_copy=1.2, w_idle=0.8),
    "no_idle_signal": dict(idle_gap_ms=4000, cluster_window_sec=4.0, min_score=1.8,
                            w_clipboard=1.0, w_paste_copy=1.2, w_idle=0.0),
    "paste_weighted_heavier": dict(idle_gap_ms=5000, cluster_window_sec=5.0, min_score=2.0,
                                    w_clipboard=0.7, w_paste_copy=1.5, w_idle=0.5),
    "clipboard_only": dict(idle_gap_ms=4000, cluster_window_sec=4.0, min_score=1.0,
                            w_clipboard=1.0, w_paste_copy=0.0, w_idle=0.0),
}


def parse_iso(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def build_label_map(data_root):
    pair_labels = defaultdict(Counter)
    session_dirs = sorted(p for p in data_root.iterdir() if p.is_dir() and p.name.startswith("ses_"))
    for session_dir in tqdm(session_dirs, desc="building label map"):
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


def load_session_events(session_dir):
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


def extract_raw_candidates(events, run_start, run_end):
    """
    Grab every potential boundary signal in this window along with what kind
    it is -- we don't apply weights or clustering here, that happens per
    config so we only have to do this scan once per session.
    """
    raw = []  # (ts, kind) where kind in {"clipboard", "paste_copy", "idle_<gap_ms>"}
    for e in events:
        ts_iso = e.get("timestamp_iso")
        if not ts_iso:
            continue
        ts = parse_iso(ts_iso)
        if not (run_start < ts < run_end):
            continue

        et = e.get("event_type")
        if et == "clipboard_change":
            raw.append((ts, "clipboard"))
        elif et == "shortcut":
            hint = (e.get("payload") or {}).get("action_hint")
            if hint in ("paste", "copy"):
                raw.append((ts, "paste_copy"))

        gap = (e.get("correlation") or {}).get("ms_since_last_event")
        if gap is not None:
            raw.append((ts, f"idle_{gap}"))

    return raw


def cluster_and_score(raw_candidates, cfg):
    """Apply one config's weights/threshold/window to a session's raw candidate list."""
    weighted = []
    for ts, kind in raw_candidates:
        if kind == "clipboard":
            w = cfg["w_clipboard"]
        elif kind == "paste_copy":
            w = cfg["w_paste_copy"]
        elif kind.startswith("idle_"):
            gap_ms = int(kind.split("_")[1])
            w = cfg["w_idle"] if gap_ms >= cfg["idle_gap_ms"] else 0
        else:
            w = 0
        if w > 0:
            weighted.append((ts, w))

    if not weighted:
        return []

    weighted.sort(key=lambda x: x[0])
    clusters = [[weighted[0]]]
    for ts, w in weighted[1:]:
        if (ts - clusters[-1][-1][0]).total_seconds() <= cfg["cluster_window_sec"]:
            clusters[-1].append((ts, w))
        else:
            clusters.append([(ts, w)])

    boundaries = []
    for cluster in clusters:
        if sum(w for _, w in cluster) >= cfg["min_score"]:
            boundaries.append(cluster[len(cluster) // 2][0])
    return boundaries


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


def nearest_dist(sorted_list, target):
    idx = bisect.bisect_left(sorted_list, target)
    dists = []
    if idx < len(sorted_list):
        dists.append(abs((sorted_list[idx] - target).total_seconds()))
    if idx > 0:
        dists.append(abs((sorted_list[idx - 1] - target).total_seconds()))
    return min(dists) if dists else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--tolerance-sec", type=float, default=10.0)
    args = parser.parse_args()

    data_root = Path(args.data_root)
    session_dirs = sorted(p for p in data_root.iterdir() if p.is_dir() and p.name.startswith("ses_"))

    label_map = build_label_map(data_root)

    # precompute the stuff that doesn't depend on config: route runs, raw
    # candidates per run, and gt case starts, once per session
    per_session_data = []
    for session_dir in tqdm(session_dirs, desc="precomputing per-session data"):
        events = load_session_events(session_dir)
        if not events:
            continue
        last_ts = parse_iso(events[-1]["timestamp_iso"])
        route_runs = build_route_runs(events, session_end=last_ts)
        if not route_runs:
            continue
        gt_starts = load_gt_case_starts(session_dir)
        if not gt_starts:
            continue

        runs_with_candidates = []
        for run_start, run_end, port, route in route_runs:
            raw = extract_raw_candidates(events, run_start, run_end)
            runs_with_candidates.append((run_start, run_end, raw))

        per_session_data.append((session_dir.name, runs_with_candidates, gt_starts))

    print(f"\n{len(per_session_data)} sessions with both L3 data and gt.jsonl available\n")
    print(f"{'config':<32} {'recall':>8} {'precision':>10} {'F1':>8} {'seg/case':>10}")
    print("-" * 72)

    for config_name, cfg in CONFIGS.items():
        recalls, precisions, ratios = [], [], []

        for session_id, runs_with_candidates, gt_starts in per_session_data:
            pred_boundaries = []
            for run_start, run_end, raw in runs_with_candidates:
                sub = cluster_and_score(raw, cfg)
                pred_boundaries.append(run_start)
                pred_boundaries.extend(sub)
            pred_boundaries.append(runs_with_candidates[-1][1])  # final run's end
            pred_boundaries = sorted(set(pred_boundaries))

            n_segments = len(pred_boundaries) - 1
            if n_segments <= 0:
                continue

            matched_gt = sum(1 for gt in gt_starts
                              if (d := nearest_dist(pred_boundaries, gt)) is not None and d <= args.tolerance_sec)
            matched_pred = sum(1 for pb in pred_boundaries
                                if (d := nearest_dist(gt_starts, pb)) is not None and d <= args.tolerance_sec)

            recalls.append(matched_gt / len(gt_starts))
            precisions.append(matched_pred / len(pred_boundaries))
            ratios.append(n_segments / len(gt_starts))

        avg_r = sum(recalls) / len(recalls)
        avg_p = sum(precisions) / len(precisions)
        f1 = 2 * avg_p * avg_r / (avg_p + avg_r) if (avg_p + avg_r) > 0 else 0
        avg_ratio = sum(ratios) / len(ratios)

        print(f"{config_name:<32} {avg_r*100:7.1f}% {avg_p*100:9.1f}% {f1*100:7.1f}% {avg_ratio:9.2f}")


if __name__ == "__main__":
    main()
