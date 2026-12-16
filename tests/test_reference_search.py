import math
import unittest

from src.reference_search import ReferenceSearch, parse_library


def entry(identity, mz, peaks):
    return {"id": identity, "name": "Reference " + identity,
            "smiles": "CCO", "precursor_mz": mz, "peaks": peaks}


class ReferenceSearchTests(unittest.TestCase):
    def test_mass_filtering_similarity_and_signed_mass_error(self):
        similar = entry("similar", 99.999, [[20.002, 10], [31, 20]])
        unrelated = entry("unrelated", 100, [[41, 10], [52, 20]])
        outside = entry("outside", 100.004, [[20, 1], [31, 2]])
        search = ReferenceSearch(parse_library([unrelated, outside, similar]))
        result = search.search({"precursor_mz": 100, "peaks": [[31, 100], [20, 50]], "limit": 1})
        self.assertEqual(result["candidate_count"], 2)
        hit, = result["matches"]
        self.assertEqual(hit["id"], "similar")
        self.assertAlmostEqual(hit["mass_error_ppm"], -10)
        self.assertAlmostEqual(hit["score"], 1)
        self.assertEqual(hit["matched_peaks"], 2)

    def test_fragment_matching_is_one_to_one(self):
        library = [entry("one", 100, [[20, 5]])]
        result = ReferenceSearch(parse_library(library)).search({
            "precursor_mz": 100, "peaks": [[19.99, 2], [20.01, 4]],
        })
        hit, = result["matches"]
        self.assertEqual(hit["matched_peaks"], 1)
        self.assertAlmostEqual(hit["score"], 4 / math.hypot(2, 4))

    def test_empty_mass_window_returns_empty_result(self):
        search = ReferenceSearch(parse_library([entry("one", 105, [[20, 5]])]))
        self.assertEqual(
            search.search({"precursor_mz": 100, "peaks": [[20, 1]]}),
            {"candidate_count": 0, "matches": []},
        )

    def test_invalid_query_and_reference_are_rejected(self):
        reference = entry("one", 100, [[20, 5]])
        with self.assertRaisesRegex(ValueError, "duplicates"):
            parse_library([reference, reference])
        search = ReferenceSearch(parse_library([reference]))
        for changes in (
            {"precursor_mz": float("inf")},
            {"peaks": [[20, 0]]},
            {"peaks": [[20, float("nan")]]},
            {"peaks": [[20, True]]},
            {"fragment_tolerance_da": 0.6},
            {"limit": True},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                search.search({"precursor_mz": 100, "peaks": [[20, 2]], **changes})
