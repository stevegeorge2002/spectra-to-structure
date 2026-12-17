"""Structure-held-out validation for Enveda CASMI 2026, plus an MRR@25 replica of the official metric.

Protocol (see docs/RESULTS.md, "Hold-out definition"):
  * hold out whole structures (InChIKey14), never single spectra;
  * keep only the ten adducts the hidden test uses and spectra whose labelled precursor error is <= max_ppm_error;
  * optionally exclude structures present in external spectral libraries the pipeline searches (strict mode);
  * optionally keep only natural-product-like formulas (C/H/N/O/S/P/halogens, 157-1,159 Da), as in the test;
  * draw 1-16 spectra per molecule (median about 3) from the library the structure was chosen from;
  * class2 mode removes every spectrum of a held-out structure from the returned training data.

Scoring keys truth and predictions with the same function (RDKit tautomer canonicalisation -> InChIKey14),
exactly as the official metric does. Using the stored `inchikey14` column for truth was the second validation
bug documented in docs/RESULTS.md.

Usage:
  python src/casmi_eval.py holdout --train train.parquet --out hcomp --n 150 --seed 0 --strict EXT1 EXT2
  python src/casmi_eval.py score --submission submission.csv --truth hcomp/pseudo_truth.csv
"""

import argparse
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

TEST_ADDUCTS = {"[M+H]+", "[M+NH4]+", "[M-H2O+H]+", "[M-2H2O+H]+", "[M+Na]+", "[M+K]+",
                "[M-H]-", "[M-H2O-H]-", "[M+CH2O2-H]-", "[M+Cl]-"}
STRICT_LIBS = ("enveda-np-examples", "riken")          # timsTOF natural products first, then plant metabolites
NP_ELEMENTS = {"C", "H", "N", "O", "S", "P", "F", "Cl", "Br", "I"}
MASS_RANGE = (157.0, 1159.0)                           # monoisotopic range of the hidden test (Data page)
CUTOFF = 25


@lru_cache(maxsize=None)
def key14(smiles):
    """Tautomer-canonical InChIKey14, as computed by the official metric (None if unparsable)."""
    from rdkit import Chem
    from rdkit.Chem.MolStandardize import rdMolStandardize
    mol = Chem.MolFromSmiles(smiles) if isinstance(smiles, str) and smiles else None
    if mol is None:
        return None
    try:
        mol = _enumerator().Canonicalize(mol)
    except Exception:
        pass
    key = Chem.MolToInchiKey(mol)
    return key[:14] if key else None


@lru_cache(maxsize=1)
def _enumerator():
    from rdkit.Chem.MolStandardize import rdMolStandardize
    return rdMolStandardize.TautomerEnumerator()


def np_like(smiles):
    """True for natural-product-like structures: allowed elements only and mass inside the test range."""
    from rdkit import Chem
    from rdkit.Chem.Descriptors import ExactMolWt
    mol = Chem.MolFromSmiles(smiles) if isinstance(smiles, str) else None
    if mol is None:
        return False
    if any(a.GetSymbol() not in NP_ELEMENTS for a in mol.GetAtoms()):
        return False
    return MASS_RANGE[0] <= ExactMolWt(mol) <= MASS_RANGE[1]


def external_keys(paths):
    """InChIKey14 sets of external spectral libraries (parquet/csv with an inchikey14 or inchikey column)."""
    out = {}
    for p in paths:
        p = str(p)
        df = pd.read_parquet(p) if p.endswith(".parquet") else pd.read_csv(p, low_memory=False)
        col = next((c for c in df.columns if c.lower() == "inchikey14"), None) or \
              next(c for c in df.columns if "inchikey" in c.lower())
        keys = set(df[col].dropna().astype(str).str[:14])
        print(f"external_keys: {len(keys):,} structures from {p} (column {col})")
        out[p] = keys
    return out


def _n_spectra(rng, available):
    """1-16 spectra per molecule with median about 3, capped by what is available."""
    k = int(np.clip(rng.geometric(0.25), 1, 16))
    return max(1, min(k, available))


