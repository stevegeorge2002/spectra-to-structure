"""Score aligned CASMI exports of SMILES or tautomer-canonical InChIKey14."""

import argparse
import csv
import json
import re
from functools import lru_cache
from pathlib import Path

if __package__:
    from .rank_analysis import CUTOFF, INPUT_FIELDS, stage_metrics
else:
    from rank_analysis import CUTOFF, INPUT_FIELDS, stage_metrics


KEY = re.compile(r"[A-Z]{14}")


def smiles_to_key():
    try:
        from rdkit import Chem
        from rdkit.Chem.MolStandardize import rdMolStandardize
    except ImportError as error:
        raise ValueError("SMILES scoring requires RDKit from requirements.txt") from error
    enumerator = rdMolStandardize.TautomerEnumerator()

    @lru_cache(maxsize=8192)
    def canonical_key(smiles):
        molecule = Chem.MolFromSmiles(smiles)
        if molecule is None:
            raise ValueError("invalid SMILES")
        key = Chem.MolToInchiKey(enumerator.Canonicalize(molecule)).split("-", 1)[0]
        if not KEY.fullmatch(key):
            raise ValueError("could not derive an InChIKey14 from SMILES")
        return key

    return canonical_key


def load_export(path, field, *, truth=False, normalize=None):
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != ["molecule_id", field]:
            raise ValueError(f"{path}: expected header molecule_id,{field}")
        for row in reader:
            line = f"{path}:{reader.line_num}"
            if None in row or None in row.values():
                raise ValueError(f"{line}: row does not match the header")
            molecule_id = row["molecule_id"].strip()
            if not molecule_id or molecule_id in rows:
                raise ValueError(f"{line}: molecule_id is empty or duplicated")
            keys = row[field].split()
            if truth and len(keys) != 1:
                raise ValueError(f"{line}: expected exactly one truth structure")
            if len(keys) > CUTOFF:
                raise ValueError(f"{line}: expected at most {CUTOFF} candidates")
            if normalize is None:
                if any(not KEY.fullmatch(key) for key in keys):
                    raise ValueError(f"{line}: expected uppercase InChIKey14 values")
            else:
                try:
                    keys = [normalize(value) for value in keys]
                except ValueError as error:
                    raise ValueError(f"{line}: {error}") from error
            rows[molecule_id] = keys
    if not rows:
        raise ValueError(f"{path}: export contains no molecules")
    return rows


def score(truth, candidates, source):
    missing = truth.keys() - candidates.keys()
    extra = candidates.keys() - truth.keys()
    if missing or extra:
        raise ValueError(f"{source}: molecule IDs differ from truth ({len(missing)} missing, {len(extra)} extra)")
    return {
        molecule_id: next(
            (rank for rank, key in enumerate(candidates[molecule_id], start=1) if key == keys[0]),
            None,
        )
        for molecule_id, keys in truth.items()
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("truth", type=Path, help="CSV with molecule_id and the truth structure")
    parser.add_argument("before", type=Path, help="CSV with molecule_id and space-separated candidates in rank order")
    parser.add_argument("after", type=Path, help="same format as before")
    parser.add_argument("--input-format", choices=("key", "smiles"), default="key")
    parser.add_argument("--paired", type=Path, help="optional output for src/rank_analysis.py")
    args = parser.parse_args()
    try:
        fields = {
            "key": ("truth_key", "candidate_keys"),
            "smiles": ("truth_smiles", "candidate_smiles"),
        }
        truth_field, candidate_field = fields[args.input_format]
        normalize = smiles_to_key() if args.input_format == "smiles" else None
        truth = load_export(args.truth, truth_field, truth=True, normalize=normalize)
        before = score(truth, load_export(args.before, candidate_field, normalize=normalize), args.before)
        after = score(truth, load_export(args.after, candidate_field, normalize=normalize), args.after)
        if args.paired:
            inputs = (args.truth, args.before, args.after)
            if any(args.paired.resolve() == path.resolve() for path in inputs) or (
                args.paired.exists() and any(args.paired.samefile(path) for path in inputs)
            ):
                raise ValueError("--paired must differ from the input files")
            with args.paired.open("x", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(INPUT_FIELDS)
                writer.writerows((molecule_id, before[molecule_id], after[molecule_id]) for molecule_id in truth)
        before_metrics = stage_metrics(list(before.values()))
        after_metrics = stage_metrics(list(after.values()))
    except (OSError, csv.Error, ValueError) as error:
        parser.error(str(error))
    print(json.dumps({
        "molecules": len(truth),
        "before": before_metrics,
        "after": after_metrics,
        "delta_mrr_at_25": after_metrics["mrr_at_25"] - before_metrics["mrr_at_25"],
    }, indent=2))


if __name__ == "__main__":
    main()
