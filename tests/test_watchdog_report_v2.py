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


class PartialCheckpointTests(unittest.TestCase):
    def evidence(self):
        return {"schemaVersion": 1, "kind": "rolling-window-evidence-not-full-audit",
                "windowStart": "2026-12-21T14:00:00Z", "windowEnd": "2026-12-22T14:00:00Z",
                "issueInventoryComplete": True, "openEscalations": [9, 5],
                "workflowLedger": [{"workflow": "ci.yml", "latestRunId": 123,
                                    "latestRunAt": "2026-12-22T13:00:00Z",
                                    "latestConclusion": "success", "newRuns": 10,
                                    "expected": 8, "observed": 7, "missed": 1,
                                    "private": "not-for-publication"}],
                "raw": "not-for-publication"}

    def build(self, evidence=None, audit_id="20261222T140000Z-0123456789ab"):
        from scripts.watchdog_report import partial_report_from_evidence
        return partial_report_from_evidence(self.evidence() if evidence is None else evidence,
                                            audit_id, "a" * 40)

    def test_only_partial_and_no_unproven_findings_or_counts(self):
        from scripts.watchdog_report import archive_readiness_reasons
        report = self.build()
        self.assertEqual(report["completeness"], "partial")
        self.assertIn("partial_audit", archive_readiness_reasons(report))
        self.assertEqual(report["checkpoint"]["openEscalations"], [5, 9])
        self.assertEqual(report["checkpoint"]["workflowLedger"][0]["latestRunId"], 123)
        self.assertTrue(all(report["checkpoint"]["workflowLedger"][0][key] is None
                            for key in ("newRuns", "expected", "observed", "missed")))
        self.assertTrue(all(f["state"] == "unverified" and not f["issueNumbers"]
                            for f in report["findings"]))
        self.assertNotIn(b"not-for-publication", report_bytes(report))

    def test_incomplete_issue_inventory_fails_closed(self):
        evidence = self.evidence()
        evidence["issueInventoryComplete"] = False
        with self.assertRaises(ValueError):
            self.build(evidence)

    def test_wrong_kind_and_snapshot_timestamp_rejected(self):
        evidence = self.evidence()
        evidence["kind"] = "complete"
        with self.assertRaises(ValueError):
            self.build(evidence)
        with self.assertRaises(ValueError):
            self.build(audit_id="20261222T150000Z-0123456789ab")

    def test_invalid_run_and_private_workflow_rejected(self):
        for key, value in (("latestRunId", True), ("workflow", "https://secret.invalid"),
                           ("latestRunAt", "2026-12-23T13:00:00Z")):
            with self.subTest(key=key):
                evidence = self.evidence()
                evidence["workflowLedger"][0][key] = value
                with self.assertRaises(ValueError):
                    self.build(evidence)

    def test_duplicate_issues_or_workflows_rejected(self):
        evidence = self.evidence()
        evidence["openEscalations"] = [5, 5]
        with self.assertRaises(ValueError):
            self.build(evidence)
        evidence = self.evidence()
        evidence["workflowLedger"] *= 2
        with self.assertRaises(ValueError):
            self.build(evidence)

    def test_cli_canonical_output_and_safe_error(self):
        import json
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evidence.json"
            args = [sys.executable, "-m", "scripts.watchdog_report", str(path),
                    "20261222T140000Z-0123456789ab", "a" * 40]
            path.write_text(json.dumps(self.evidence()), encoding="utf-8")
            result = subprocess.run(args, capture_output=True, check=True)
            self.assertEqual(result.stdout, report_bytes(self.build()))
            path.write_text("not-for-publication", encoding="utf-8")
            result = subprocess.run(args, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")
            self.assertNotIn(b"not-for-publication", result.stderr)