def make_holdout(train_path, out_dir, n_structures=150, mode="class2", seed=0, libs=None,
                 exclude_keys=None, np_like_only=False, max_ppm_error=None):
    """Write pseudo_test.parquet, train_minus_holdout.parquet, pseudo_sample_submission.csv,
    pseudo_truth.csv and holdout_report.json to out_dir; return the report."""
    assert mode in ("class1", "class2"), mode
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    train = pd.read_parquet(train_path)

    pool = train[train["adduct"].isin(TEST_ADDUCTS)]
    if max_ppm_error is not None and "precursor_error_ppm" in pool:
        pool = pool[pool["precursor_error_ppm"].abs() <= max_ppm_error]
    if libs:
        pool = pool[pool["ingest_lib"].isin(libs)]
    exclude_keys = set(exclude_keys or ())
    pool = pool[~pool["inchikey14"].isin(exclude_keys)]

    # one candidate library per structure: the first in `libs` order that has spectra of it
    order = {lib: i for i, lib in enumerate(libs or sorted(pool["ingest_lib"].unique()))}
    first = (pool.assign(_o=pool["ingest_lib"].map(order))
                 .sort_values("_o").drop_duplicates("inchikey14")[["inchikey14", "ingest_lib", "normalized_smiles"]])
    if np_like_only:
        first = first[first["normalized_smiles"].map(np_like)]
    if libs:  # fill library by library, so timsTOF natural products come first
        picked = []
        for lib in libs:
            cand = first[first["ingest_lib"] == lib]
            take = min(len(cand), n_structures - len(picked))
            if take > 0:
                picked += list(cand.sample(n=take, random_state=int(rng.integers(1 << 31)))["inchikey14"])
    else:
        picked = list(first.sample(n=min(n_structures, len(first)), random_state=seed)["inchikey14"])
    lib_of = dict(zip(first["inchikey14"], first["ingest_lib"]))

    rows, truth = [], []
    for i, ik in enumerate(picked):
        spectra = pool[(pool["inchikey14"] == ik) & (pool["ingest_lib"] == lib_of[ik])]
        k = _n_spectra(rng, len(spectra))
        chosen = spectra.sample(n=k, random_state=int(rng.integers(1 << 31)))
        mid = f"h_{seed}_{i:04d}"
        rows.append(chosen.assign(molecule_id=mid))
        truth.append(dict(molecule_id=mid, smiles=chosen["normalized_smiles"].iloc[0], inchikey14=ik,
                          ingest_lib=lib_of[ik], n_spectra=k))
    held = pd.concat(rows, ignore_index=True)
    truth = pd.DataFrame(truth)

    test_cols = ["molecule_id", "spectrum_id", "ms2_mzs", "ms2_normalized_intensities", "base_peak_intensity",
                 "adduct", "ionization_mode", "instrument_type", "precursor_mz", "collision_energy_ev",
                 "collision_energy_orig", "collision_energy_orig_units"]
    held[[c for c in test_cols if c in held]].to_parquet(out / "pseudo_test.parquet", index=False)
    if mode == "class2":
        kept = train[~train["inchikey14"].isin(set(picked))]
    else:
        kept = train[~train["spectrum_id"].isin(set(held["spectrum_id"]))]
    kept.to_parquet(out / "train_minus_holdout.parquet", index=False)
    truth.to_csv(out / "pseudo_truth.csv", index=False)
    pd.DataFrame({"molecule_id": truth["molecule_id"], "smiles": "CCO"}).to_csv(
        out / "pseudo_sample_submission.csv", index=False)

    report = {"mode": mode, "seed": seed, "structures": int(len(truth)), "spectra": int(len(held)),
              "median_spectra_per_molecule": float(truth["n_spectra"].median()),
              "by_library": truth["ingest_lib"].value_counts().to_dict(),
              "train_rows_kept": int(len(kept)), "train_rows_total": int(len(train)),
              "candidate_structures_excluded_as_external": int(train["inchikey14"].isin(exclude_keys).groupby(
                  train["inchikey14"]).any().sum()) if exclude_keys else 0,
              "max_ppm_error": max_ppm_error}
    (out / "holdout_report.json").write_text(json.dumps(report, indent=2))
    return report


def mrr25(submission, truth):
    """MRR@25 with identical keying of truth and predictions. Accepts paths or DataFrames."""
    sub = pd.read_csv(submission, dtype=str, keep_default_na=False) if not isinstance(submission, pd.DataFrame) \
        else submission
    tru = pd.read_csv(truth) if not isinstance(truth, pd.DataFrame) else truth
    lists = dict(zip(sub["molecule_id"], sub["smiles"].str.split(";")))
    rr, top1, top5, top25 = [], 0, 0, 0
    for mid, smi in zip(tru["molecule_id"], tru["smiles"]):
        target = key14(smi)
        keys = []
        for s in lists.get(mid, [])[:CUTOFF]:
            k = key14(s)
            if k not in keys:          # only the first correct guess counts
                keys.append(k)
        rank = keys.index(target) + 1 if target in keys else 0
        rr.append(1.0 / rank if rank else 0.0)
        top1 += rank == 1
        top5 += 0 < rank <= 5
        top25 += rank > 0
    return {"mrr25": round(float(np.mean(rr)), 4) if rr else 0.0, "molecules": len(rr),
            "top1": top1, "top5": top5, "top25": top25, "missing_from_list": len(rr) - top25}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("holdout")
    h.add_argument("--train", required=True)
    h.add_argument("--out", required=True)
    h.add_argument("--n", type=int, default=150)
    h.add_argument("--seed", type=int, default=0)
    h.add_argument("--mode", default="class2", choices=["class1", "class2"])
    h.add_argument("--strict", nargs="*", default=None,
                   help="external library files; enables strict mode (exclusions, NP-like, 10 ppm, STRICT_LIBS)")
    s = sub.add_parser("score")
    s.add_argument("--submission", required=True)
    s.add_argument("--truth", required=True)
    a = ap.parse_args()
    if a.cmd == "holdout":
        kw = {}
        if a.strict is not None:
            kw = dict(libs=STRICT_LIBS, exclude_keys=set().union(*external_keys(a.strict).values()) if a.strict
                      else set(), np_like_only=True, max_ppm_error=10.0)
        print(json.dumps(make_holdout(a.train, a.out, a.n, mode=a.mode, seed=a.seed, **kw), indent=2))
    else:
        print(json.dumps(mrr25(a.submission, a.truth), indent=2))


if __name__ == "__main__" and "ipykernel" not in __import__("sys").modules:
    main()
