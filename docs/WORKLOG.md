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

