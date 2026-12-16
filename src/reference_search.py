"""Rank a reference library using precursor mass and fragment cosine similarity."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import json
import math
from pathlib import Path


MAX_PEAKS = 250
MAX_REFERENCES = 2_000
MAX_RESULTS = 25
MAX_MZ = 100_000.0


@dataclass(frozen=True)
class Reference:
    id: str
    name: str
    smiles: str
    precursor_mz: float
    peaks: tuple[tuple[float, float], ...]


def _number(value: object, label: str, maximum: float) -> float:
    if type(value) not in (int, float) or not 0 < value <= maximum:
        raise ValueError(f"{label} must be a number greater than 0 and at most {maximum:g}")
    return float(value)


def _text(value: object, label: str, max_length: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > max_length:
        raise ValueError(f"{label} must contain 1 to {max_length} characters")
    return value.strip()


def _spectrum(value: object, label: str) -> tuple[tuple[float, float], ...]:
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_PEAKS:
        raise ValueError(f"{label} must be a list of 1 to {MAX_PEAKS} peaks")
    peaks = []
    for index, peak in enumerate(value, start=1):
        if not isinstance(peak, list) or len(peak) != 2:
            raise ValueError(f"{label} peak {index} must be [m/z, intensity]")
        mz = _number(peak[0], f"{label} peak {index} m/z", MAX_MZ)
        intensity = _number(peak[1], f"{label} peak {index} intensity", 1e15)
        peaks.append((mz, intensity))

    # Scale before normalizing so valid very small intensities cannot underflow the norm.
    scale = max(intensity for _, intensity in peaks)
    scaled = [(mz, intensity / scale) for mz, intensity in sorted(peaks)]
    norm = math.hypot(*(intensity for _, intensity in scaled))
    return tuple((mz, intensity / norm) for mz, intensity in scaled)


def parse_library(value: object) -> list[Reference]:
    """Validate a decoded reference array and prepare its normalized spectra."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_REFERENCES:
        raise ValueError(f"reference library must contain 1 to {MAX_REFERENCES} entries")
    references = []
    ids = set()
    for index, row in enumerate(value, start=1):
        label = f"reference {index}"
        if not isinstance(row, dict):
            raise ValueError(f"{label} must be an object")
        identity = _text(row.get("id", f"reference-{index}"), f"{label} id", 120)
        if identity in ids:
            raise ValueError(f"{label} duplicates the id {identity!r}")
        ids.add(identity)
        references.append(
            Reference(
                id=identity,
                name=_text(row.get("name"), f"{label} name", 200),
                smiles=_text(row.get("smiles"), f"{label} SMILES", 2_000),
                precursor_mz=_number(row.get("precursor_mz"), f"{label} precursor_mz", MAX_MZ),
                peaks=_spectrum(row.get("peaks"), f"{label} peaks"),
            )
        )
    return references


def load_library(path: Path) -> list[Reference]:
    """Read a UTF-8 JSON reference array from disk."""
    with Path(path).open(encoding="utf-8-sig") as stream:
        return parse_library(json.load(stream))


def _similarity(query, reference, tolerance: float) -> tuple[float, int]:
    """Choose one-to-one matches greedily by cosine contribution."""
    reference_masses = [mz for mz, _ in reference]
    possible = []
    for query_index, (query_mz, query_intensity) in enumerate(query):
        start = bisect_left(reference_masses, query_mz - tolerance)
        stop = bisect_right(reference_masses, query_mz + tolerance)
        for reference_index in range(start, stop):
            reference_mz, reference_intensity = reference[reference_index]
            possible.append(
                (-query_intensity * reference_intensity, abs(query_mz - reference_mz),
                 query_index, reference_index)
            )

    used_query = set()
    used_reference = set()
    contributions = []
    for negative_product, _, query_index, reference_index in sorted(possible):
        if query_index in used_query or reference_index in used_reference:
            continue
        used_query.add(query_index)
        used_reference.add(reference_index)
        contributions.append(-negative_product)
    return min(math.fsum(contributions), 1.0), len(contributions)


class ReferenceSearch:
    """Index a validated library for precursor filtering and spectrum ranking."""

    def __init__(self, references: list[Reference]):
        self._references = sorted(references, key=lambda reference: reference.precursor_mz)
        self._masses = [reference.precursor_mz for reference in self._references]

    def search(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise ValueError("query must be an object")
        precursor_mz = _number(payload.get("precursor_mz"), "precursor_mz", MAX_MZ)
        precursor_tolerance = _number(payload.get("precursor_tolerance_ppm", 20),
                                      "precursor_tolerance_ppm", 1_000)
        fragment_tolerance = _number(payload.get("fragment_tolerance_da", 0.02),
                                     "fragment_tolerance_da", 0.5)
        query = _spectrum(payload.get("peaks"), "query peaks")
        limit = payload.get("limit", 10)
        if type(limit) is not int or not 1 <= limit <= MAX_RESULTS:
            raise ValueError(f"limit must be an integer from 1 to {MAX_RESULTS}")

        window = precursor_mz * precursor_tolerance / 1e6
        start = bisect_left(self._masses, precursor_mz - window)
        stop = bisect_right(self._masses, precursor_mz + window)
        matches = []
        for reference in self._references[start:stop]:
            score, matched_peaks = _similarity(query, reference.peaks, fragment_tolerance)
            matches.append({
                "id": reference.id,
                "name": reference.name,
                "smiles": reference.smiles,
                "precursor_mz": reference.precursor_mz,
                "mass_error_ppm": (reference.precursor_mz - precursor_mz) / precursor_mz * 1e6,
                "score": score,
                "matched_peaks": matched_peaks,
            })
        matches.sort(key=lambda hit: (-hit["score"], abs(hit["mass_error_ppm"]), hit["id"]))
        return {"candidate_count": len(matches), "matches": matches[:limit]}
