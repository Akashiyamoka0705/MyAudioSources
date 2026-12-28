import unittest
from datetime import date
from scripts.independent_qualification import evaluate, GATES, qualification_for_candidate

REV = "a" * 40
TODAY = date(2026, 12, 28)


def evidence():
    return {"adapterRevision": REV, "gates": {
        name: {"status": "reviewed_pass", "references": ["https://example.org/docs"],
               "reviewedOn": "2026-12-28"} for name in GATES}}


class QualificationTests(unittest.TestCase):
    def test_complete_only_ready_for_review(self):
        self.assertEqual(evaluate(evidence(), REV, TODAY)["state"], "ready_for_manual_review")

    def test_each_missing_gate_blocks(self):
        for name in GATES:
            with self.subTest(gate=name):
                record = evidence()
                del record["gates"][name]
                self.assertEqual(evaluate(record, REV, TODAY)["state"], "blocked")

    def test_unknown_rights_blocks(self):
        record = evidence()
        record["gates"]["recording_rights"]["status"] = "unknown"
        self.assertEqual(evaluate(record, REV, TODAY)["state"], "blocked")

    def test_stale_and_future_dates_block(self):
        for value in ("2026-11-01", "2026-12-29"):
            record = evidence()
            record["gates"]["media"]["reviewedOn"] = value
            self.assertEqual(evaluate(record, REV, TODAY)["state"], "blocked")

    def test_revision_mismatch_blocks(self):
        self.assertEqual(evaluate(evidence(), "b" * 40, TODAY)["state"], "blocked")

    def test_unsafe_reference_blocks(self):
        for value in ("http://example.org", "https://user:pass@example.org",
                      "https://example.org/?token=secret", "https://example.org/#secret"):
            record = evidence()
            record["gates"]["official_api"]["references"] = [value]
            self.assertEqual(evaluate(record, REV, TODAY)["state"], "blocked")

    def test_malformed_record_blocks(self):
        self.assertEqual(evaluate(None, REV, TODAY)["state"], "blocked")


    def test_missing_candidate_evidence_blocks(self):
        self.assertEqual(qualification_for_candidate("a/b", {}, REV, TODAY)["state"], "blocked")

    def test_wrong_candidate_identity_blocks(self):
        record = evidence()
        record["fullName"] = "other/source"
        self.assertEqual(qualification_for_candidate("a/b", {"a/b": record}, REV, TODAY)["state"], "blocked")

    def test_matching_review_record_only_ready_for_manual_review(self):
        record = evidence()
        record["fullName"] = "a/b"
        self.assertEqual(qualification_for_candidate("a/b", {"a/b": record}, REV, TODAY)["state"], "ready_for_manual_review")
