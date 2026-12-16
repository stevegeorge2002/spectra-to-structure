import json
from pathlib import Path
import unittest

from src.evaluate_model import evaluate_model
from src.reference_search import ReferenceSearch, load_library


ROOT = Path(__file__).resolve().parents[1]


class FixtureModelProvider:
    def __init__(self):
        self.calls = 0

    def status(self):
        return {"enabled": True, "model": "fixture"}

    def rerank(self, _prompt, candidate_ids):
        self.calls += 1
        return [
            {"id": identity, "score": 0.5, "reason": "Fixture ranking"}
            for identity in reversed(candidate_ids)
        ]


class ModelEvaluationTests(unittest.TestCase):
    def test_model_and_baseline_metrics_use_the_same_retrieved_candidate_set(self):
        library = load_library(ROOT / "examples" / "massbank_isomer_library.json")
        cases = json.loads(
            (ROOT / "examples" / "queries_massbank_isomers.json").read_text(encoding="utf-8")
        )
        provider = FixtureModelProvider()

        result = evaluate_model(ReferenceSearch(library), cases, provider, 20, 0.02, 10)

        self.assertEqual(provider.calls, 11)
        self.assertEqual(result["model_name"], "fixture")
        self.assertEqual(result["baseline"]["top_1_hits"], 8)
        self.assertEqual(result["model"]["top_1_hits"], 3)
        self.assertEqual(result["model"]["top_k_hits"], 11)
        self.assertTrue(all(case["candidate_count"] == 2 for case in result["queries"]))
        self.assertEqual(len(result["queries"]), 11)
