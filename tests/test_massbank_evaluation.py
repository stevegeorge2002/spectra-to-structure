import json
from pathlib import Path
import unittest

from src.evaluate_reference_demo import evaluate
from src.reference_search import ReferenceSearch, load_library


ROOT = Path(__file__).resolve().parents[1]


class MassBankEvaluationTests(unittest.TestCase):
    def test_cc_by_isomer_benchmark_is_reproducible(self):
        library = load_library(ROOT / "examples" / "massbank_isomer_library.json")
        cases = json.loads(
            (ROOT / "examples" / "queries_massbank_isomers.json").read_text(encoding="utf-8")
        )

        result = evaluate(ReferenceSearch(library), cases, 20, 0.02, 10)

        self.assertEqual(len(library), 6)
        self.assertEqual(result["labeled_queries"], 11)
        self.assertEqual(result["top_1_hits"], 8)
        self.assertEqual(result["top_k_hits"], 11)
        self.assertAlmostEqual(result["mrr_at_k"], 19 / 22)
        self.assertTrue(all(case["returned_candidates"] == 2 for case in result["queries"]))
        self.assertEqual(
            [case["id"] for case in result["queries"] if case["rank"] == 2],
            [
                "MSBNK-BAFG-CSL23111027463",
                "MSBNK-mFam-MC20_001917",
                "MSBNK-mFam-MC20_001918",
            ],
        )
