import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from scripts import inspect_candidates as inspector
from scripts.independent_qualification import GATES

REV = "a" * 40


class InspectionCliTests(unittest.TestCase):
    def run_inspection(self, reviewed=True, truncated=False, file_error=False, malformed=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output, evidence = (root / name for name in ("input.json", "output.json", "review.json"))
            source.write_text(json.dumps({"candidates": [{"fullName": "a/b",
                "triageEligibility": "low_signal", "independentReview": "metadata_lead"}]}))
            evidence.write_text("{" if malformed else json.dumps({"a/b": {
                "fullName": "a/b", "adapterRevision": REV, "gates": {
                    gate: {"status": "reviewed_pass", "reviewedOn": date.today().isoformat(),
                           "references": ["https://example.org/docs"]} for gate in GATES}}}))
            argv = ["inspect_candidates.py"]
            if reviewed:
                argv += ["--reviewed-evidence", str(evidence), "--adapter-revision", REV]
            with patch.object(inspector, "INPUT_PATH", source), patch.object(inspector, "OUTPUT_PATH", output), patch("sys.argv", argv), patch.object(inspector, "request_json", return_value={"tree": [{"type": "blob", "path": "README.md"}], "truncated": truncated}), patch.object(inspector, "fetch_text_file", return_value="Public domain audio API", side_effect=OSError if file_error else None):
                if malformed:
                    with self.assertRaises(ValueError):
                        inspector.main()
                    self.assertFalse(output.exists())
                    return
                self.assertEqual(inspector.main(), 0)
                return json.loads(output.read_text())["inspections"][0]

    def test_default_blocked(self):
        self.assertEqual(self.run_inspection(reviewed=False)["qualificationState"], "blocked")

    def test_reviewed_only_ready(self):
        result = self.run_inspection()
        self.assertEqual(result["qualificationState"], "ready_for_manual_review")
        self.assertEqual(result["reviewState"], "not_approved")

    def test_partial_tree_blocks(self):
        self.assertEqual(self.run_inspection(truncated=True)["qualificationState"], "blocked")

    def test_file_failure_blocks(self):
        self.assertEqual(self.run_inspection(file_error=True)["qualificationState"], "blocked")

    def test_malformed_evidence_rejected(self):
        self.run_inspection(malformed=True)
