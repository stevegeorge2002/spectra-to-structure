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

        self.assertEqual(result["labeled_queries"], 7)
        self.assertEqual(result["top_1_hits"], 6)
        self.assertEqual(result["top_k_hits"], 7)
        self.assertAlmostEqual(result["mrr_at_k"], 13 / 14)
        self.assertEqual(
            [case["id"] for case in result["queries"] if case["rank"] == 2],
            ["MSBNK-BAFG-CSL23111027463"],
        )
