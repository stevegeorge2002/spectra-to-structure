"""Convert small-molecule MSP references to the app's JSON library format.

Each record needs Name, SMILES, PrecursorMZ, and Num Peaks. Put one
m/z and intensity pair per line after Num Peaks. An optional trailing peak
annotation begins with a double quote or #. Full lines beginning with # or //
are skipped. Other MSP variants may require normalization before import.
"""

import argparse
import json
import math
import re
import sys
from pathlib import Path

MAX_RECORDS = 2_000
MAX_PEAKS = 250
MAX_MZ = 100_000
MAX_INTENSITY = 1e15
REQUIRED_FIELDS = {"name": "Name", "smiles": "SMILES", "precursormz": "PrecursorMZ"}
PEAK = re.compile(r'^\s*(\S+)\s+(\S+?)(?:\s+(?:"|#).*)?\s*$')


def number(raw_value, label, line_number, maximum, allow_zero=False):
    try:
        value = float(raw_value)
    except ValueError:
        raise ValueError(f"Line {line_number}: {label} must be numeric.") from None
    if not math.isfinite(value) or not 0 <= value <= maximum or (not allow_zero and value == 0):
        interval = "[0" if allow_zero else "(0"
        raise ValueError(f"Line {line_number}: {label} must be in {interval}, {maximum:g}].")
    return value


def parse_msp(lines):
    references = []
    fields = {}
    peaks = None
    expected_peaks = None
    first_line = None
    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line or line.startswith(("#", "//")):
            continue
        if first_line is None:
            first_line = line_number

        if peaks is None:
            key, separator, value = line.partition(":")
            if not separator:
                raise ValueError(f"Line {line_number}: expected a field or too many peak rows.")
            field = re.sub(r"[\s_\-/]", "", key.lower())
            if field in REQUIRED_FIELDS:
                if field in fields or not value.strip():
                    raise ValueError(f"Line {line_number}: {REQUIRED_FIELDS[field]} is empty or duplicated.")
                limit = {"name": 200, "smiles": 2_000}.get(field)
                if limit is not None and len(value.strip()) > limit:
                    raise ValueError(f"Line {line_number}: {REQUIRED_FIELDS[field]} exceeds {limit} characters.")
                fields[field] = (value.strip(), line_number)
            elif field == "numpeaks":
                missing = (label for key, label in REQUIRED_FIELDS.items() if key not in fields)
                required = ", ".join(missing)
                if required:
                    raise ValueError(f"Line {line_number}: record is missing {required}.")
                count = value.strip()
                if not count.isascii() or not count.isdecimal() or len(count) > len(str(MAX_PEAKS)):
                    raise ValueError(f"Line {line_number}: Num Peaks must be an integer from 1 to {MAX_PEAKS}.")
                expected_peaks = int(count)
                if not 1 <= expected_peaks <= MAX_PEAKS:
                    raise ValueError(f"Line {line_number}: Num Peaks must be an integer from 1 to {MAX_PEAKS}.")
                if len(references) >= MAX_RECORDS:
                    raise ValueError(f"Line {line_number}: library exceeds {MAX_RECORDS:,} records.")
                peaks = []
            continue

        match = PEAK.fullmatch(line)
        if not match:
            raise ValueError(f"Line {line_number}: expected one m/z and intensity pair.")
        peaks.append([
            number(match[1], "peak m/z", line_number, MAX_MZ),
            number(match[2], "peak intensity", line_number, MAX_INTENSITY, allow_zero=True),
        ])
        if len(peaks) == expected_peaks:
            positive_peaks = [peak for peak in peaks if peak[1] > 0]
            if not positive_peaks:
                raise ValueError(f"Line {first_line}: record must have a positive-intensity peak.")
            precursor, precursor_line = fields["precursormz"]
            references.append({
                "id": f"msp-{len(references) + 1}",
                "name": fields["name"][0],
                "smiles": fields["smiles"][0],
                "precursor_mz": number(precursor, "precursor m/z", precursor_line, MAX_MZ),
                "peaks": positive_peaks,
            })
            first_line = expected_peaks = peaks = None
            fields = {}

    if peaks is not None:
        raise ValueError(f"Line {first_line}: expected {expected_peaks} peak rows, found {len(peaks)}.")
    if first_line is not None:
        raise ValueError(f"Line {first_line}: record is missing Num Peaks.")
    if not references:
        raise ValueError("The MSP file contains no records.")
    return references


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="MSP library with explicit SMILES and precursor masses")
    parser.add_argument("output", nargs="?", type=Path, help="new JSON file (default is standard output)")
    args = parser.parse_args()
    try:
        with args.input.open(encoding="utf-8-sig") as stream:
            library = parse_msp(stream)
        if args.output is None:
            json.dump(library, sys.stdout, indent=2, allow_nan=False)
            sys.stdout.write("\n")
        else:
            with args.output.open("x", encoding="utf-8") as stream:
                json.dump(library, stream, indent=2, allow_nan=False)
                stream.write("\n")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
