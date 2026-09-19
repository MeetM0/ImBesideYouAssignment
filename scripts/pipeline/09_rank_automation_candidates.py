"""
Takes the table from 08_build_process_log.py and turns it into what step 2
actually asks for: for each process, how often it happens, how much time it
costs, how many people do it, whether it's handled consistently or not, and
a ranked automation priority list with the reasoning spelled out.

"Consistency" here is a stand-in for pm4py conformance checking -- we don't
have enough sub-step detail inside each segment to build a real per-process
model, so instead we look at how many distinct app-combinations ("variants")
show up for the same label. A label that's almost always handled with the
same set of apps is a much safer automation target than one with a dozen
different variants.

implementation_difficulty is the one number here that isn't computed from
data -- it's a judgment call per process based on what apps/systems are
involved, entered manually below after eyeballing the process table.

Usage:
    python3 scripts/pipeline/09_rank_automation_candidates.py --table docs/analysis/process_table.csv
"""

import argparse
from pathlib import Path

import pandas as pd

# Manual judgment call: 1 (easy) to 5 (hard) per label, based on what systems
# are involved and how much branching we saw in the raw segments. Fill this
# in properly once the frequency table below tells us which labels are
# actually worth spending time judging -- placeholder of 3 (medium) for
# anything not explicitly scored yet.
IMPLEMENTATION_DIFFICULTY = {
    "経費精算・給与変更": 2,      # mostly Edge alone, light doc touches
    "入社手続き": 3,              # consistent Edge+Word combo, but very predictable
    "契約管理": 4,                # heavy, consistent Word document editing
    "在庫管理": 2,
    "勤怠・休暇申請": 2,
    "発注管理": 2,
    "IT申請": 2,
    "福利厚生申請": 3,
    "支払処理": 3,
    "経費承認（管理職）": 3,
    "請求書承認・経費精算": 5,    # most fragmented app pattern, worst consistency
    "予算差異分析": 4, 
}
DEFAULT_DIFFICULTY = 3


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--table", required=True)
    parser.add_argument("--out", default="docs/analysis/automation_ranking.csv")
    args = parser.parse_args()

    df = pd.read_csv(args.table)

    grouped = df.groupby("label").agg(
        frequency=("label", "count"),
        total_time_sec=("duration_sec", "sum"),
        avg_time_sec=("duration_sec", "mean"),
        distinct_operators=("operator", "nunique"),
        distinct_variants=("apps_touched", "nunique"),
    ).reset_index()

    # variant_ratio close to 0 = handled almost the same way every time (good automation target)
    # variant_ratio close to 1 = handled differently basically every time (risky target)
    grouped["variant_ratio"] = grouped["distinct_variants"] / grouped["frequency"]
    grouped["consistency"] = 1 - grouped["variant_ratio"]

    grouped["difficulty"] = grouped["label"].map(IMPLEMENTATION_DIFFICULTY).fillna(DEFAULT_DIFFICULTY)

    # the actual ranking score -- frequent, time-consuming, consistent work
    # that's cheap to build wins; rare, quick, messy, or hard-to-build work loses
    grouped["priority_score"] = (
        grouped["total_time_sec"] * grouped["consistency"] / grouped["difficulty"]
    )
    grouped = grouped.sort_values("priority_score", ascending=False).reset_index(drop=True)
    grouped["rank"] = grouped.index + 1

    cols = ["rank", "label", "frequency", "total_time_sec", "avg_time_sec",
            "distinct_operators", "distinct_variants", "consistency", "difficulty", "priority_score"]
    grouped = grouped[cols]

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    grouped.to_csv(out_path, index=False)

    print(f"\nwrote ranked candidates to {out_path}\n")
    print(grouped.to_string(index=False, float_format=lambda x: f"{x:.1f}"))

    print("\nnote: 'difficulty' is unset (default=3/medium) for any label not")
    print("manually scored in IMPLEMENTATION_DIFFICULTY at the top of this script --")
    print("worth going back and setting real values for at least the top few")
    print("candidates once you've looked at what systems/apps each one touches.")


if __name__ == "__main__":
    main()
