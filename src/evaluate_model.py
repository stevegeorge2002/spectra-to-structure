"""Compare optional model reranking with the deterministic search baseline."""

import argparse
import json
from pathlib import Path

if __package__:
    from .evaluate_reference_demo import evaluate
    from .genai import build_rerank_prompt
    from .model_provider import ModelProvider, ModelProviderError
    from .reference_search import ReferenceSearch, load_library
else:
    from evaluate_reference_demo import evaluate
    from genai import build_rerank_prompt
    from model_provider import ModelProvider, ModelProviderError
    from reference_search import ReferenceSearch, load_library


def _metrics(ranks):
    labeled = [rank for expected_id, rank in ranks if expected_id is not None]
    return {
        "labeled_queries": len(labeled),
        "top_1_hits": sum(rank == 1 for rank in labeled),
        "top_k_hits": sum(rank is not None for rank in labeled),
        "mrr_at_k": (
            sum(1 / rank for rank in labeled if rank is not None) / len(labeled)
            if labeled else None
        ),
    }


def evaluate_model(search, cases, provider, mass_tolerance_ppm, fragment_tolerance_da, limit):
    """Compare model ranks to the same fixed search candidates and baseline ranks."""
    baseline = evaluate(
        search, cases, mass_tolerance_ppm, fragment_tolerance_da, limit,
    )
    model_ranks = []
    outcomes = []
    for case, baseline_case in zip(cases, baseline["queries"]):
        result = search.search({
            **case["query"],
            "precursor_tolerance_ppm": mass_tolerance_ppm,
            "fragment_tolerance_da": fragment_tolerance_da,
            "limit": limit,
        })
        candidates = result["matches"]
        ranking = []
        if candidates:
            prompt = build_rerank_prompt(case["query"], candidates)
            ranking = provider.rerank(prompt, [item["id"] for item in candidates])
        expected_id = case["expected_id"]
        rank = next(
            (position for position, item in enumerate(ranking, start=1)
             if item["id"] == expected_id),
            None,
        )
        model_ranks.append((expected_id, rank))
        outcomes.append({
            "id": case["id"],
            "expected_id": expected_id,
            "baseline_rank": baseline_case["rank"],
            "model_rank": rank,
            "candidate_count": len(candidates),
        })
    return {
        "parameters": baseline["parameters"],
        "model_name": provider.status()["model"],
        "baseline": _metrics(
            [(case["expected_id"], outcome["rank"])
             for case, outcome in zip(cases, baseline["queries"])]
        ),
        "model": _metrics(model_ranks),
        "queries": outcomes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True, help="reference library JSON")
    parser.add_argument("--cases", type=Path, required=True, help="labeled query cases JSON")
    parser.add_argument("--mass-tolerance-ppm", type=float, default=20)
    parser.add_argument("--fragment-tolerance-da", type=float, default=0.02)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument(
        "--confirm-external-processing",
        action="store_true",
        help="confirm sending every query spectrum and retrieved candidates to the configured endpoint",
    )
    args = parser.parse_args()
    if not args.confirm_external_processing:
        parser.error(
            "model evaluation sends spectra and candidates to the configured endpoint; "
            "rerun with --confirm-external-processing only if authorized"
        )

    try:
        provider = ModelProvider()
        if not provider.enabled:
            parser.error("configure SPECTRA_LLM_BASE_URL, SPECTRA_LLM_MODEL and SPECTRA_LLM_API_KEY first")
        library = load_library(args.library)
        cases = json.loads(args.cases.read_text(encoding="utf-8"))
        result = evaluate_model(
            ReferenceSearch(library),
            cases,
            provider,
            args.mass_tolerance_ppm,
            args.fragment_tolerance_da,
            args.limit,
        )
    except ModelProviderError as error:
        parser.error(str(error))
    except (OSError, ValueError, TypeError, OverflowError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
