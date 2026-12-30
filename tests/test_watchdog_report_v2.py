import unittest

from scripts.watchdog_report import report_bytes, COMPONENTS, REQUIRED_WORKFLOWS, STAGES


def detailed():
    return {"schemaVersion": 2, "auditId": "20261222T140000Z-0123456789ab",
            "revision": "a" * 40, "completeness": "complete",
            "findings": [{"component": c, "state": "passed", "runIds": [],
                          "issueNumbers": [], "reason": "none", "action": "none",
                          "jobIds": [], "attempt": None} for c in sorted(COMPONENTS)],
            "checkpoint": {"completedAt": "2026-12-22T14:00:00Z", "previousCompletedAt": None,
                           "openEscalations": [], "workflowLedger": [
                               {"workflow": w, "latestRunId": None, "latestRunAt": None,
                                "latestConclusion": "unknown", "newRuns": None,
                                "expected": None, "observed": None, "missed": None}
                               for w in sorted(REQUIRED_WORKFLOWS)],
                           "discoveryStages": [
                               {"stage": s, "state": "unverified", "attempted": None,
                                "passed": None, "failed": None, "runIds": [], "reason": "missing_telemetry"}
                               for s in STAGES]}}


class DetailedReportTests(unittest.TestCase):
    def test_detailed_checkpoint_is_canonical(self):
        record = detailed()
        self.assertEqual(report_bytes(record), report_bytes(dict(reversed(list(record.items())))))

    def test_complete_requires_full_ledger(self):
        record = detailed()
        record["checkpoint"]["workflowLedger"].pop()
        with self.assertRaises(ValueError):
            report_bytes(record)
        record["completeness"] = "partial"
        self.assertTrue(report_bytes(record))

    def test_reject_private_data_and_invalid_counts(self):
        record = detailed()
        record["checkpoint"]["workflowLedger"][0]["workflow"] = "https://example.invalid/token"
        with self.assertRaises(ValueError):
            report_bytes(record)
        record = detailed()
        record["checkpoint"]["discoveryStages"][0]["attempted"] = -1
        with self.assertRaises(ValueError):
            report_bytes(record)

    def test_reject_invalid_timestamp_and_impossible_missed_count(self):
        record = detailed()
        record["checkpoint"]["completedAt"] = "2026-02-31T14:00:00Z"
        with self.assertRaises(ValueError):
            report_bytes(record)
        record = detailed()
        row = record["checkpoint"]["workflowLedger"][0]
        row["expected"], row["missed"] = 2, 3
        with self.assertRaises(ValueError):
            report_bytes(record)


    def test_archive_readiness_flags_structural_only_complete(self):
        from scripts.watchdog_report import archive_readiness_reasons
        self.assertEqual(archive_readiness_reasons(detailed()), (
            "finding_success_unsubstantiated", "stage_evidence_review",
            "workflow_history_unknown"))

    def test_archive_readiness_preserves_partial_and_handoff(self):
        from scripts.watchdog_report import archive_readiness_reasons
        record = detailed()
        record["completeness"] = "partial"
        record["findings"][0]["state"] = "failed"
        reasons = archive_readiness_reasons(record)
        self.assertIn("partial_audit", reasons)
        self.assertIn("issue_handoff_missing", reasons)

    def test_archive_readiness_allows_documented_failure_for_review(self):
        from scripts.watchdog_report import archive_readiness_reasons
        record = detailed()
        for row in record["checkpoint"]["workflowLedger"]:
            row["newRuns"] = 0
        for stage in record["checkpoint"]["discoveryStages"]:
            stage.update(state="passed", attempted=1, passed=1, failed=0,
                         runIds=[123], reason="none")
        for item in record["findings"]:
            item["runIds"] = [123]
        record["findings"][0].update(state="failed", reason="internal_test",
                                     issueNumbers=[6], action="transferred")
        self.assertEqual(archive_readiness_reasons(record), ())
