# Work Log

## Day 1 (extended exploration)

Set up environment/repo and extracted the full dataset (**63 Dataset A, 15 Dataset B**). Ran full-corpus exploration and confirmed **88.9% of sessions have L3 data**.

Validated segmentation signals against `gt.jsonl`:

* **(Port, route) → process:** ~100% deterministic after accounting for 3 portal apps using overlapping routes.
* **Route alone insufficient:** ~77% of route visits contain multiple ground-truth cases.
* **Clipboard events:** 76.1% of case starts have an event within 10s, but only ~27% of clipboard events indicate a case boundary → useful only as a secondary signal.
* Found some **screenshot/active_app mismatches**.

## Still pending

* v0 segmenter: `(port, route)` + secondary signals
* Segment scorer against `gt.jsonl`
* Activity-abstraction spec

## Day 2 (15/10/26)

Built the v0 segmenter (scripts/06_segment_v0.py): (port, route) changes via
browser_navigation events as the primary boundary, with a weighted secondary
signal (clipboard activity, paste/copy shortcuts, idle gaps) for splitting
multiple cases within one route-visit, since Day 1 found ~77% of route-visits
contain more than one real case.

First pass badly over-segmented (3.34 predicted segments per real gt case,
recall 95%, precision 64%, F1 76.5%). Tried tightening thresholds by hand
once - made things worse, not better (F1 dropped to 69.8%), which was a
useful lesson: raising a threshold cut real and false boundaries roughly
proportionally rather than cleanly separating them.

Instead of more manual guessing, built a small grid search (scripts/07_tune
_segmenter.py) testing 6 configurations at once, including a clipboard-only
baseline. Result: F1 stayed within a 1-point band (76.5-77.5%) across every
config tested, including the simplest one. Conclusion: the ceiling here is
set by the underlying signal quality (only ~27% of clipboard events are true
case boundaries, per Day 1's validation), not by threshold tuning - further
tuning this signal set has hit diminishing returns. Documented this as a
deliberate stopping point rather than continuing to chase marginal gains.

Locked the "paste_weighted_heavier" config (best segments-per-case ratio at
statistically-tied F1 ~77.2%) and generated the real segments.jsonl for
Dataset B. Checked label quality: 96.9% of Dataset B segments got real
OCR-derived business labels (not placeholder fallbacks), and the ports/
process names found are completely different from Dataset A's - good
evidence the approach generalizes rather than being overfit to A's specific
apps.

Added a window-title-based fallback for the small number of sessions with no
browser extension data at all, so every session contributes to the output
instead of being silently dropped (1/15 in B, 7/63 in A needed this).

Confirmed final segments.jsonl covers all 15 Dataset B sessions.

## Still pending
- Step 2: process mining analysis (pm4py) and automation candidate ranking
- Step 3: automation prototype
- Written activity-abstraction spec (still hasn't been written down formally,
  though the approach is fully implemented and validated in code)

## AI usage note
Used Claude for: Manual threshold tuning was moving the wrong direction
before wasting more time on it by hand.

