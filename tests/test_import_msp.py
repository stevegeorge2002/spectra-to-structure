import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from src.import_msp import parse_msp

RECORD = """Name: Example spectrum
SMILES: CCO
PrecursorMZ: 47.0491
Num Peaks: 2
31.018 100
29.039 10
"""


class ImportMspTests(unittest.TestCase):
    def test_imports_multiple_records_comments_and_field_variants(self):
        second_record = RECORD.replace("PrecursorMZ", "PRECURSOR_M/Z")
        second_record = second_record.replace("Num Peaks", "num-peaks")
        second_record = second_record.replace("100", '100 "fragment"')
        second_record = second_record.replace("10\n", "0 # excluded peak\n")
        rows = parse_msp((RECORD + "\n// next record\n" + second_record).splitlines())
        self.assertEqual(
            rows[0],
            {
                "id": "msp-1",
                "name": "Example spectrum",
                "smiles": "CCO",
                "precursor_mz": 47.0491,
                "peaks": [[31.018, 100.0], [29.039, 10.0]],
            },
        )
        self.assertEqual(rows[1]["id"], "msp-2")
        self.assertEqual(rows[1]["peaks"], [[31.018, 100.0]])

    def test_rejects_missing_metadata_malformed_counts_and_numeric_values(self):
        for contents, error in (
            (RECORD.replace("SMILES: CCO\n", ""), "missing SMILES"),
            (RECORD.replace("PrecursorMZ: 47.0491\n", ""), "missing PrecursorMZ"),
            (RECORD.replace("Num Peaks: 2", "Num Peaks: 251"), "integer from 1 to 250"),
            (RECORD.replace("Num Peaks: 2", "Num Peaks: 3"), "expected 3 peak rows, found 2"),
            (RECORD.replace("29.039 10", "29.039 nan"), "peak intensity"),
            (RECORD.replace("29.039 10", "-29.039 10"), "peak m/z"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                parse_msp(contents.splitlines())

    def test_cli_writes_new_json_without_overwriting_an_existing_file(self):
        script = Path(__file__).resolve().parents[1] / "src" / "import_msp.py"
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "library.msp"
            target = Path(directory) / "library.json"
            source.write_text(RECORD, encoding="utf-8-sig")
            args = [sys.executable, str(script), str(source), str(target)]
            first = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            original = target.read_text(encoding="utf-8")
            self.assertEqual(json.loads(original)[0]["name"], "Example spectrum")
            second = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(second.returncode, 2)
            self.assertEqual(target.read_text(encoding="utf-8"), original)
