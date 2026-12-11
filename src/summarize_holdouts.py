"""Recompute the poster's checkpoint comparisons from the committed exports."""

import csv
from decimal import Decimal
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / "results"
CHECKPOINTS = {
    "Public base pipeline": "0.465 base pipeline",
    "V2 neural consensus": "V2 neural consensus",
    "Neural weight 0.75": "CUSTOM (ranks 2-25 at 0.75)",
    "Fragment check + merge": "after fragment check + merge, before mass rule",
    "After neighbour network": "before external-library overlay",
    "Final output": "FINAL (all layers)",
}


def load_rows(filename):
    with (RESULTS / filename).open(encoding="utf-8", newline="") as source:
        return {row["layer"]: row for row in csv.DictReader(source)}


def report_delta(rows, fields, sample_size):
    mrr, top1, top5, top25 = fields
    weighted = rows[CHECKPOINTS["Neural weight 0.75"]]
    fragment = rows[CHECKPOINTS["Fragment check + merge"]]
    before = rows[CHECKPOINTS["After neighbour network"]]
    final = rows[CHECKPOINTS["Final output"]]
    fragment_gain = Decimal(fragment[mrr]) - Decimal(weighted[mrr])
    mrr_change = Decimal(final[mrr]) - Decimal(before[mrr])
    first_place_change = int(final[top1]) - int(before[top1])
    rank_one = Decimal(first_place_change) / sample_size
    print(f"  Fragment check MRR@25 change: {fragment_gain:+.4f}")
    print(f"  Final checkpoint MRR@25 change: {mrr_change:+.4f}")
    print(f"  Rank 1 contribution: {rank_one:+.4f}")
    print(f"  Ranks 2–25 contribution: {mrr_change - rank_one:+.4f}")
    counts = ", ".join(
        f"top-{k} {int(final[field]) - int(before[field]):+d}"
        for k, field in ((1, top1), (5, top5), (25, top25))
    )
    print(f"  Final checkpoint count changes: {counts}")
    print(f"  Final hits: {final[top1]}/{sample_size} at rank 1, "
          f"{final[top25]}/{sample_size} within the top 25")


def main():
    seed_zero = load_rows("holdout_scores_strict_fixed.csv")
    seed_one = load_rows("holdout_scores_strict_seed1.csv")
    clean_sample_size = 126  # Defined by the seed 0 clean column names.
    seed_one_size = int(seed_one[CHECKPOINTS["Final output"]]["molecules"])
    print(f"{'Checkpoint':28s}  Seed 0 clean ({clean_sample_size})  Seed 1 ({seed_one_size})")
    for label, key in CHECKPOINTS.items():
        clean = Decimal(seed_zero[key]["mrr_clean126"])
        seed = Decimal(seed_one[key]["mrr25"])
        print(f"{label:28s}  {clean:17.4f}  {seed:12.4f}")
    print("\nSeed 0 clean")
    report_delta(seed_zero, ("mrr_clean126", "top1_clean", "top5_clean", "top25_clean"), clean_sample_size)
    print("\nSeed 1")
    report_delta(seed_one, ("mrr25", "top1", "top5", "top25"), seed_one_size)


if __name__ == "__main__":
    main()
