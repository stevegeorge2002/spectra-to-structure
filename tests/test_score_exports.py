from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "src" / "score_exports.py"
A = "A" * 14
B = "B" * 14
C = "C" * 14


class ScoreExportsTests(unittest.TestCase):
    def test_cli_scores_in_truth_order_preserves_misses_and_exports_pairs(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            truth, before, after, paired = (root / f"{name}.csv" for name in ("truth", "before", "after", "paired"))
            truth.write_text(f"molecule_id,truth_key\nx,{A}\ny,{B}\nz,{C}\n")
            before.write_text(f"molecule_id,candidate_keys\ny,{A} {A} {B}\nz,\nx,{A} {A}\n")
            after.write_text(f"molecule_id,candidate_keys\nz,\nx,\ny,{B}\n")
            run = subprocess.run(
                [sys.executable, str(SCRIPT), str(truth), str(before), str(after), "--paired", str(paired)],
                check=True, capture_output=True, text=True,
            )
            result = json.loads(run.stdout)
            self.assertEqual(result["molecules"], 3)
            self.assertAlmostEqual(result["before"]["mrr_at_25"], (1 + 1 / 3) / 3)
            self.assertAlmostEqual(result["after"]["mrr_at_25"], 1 / 3)
            self.assertEqual(result["before"]["top_25_hits"], 2)
            self.assertEqual(paired.read_text(), "molecule_id,before_rank,after_rank\nx,1,\ny,3,1\nz,,\n")

    def test_cli_rejects_missing_export_instead_of_counting_a_miss(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            truth, predictions = root / "truth.csv", root / "predictions.csv"
            truth.write_text(f"molecule_id,truth_key\nx,{A}\ny,{B}\n")
            predictions.write_text(f"molecule_id,candidate_keys\nx,{A}\n")
            run = subprocess.run(
                [sys.executable, str(SCRIPT), str(truth), str(predictions), str(predictions)],
                capture_output=True, text=True,
            )
            self.assertEqual(run.returncode, 2)
            self.assertIn("1 missing, 0 extra", run.stderr)

    @unittest.skipUnless(find_spec("rdkit"), "RDKit is required for SMILES input")
    def test_cli_matches_tautomers_using_the_same_key_rule(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            truth, predictions = root / "truth.csv", root / "predictions.csv"
            truth.write_text("molecule_id,truth_smiles\nx,CC(=O)C\n")
            predictions.write_text("molecule_id,candidate_smiles\nx,CO C=C(C)O\n")
            run = subprocess.run(
                [sys.executable, str(SCRIPT), str(truth), str(predictions), str(predictions), "--input-format", "smiles"],
                check=True, capture_output=True, text=True,
            )
            self.assertEqual(json.loads(run.stdout)["before"]["mrr_at_25"], 0.5)
