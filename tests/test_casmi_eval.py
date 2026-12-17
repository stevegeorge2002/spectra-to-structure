"""Tests for the hold-out builder and the MRR@25 replica in src/casmi_eval.py."""

import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import casmi_eval as ce  # noqa: E402

SMILES = ["OC1=CC=CC=C1C(=O)O", "CN1C=NC2=C1C(=O)N(C)C(=O)N2C", "OCC1OC(O)C(O)C(O)C1O",
          "O=C1C=C(c2ccccc2)Oc2cc(O)cc(O)c21", "CC(=O)Nc1ccc(O)cc1", "C[Sn](C)(C)Cl"]


def fake_train():
    rows = []
    for i, smi in enumerate(SMILES):
        ik = ce.key14(smi)
        for j in range(6):
            rows.append(dict(spectrum_id=f"s{i}_{j}", inchikey14=ik, normalized_smiles=smi,
                             ingest_lib="riken" if i % 2 else "enveda-np-examples",
                             adduct="[M+H]+" if j < 5 else "[M+2H]2+", precursor_error_ppm=50.0 if j == 0 else 1.0,
                             ms2_mzs=[100.0], ms2_normalized_intensities=[1.0], precursor_mz=200.0))
    return pd.DataFrame(rows)


class HoldoutTest(unittest.TestCase):
    def build(self, **kw):
        tmp = Path(tempfile.mkdtemp())
        fake_train().to_parquet(tmp / "train.parquet")
        rep = ce.make_holdout(tmp / "train.parquet", tmp / "out", n_structures=10, seed=0, **kw)
        return tmp / "out", rep

    def test_strict_filters(self):
        out, rep = self.build(libs=ce.STRICT_LIBS, np_like_only=True, max_ppm_error=10.0,
                              exclude_keys={ce.key14(SMILES[0])})
        test = pd.read_parquet(out / "pseudo_test.parquet")
        truth = pd.read_csv(out / "pseudo_truth.csv")
        kept = pd.read_parquet(out / "train_minus_holdout.parquet")
        self.assertNotIn(ce.key14(SMILES[0]), set(truth.inchikey14))        # external structure excluded
        self.assertNotIn(ce.key14(SMILES[5]), set(truth.inchikey14))        # tin compound is not NP-like
        self.assertTrue(set(test.adduct) <= ce.TEST_ADDUCTS)                # only test adducts
        self.assertFalse(test.spectrum_id.str.endswith("_0").any())         # 50 ppm spectra dropped
        self.assertFalse(set(truth.inchikey14) & set(kept.inchikey14))      # class 2: structures fully removed
        self.assertEqual(rep["structures"], 3)                       # paracetamol (151 Da) is below 157 Da

    def test_seed_is_deterministic(self):
        _, a = self.build(libs=ce.STRICT_LIBS)
        _, b = self.build(libs=ce.STRICT_LIBS)
        self.assertEqual(a, b)


class Mrr25Test(unittest.TestCase):
    def test_scores_tautomers_and_ranks(self):
        truth = pd.DataFrame({"molecule_id": ["a", "b", "c"],
                              "smiles": ["OC1=CC=CC=C1C(=O)O", "CC(=O)Nc1ccc(O)cc1", "OCC1OC(O)C(O)C(O)C1O"]})
        sub = pd.DataFrame({"molecule_id": ["a", "b", "c"],
                            "smiles": ["O=C(O)c1ccccc1O",                     # same molecule, other SMILES -> rank 1
                                       "CCO;CC(=O)Nc1ccc(O)cc1",              # rank 2
                                       "CCO;CCCO"]})                          # miss
        r = ce.mrr25(sub, truth)
        self.assertEqual((r["top1"], r["top5"], r["top25"]), (1, 2, 2))
        self.assertAlmostEqual(r["mrr25"], round((1 + 0.5 + 0) / 3, 4))


if __name__ == "__main__":
    unittest.main()
