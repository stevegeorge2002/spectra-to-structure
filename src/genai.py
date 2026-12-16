"""Build a provider-neutral prompt from observed spectrum and search evidence.

This module formats evidence for a user to review and optionally send to a
separately chosen language model. It does not call a model or identify a
structure.
"""

import json
import math
from pathlib import Path

try:
    from .reference_search import MAX_MZ, MAX_PEAKS, MAX_RESULTS
except ImportError:
    from reference_search import MAX_MZ, MAX_PEAKS, MAX_RESULTS


_PROMPT_TEMPLATE = (
    Path(__file__).resolve().parent / "prompts" / "rerank_candidates.md"
).read_text(encoding="utf-8")


def _number(value, label, maximum):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 < value <= maximum:
        raise ValueError(f"{label} must be a finite number greater than 0 and at most {maximum:g}")
    return float(value)


def _quoted_cell(value):
    return json.dumps(value, ensure_ascii=False).replace("|", r"\|")


def build_rerank_prompt(query, candidates):
    """Render a deterministic evidence prompt for retrieved candidates only."""
    if not isinstance(query, dict):
        raise ValueError("query must be an object")
    precursor_mz = _number(query.get("precursor_mz"), "precursor_mz", MAX_MZ)
    peaks = query.get("peaks")
    if not isinstance(peaks, list) or not 1 <= len(peaks) <= MAX_PEAKS:
        raise ValueError(f"query peaks must contain 1 to {MAX_PEAKS} peaks")

    normalized_peaks = []
    for index, peak in enumerate(peaks, start=1):
        if not isinstance(peak, (list, tuple)) or len(peak) != 2:
            raise ValueError(f"query peak {index} must be [m/z, intensity]")
        mz = _number(peak[0], f"query peak {index} m/z", MAX_MZ)
        intensity = _number(peak[1], f"query peak {index} intensity", 1e15)
        normalized_peaks.append((mz, intensity))
    base_peak = max(intensity for _, intensity in normalized_peaks)
    ordered_peaks = sorted(normalized_peaks, key=lambda peak: -peak[1])

    if not isinstance(candidates, list) or not 1 <= len(candidates) <= MAX_RESULTS:
        raise ValueError(f"candidates must contain 1 to {MAX_RESULTS} retrieved entries")
    candidate_rows = []
    identities = set()
    for index, candidate in enumerate(candidates, start=1):
        if not isinstance(candidate, dict):
            raise ValueError(f"candidate {index} must be an object")
        identity = candidate.get("id")
        smiles = candidate.get("smiles")
        if not isinstance(identity, str) or not identity.strip():
            raise ValueError(f"candidate {index} id must be a non-empty string")
        if identity in identities:
            raise ValueError(f"candidate id {identity!r} is duplicated")
        identities.add(identity)
        if not isinstance(smiles, str) or not smiles.strip():
            raise ValueError(f"candidate {index} SMILES must be a non-empty string")
        mass_error = candidate.get("mass_error_ppm")
        if type(mass_error) not in (int, float) or not math.isfinite(mass_error):
            raise ValueError(f"candidate {index} mass_error_ppm must be finite")
        score = candidate.get("score")
        if type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 1:
            raise ValueError(f"candidate {index} score must be between 0 and 1")
        matched_peaks = candidate.get("matched_peaks")
        if type(matched_peaks) is not int or matched_peaks < 0:
            raise ValueError(f"candidate {index} matched_peaks must be a non-negative integer")
        candidate_rows.append(
            f"| {_quoted_cell(identity)} | {_quoted_cell(smiles)} | "
            f"{mass_error:.2f} | {score:.4f} | {matched_peaks} |"
        )

    peak_rows = [
        f"- {mz:.6f}, {intensity / base_peak * 100:.2f}%"
        for mz, intensity in ordered_peaks
    ]
    loss_rows = [
        f"- {mz:.6f}, {intensity / base_peak * 100:.2f}%, "
        f"{precursor_mz - mz:.6f} Da"
        for mz, intensity in ordered_peaks
        if mz < precursor_mz
    ]
    if not loss_rows:
        loss_rows = ["No positive neutral losses: no observed fragment m/z is below the precursor."]

    replacements = {
        "{{precursor_mz}}": f"{precursor_mz:.6f}",
        "{{peak_count}}": str(len(normalized_peaks)),
        "{{peak_table}}": "\n".join(peak_rows),
        "{{loss_table}}": "\n".join(loss_rows),
        "{{candidate_table}}": "\n".join(candidate_rows),
    }
    prompt = _PROMPT_TEMPLATE
    for placeholder, value in replacements.items():
        prompt = prompt.replace(placeholder, value)
    return prompt
