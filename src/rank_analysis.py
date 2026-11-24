"""Compare paired top-25 ranks from two stages of a CASMI hold-out run."""

import argparse
import csv
import json
import random
import statistics
from dataclasses import dataclass
from pathlib import Path


INPUT_FIELDS = ("molecule_id", "before_rank", "after_rank")
CUTOFF = 25


def reciprocal_rank(rank: int | None) -> float:
    return 0.0 if rank is None else 1.0 / rank


@dataclass(frozen=True)
class RankPair:
    molecule_id: str
    before_rank: int | None
    after_rank: int | None

    @property
    def delta(self) -> float:
        return reciprocal_rank(self.after_rank) - reciprocal_rank(self.before_rank)

    @property
    def change(self) -> str:
        if self.delta > 0:
            return "improved"
        if self.delta < 0:
            return "regressed"
        return "unchanged"


def parse_rank(value: str, field: str, line: int) -> int | None:
    if not value.strip():
        return None
    try:
        rank = int(value)
    except ValueError:
        rank = 0
    if not 1 <= rank <= CUTOFF:
        raise ValueError(f"line {line}: {field} must be blank or an integer from 1 to {CUTOFF}")
    return rank


def read_pairs(path: Path) -> list[RankPair]:
    pairs = []
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames or []
        if len(set(headers)) != len(headers) or not set(INPUT_FIELDS).issubset(headers):
            raise ValueError("CSV needs unique headers including " + ", ".join(INPUT_FIELDS))
        for row in reader:
            line = reader.line_num
            if None in row or None in row.values():
                raise ValueError(f"line {line}: row does not match the header")
            molecule_id = row["molecule_id"].strip()
            if not molecule_id:
                raise ValueError(f"line {line}: molecule_id is blank")
            if molecule_id in seen:
                raise ValueError(f"line {line}: duplicate molecule_id {molecule_id!r}")
            seen.add(molecule_id)
            before = parse_rank(row["before_rank"], "before_rank", line)
            after = parse_rank(row["after_rank"], "after_rank", line)
            pairs.append(RankPair(molecule_id, before, after))
    if not pairs:
        raise ValueError("CSV needs at least one molecule")
    return pairs


def stage_metrics(ranks: list[int | None]) -> dict:
    return {
        "mrr_at_25": statistics.mean(map(reciprocal_rank, ranks)),
        **{
            f"top_{cutoff}_hits": sum(rank is not None and rank <= cutoff for rank in ranks)
            for cutoff in (1, 5, CUTOFF)
        },
    }


def summarize(pairs: list[RankPair], samples: int, seed: int) -> dict:
    # A stable molecule order keeps the seeded interval independent of input row order.
    ordered = sorted(pairs, key=lambda pair: pair.molecule_id)
    deltas = [pair.delta for pair in ordered]
    interval = None
    if len(deltas) >= 2:
        rng = random.Random(seed)
        means = [sum(rng.choices(deltas, k=len(deltas))) / len(deltas) for _ in range(samples)]
        quantiles = statistics.quantiles(means, n=40, method="inclusive")
        interval = [quantiles[0], quantiles[-1]]
    return {
        "molecules": len(pairs),
        "before": stage_metrics([pair.before_rank for pair in pairs]),
        "after": stage_metrics([pair.after_rank for pair in pairs]),
        "improved": sum(delta > 0 for delta in deltas),
        "regressed": sum(delta < 0 for delta in deltas),
        "unchanged": sum(delta == 0 for delta in deltas),
        "delta_mrr_at_25": statistics.mean(deltas),
        "paired_bootstrap_ci_95": interval,
        "bootstrap_samples": samples,
        "bootstrap_seed": seed,
    }


def write_details(path: Path, pairs: list[RankPair]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow((*INPUT_FIELDS, "change", "delta_reciprocal_rank"))
        for pair in pairs:
            writer.writerow((pair.molecule_id, pair.before_rank, pair.after_rank, pair.change, pair.delta))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ranks", type=Path, help="paired-rank CSV for one hold-out")
    parser.add_argument("--details", type=Path, help="write per-molecule changes to this CSV")
    parser.add_argument("--bootstrap-samples", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    if args.bootstrap_samples < 2:
        parser.error("--bootstrap-samples must be at least 2")
    try:
        pairs = read_pairs(args.ranks)
        if args.details is not None and args.details.exists() and args.details.samefile(args.ranks):
            parser.error("--details must differ from the input file")
        summary = summarize(pairs, args.bootstrap_samples, args.seed)
        if args.details is not None:
            write_details(args.details, pairs)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
