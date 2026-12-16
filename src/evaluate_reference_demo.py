"""Evaluate ranked reference-library candidates against labeled query spectra."""

import argparse
import json
from pathlib import Path

if __package__:
    from .reference_search import ReferenceSearch, load_library
else:
    from reference_search import ReferenceSearch, load_library

DATA = Path(__file__).resolve().parents[1] / "examples"


def demo_cases():
    return [
        {
            "id": "benzyl-alcohol-with-mass-jitter",
            "expected_id": "demo-benzyl-alcohol",
            "query": json.loads((DATA / "query_demo.json").read_text(encoding="utf-8")),
        },
        {
            "id": "same-mass-cresol-confuser",
            "expected_id": "demo-p-cresol",
            "query": {
                "precursor_mz": 109.0646,
                "peaks": [[51.025, 19], [65.040, 43], [79.052, 95], [91.056, 20], [106.060, 12], [107.051, 22]],
            },
        },
        {
            "id": "unique-mass-reference",
            "expected_id": "demo-acetaminophen",
            "query": {
                "precursor_mz": 152.0708,
                "peaks": [[65.041, 7], [80.049, 27], [93.036, 60], [110.059, 89], [134.059, 41]],
            },
        },
        {
            "id": "outside-library-mass-window",
            "expected_id": None,
            "query": {"precursor_mz": 175.1193, "peaks": [[57.070, 25], [71.085, 100], [95.085, 18]]},
        },
    ]


def evaluate(search, cases, mass_tolerance_ppm, fragment_tolerance_da, limit):
    if not isinstance(cases, list) or not cases:
        raise ValueError("cases must be a non-empty array")

    outcomes = []
    case_ids = set()
    for case in cases:
        if not isinstance(case, dict) or set(case) != {"id", "expected_id", "query"}:
            raise ValueError("every case needs id, expected_id and query")
        case_id, expected_id, query = case["id"], case["expected_id"], case["query"]
        if not isinstance(case_id, str) or not case_id.strip() or case_id in case_ids:
            raise ValueError("case ID must be a unique non-empty string")
        case_ids.add(case_id)
        if expected_id is not None and (not isinstance(expected_id, str) or not expected_id.strip()):
            raise ValueError(f"{case_id}: expected_id must be a non-empty reference ID or null")
        if not isinstance(query, dict):
            raise ValueError(f"{case_id}: query must be an object")
        try:
            result = search.search({
                **query,
                "precursor_tolerance_ppm": mass_tolerance_ppm,
                "fragment_tolerance_da": fragment_tolerance_da,
                "limit": limit,
            })
        except ValueError as error:
            raise ValueError(f"{case_id}: {error}") from error
        matches = result["matches"]
        rank = next((rank for rank, row in enumerate(matches, 1) if row["id"] == expected_id), None)
        outcomes.append({
            "id": case_id,
            "expected_id": expected_id,
            "rank": rank,
            "returned_candidates": len(matches),
            "top_candidate_id": matches[0]["id"] if matches else None,
            "top_candidate_matched_peaks": matches[0]["matched_peaks"] if matches else None,
        })

    labeled = [case for case in outcomes if case["expected_id"] is not None]
    outside = [case for case in outcomes if case["expected_id"] is None]
    return {
        "parameters": {
            "mass_tolerance_ppm": mass_tolerance_ppm,
            "fragment_tolerance_da": fragment_tolerance_da,
            "limit": limit,
        },
        "labeled_queries": len(labeled),
        "top_1_hits": sum(case["rank"] == 1 for case in labeled),
        "top_k_hits": sum(case["rank"] is not None for case in labeled),
        "mrr_at_k": (
            sum(1 / case["rank"] for case in labeled if case["rank"] is not None) / len(labeled)
            if labeled else None
        ),
        "queries_with_no_expected_reference": len(outside),
        "no_expected_reference_with_candidates": sum(case["returned_candidates"] > 0 for case in outside),
        "queries": outcomes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, help="JSON array of reference spectra")
    parser.add_argument("--cases", type=Path, help="JSON array of labeled query cases")
    parser.add_argument("--mass-tolerance-ppm", type=float, default=20)
    parser.add_argument("--fragment-tolerance-da", type=float, default=0.02)
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    if bool(args.library) != bool(args.cases):
        parser.error("--library and --cases must be supplied together")

    try:
        library = load_library(args.library or DATA / "reference_demo.json")
        cases = json.loads(args.cases.read_text(encoding="utf-8")) if args.cases else demo_cases()
        result = evaluate(
            ReferenceSearch(library), cases, args.mass_tolerance_ppm, args.fragment_tolerance_da, args.limit,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps({
        "dataset": "synthetic smoke checks" if args.cases is None else "user-supplied evaluation",
        **result,
    }, indent=2))


if __name__ == "__main__":
    main()
