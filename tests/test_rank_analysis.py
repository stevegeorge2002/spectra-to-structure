import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from src.rank_analysis import RankPair, read_pairs, summarize


SCRIPT = Path(__file__).resolve().parents[1] / "src" / "rank_analysis.py"
HEADER = "molecule_id,before_rank,after_rank\n"


class RankAnalysisTests(unittest.TestCase):
    def test_summary_counts_misses_in_the_denominator(self):
        pairs = [
            RankPair("a", 2, 1),
            RankPair("b", 1, 5),
            RankPair("c", None, 25),
            RankPair("d", 25, None),
            RankPair("e", None, None),
        ]
        result = summarize(pairs, samples=200, seed=4)

        self.assertEqual((result["improved"], result["regressed"], result["unchanged"]), (2, 2, 1))
        self.assertEqual(result["before"]["top_25_hits"], 3)
        self.assertEqual(result["after"]["top_5_hits"], 2)
        self.assertAlmostEqual(result["before"]["mrr_at_25"], 1.54 / 5)
        self.assertAlmostEqual(result["after"]["mrr_at_25"], 1.24 / 5)
        self.assertAlmostEqual(result["delta_mrr_at_25"], -0.06)
        self.assertEqual(result, summarize(list(reversed(pairs)), samples=200, seed=4))

    def test_bootstrap_resamples_paired_deltas(self):
        pairs = [RankPair("a", 2, 1), RankPair("b", None, 2)]
        self.assertEqual(summarize(pairs, samples=100, seed=0)["paired_bootstrap_ci_95"], [0.5, 0.5])
        self.assertIsNone(summarize(pairs[:1], samples=100, seed=0)["paired_bootstrap_ci_95"])

    def test_rejects_ambiguous_or_invalid_inputs(self):
        for body, error in (
            ("a,2,1\na,1,2\n", "duplicate molecule_id"),
            ("a,0,1\n", "must be blank or an integer"),
            ("a,1,26\n", "must be blank or an integer"),
            ("a,1\n", "row does not match"),
            (",1,1\n", "molecule_id is blank"),
            ("", "at least one molecule"),
        ):
            with self.subTest(body=body), tempfile.TemporaryDirectory() as temp:
                ranks = Path(temp) / "ranks.csv"
                ranks.write_text(HEADER + body, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, error):
                    read_pairs(ranks)

    def test_cli_writes_summary_and_per_molecule_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            ranks = Path(temp) / "ranks.csv"
            details = Path(temp) / "changes.csv"
            ranks.write_text(HEADER + "a,,1\nb,5,\nc,2,2\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(ranks), "--details", str(details), "--bootstrap-samples", "200"],
                capture_output=True,
                text=True,
                check=True,
            )
            summary = json.loads(result.stdout)
            with details.open(newline="", encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            self.assertAlmostEqual(summary["delta_mrr_at_25"], 0.8 / 3)
            self.assertEqual([row["change"] for row in rows], ["improved", "regressed", "unchanged"])
            self.assertEqual(rows[0]["before_rank"], "")


if __name__ == "__main__":
    unittest.main()
