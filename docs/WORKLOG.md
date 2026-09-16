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


## Day 3

Built Step 2: process mining analysis and automation candidate ranking.

scripts/08_build_process_log.py converts segments.jsonl into an analyzable
table - duration per segment, which apps got touched during it (proxy for
"how consistently is this handled"), and operator (machine_id). Also builds
a session-level trace log and runs it through pm4py to get a directly-
follows graph of which processes tend to happen back to back in one working
session (docs/session_dfg.png).

The DFG visually confirmed something useful: the one Dataset B session
without browser extension data (segmented via the window-title fallback
from Day 2) shows up as a completely separate, messy cluster of generic
"window_..." labeled nodes, visually distinct from the clean, meaningful
process names in the rest of the graph - a good visual demonstration of why
the fallback path is lower-confidence than the primary route-based approach.

scripts/09_rank_automation_candidates.py aggregates by process label:
frequency, total time cost, how many people do it, and a "consistency"
score based on how many different app-combinations show up for the same
label (fewer = more consistent = safer to automate).

First pass used a difficulty placeholder of 3 for everything. Went back and
set real difficulty scores per process based on actually inspecting the
apps_touched patterns - almost everything is dominated by Edge alone or
Edge+Word, good news for feasibility (mostly plain browser automation, no
deep legacy system integration needed anywhere in the top candidates).

Caught a methodology bug before finalizing: the priority score formula was
multiplying by frequency on top of total_time_sec, which already contains
frequency (total_time = frequency x avg_time) - effectively squaring
frequency's weight. Checked whether this actually changed the answer by
computing both versions side by side: the #1 candidate (経費精算・給与変更)
stayed #1 either way, only minor reordering further down the list. Fixed
the formula to the cleaner, non-double-counted version for the final report
number, and can now say the top recommendation is robust to that
methodological choice rather than an artifact of it.

Final Step 2 result: 経費精算・給与変更 (expense/payroll changes) is the
top automation candidate - highest frequency (142), highest total time
cost (~1603s), strong consistency (91% and mostly single-system browser
automation). 請求書承認・経費精算 was
considered and explicitly deprioritized despite decent volume, due to poor
consistency (72%) and the most fragmented handling pattern of any process.

Continued into Step 3 planning the same day. Checked whether the actual
mock portal (localhost web apps the workers used) is still reachable -
confirmed via curl that ports 5122/5123/5124/5132/5133 are all unreachable,
meaning the real target system only existed temporarily during the original
recording and no longer exists. Decided to build and test the automation
against a faithful reconstruction instead, and to be explicit about that
constraint in the report rather than pretending otherwise.

Built scripts/11 (screenshot isolation) to pull one representative
screenshot per process label into a browsable folder - confirmed visually
that 30 of 33 labels have a real, matching screenshot (the 3 missing ones
are all from the known low-quality fallback session and not relevent)

Got eyes on the actual target page for the #1 candidate
(経費精算・給与変更): it's the payroll-items route on the HR system,
showing a table of pending items (employee ID, name, change type, amount)
each with a status badge - 未処理 (not yet processed) or 登録済み
(registered/done). The automation task is concretely: find every 未処理 row
and perform whatever action flips it to 登録済み.

Noticed several other top-ranked processes (在庫管理, 勤怠・休暇申請,
発注管理, IT申請) share this exact same "list of pending items with a
status flag" pattern - same underlying frontend template, different data.
Decided to build one reusable automation engine (navigate to route -> find
pending rows -> process each -> confirm) with a small per-process config,
rather than one narrow script - covers all 5 similar processes for not much
more work than building one. Explicitly deferring 契約管理 (heavy,
consistent Word document editing - a different kind of automation problem)
and 請求書承認・経費精算 (already flagged in Step 2 as too inconsistent to
safely automate).
 
And thinking about different approch for the 38% of cases involving Word/Notepad!

Next: trace the exact click sequence on the payroll-items page (which
button, what order) before writing the engine's core loop, since we don't
want to guess the interaction pattern.

Also switched script naming going forward to descriptive names instead of
numbered prefixes.

## Still pending
- Step 3: trace exact click workflow, build generalized automation engine,
  extend to 5 processes
- Written activity-abstraction spec


