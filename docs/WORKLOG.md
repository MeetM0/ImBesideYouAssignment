# Work Log

## Day 0-1 (extended exploration)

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

## Day 2 (15/09/26)

Built the v0 segmenter (scripts/pipeline/06_segment_v0.py): (port, route) changes via
browser_navigation events as the primary boundary, with a weighted secondary
signal (clipboard activity, paste/copy shortcuts, idle gaps) for splitting
multiple cases within one route-visit, since Day 1 found ~77% of route-visits
contain more than one real case.

First pass badly over-segmented (3.34 predicted segments per real gt case,
recall 95%, precision 64%, F1 76.5%). Tried tightening thresholds by hand
once - made things worse, not better (F1 dropped to 69.8%), which was a
useful lesson: raising a threshold cut real and false boundaries roughly
proportionally rather than cleanly separating them.

Instead of more manual guessing, built a small grid search (scripts/pipeline/07_tune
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
- AI usage note
    Used Claude for: Manual threshold tuning was moving the wrong direction
    before wasting more time on it by hand.


## Day 3 (16/09/26)

Built Step 2: process mining analysis and automation candidate ranking.

* Converted `segments.jsonl` into a process log with duration, apps touched, and operator data. Also generated a session-level trace and directly-follows graph using pm4py.
* The DFG showed the Dataset B fallback session as a separate cluster of generic `window_...` labels, confirming that the fallback approach is lower-confidence than the main route-based approach.
* Ranked processes using frequency, total time, number of operators, and consistency. Replaced the initial placeholder difficulty scores with scores based on the actual app patterns.
* Found and fixed a scoring issue where frequency was effectively counted twice. The top candidate remained the same after correction.
* Final Step 2 result: 経費精算・給与変更 was the top candidate with 142 occurrences, ~1603s total time, and 91% consistency. 請求書承認・経費精算 was deprioritized due to its lower consistency (72%).
* Confirmed the original target web apps are no longer reachable, so Step 3 will use a faithful local reconstruction.
* Reviewed screenshots and confirmed the top candidate uses a pending-items table with employee details and status badges. The task is to process `未処理` rows and move them to `登録済み`.
* Found that 5 other processes use the same table pattern, so planned one reusable automation engine with per-process configs instead of separate scripts.
* Deferred 契約管理 due to its Word-heavy workflow and 請求書承認・経費精算 due to inconsistent handling.
* Planned to trace the exact click sequence before implementing the automation rather than guessing the workflow.
* Switched to descriptive script names instead of numbered prefixes.

## Still pending

* Step 3: trace exact click workflow, build generalized automation engine, and extend to 5 processes
* Written activity-abstraction spec


## Day 4 (17/09/26)

* Checked the 38% of in-scope cases involving Notepad/Word. OCR review across all 5 processes showed the notes follow the same fixed format, so a simple template is enough. No AI agent is needed.
* Investigated port 5134, which had 2476 events but was missing from the label map. Labels were scattered across 18 processes, with no clear dominant process, and only 64 events were actual browser navigation. This matched the stale/cross-tab issue found on Day 1. Confirmed `segments.jsonl` correctly excludes this port.
* Built Step 3 using a small Flask mock portal. The mock matches the fields and table structure found from screenshots/OCR.
* Built one config-based Playwright automation for all 5 processes. Each process only needs its label and note template in the config.
* Found and fixed a bug where `run_summary.csv` was being overwritten on every run. Changed it to append mode with a header check.
* Completed a full run across all 5 processes. Re-running it found no new items, confirming idempotent behavior.
* Verified the real payroll workflow: row → note → comment → confirm.
* Updated the mock portal and automation engine to match the verified flow.
* AI usage note
    Used Claude for: Help review the OCR findings, identify the common note format, 
    debug the run_summary.csv overwrite issue

## Still pending

* Restructuring the repository
* Final report covering Step 2 findings, Step 3, time allocation, and risks

## Day 5 (18/09/26)

* Finalization & Validation
* Hardened the automation engine with Edge → Chrome → Playwright Chromium browser fallback and clean failure handling.
* Added an Excel summary report with Summary, Needs Review, and All Processed sheets.
* Measured the environment size at ~650 MB and documented the dependency footprint.

## Day 6(19/09/26)
* Restructured the repository by purpose: pipeline, checks, automation, analysis, and logs.
* Revalidated all report numbers: 870 segments, 9,656s total time, and 462 segments / 4,826s for the five target processes.
* Confirmed all 15 Dataset B sessions are covered and no dataset/venv files were committed.
* Completed the final report with findings, ranking, implementation, risks, impact estimate, and future work.
* AI usage note
    Used Claude for: Help review the final validation results, identify documentation gaps, 
    improve the final report and error-handling documentation.

