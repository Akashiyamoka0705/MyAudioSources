import copy
import unittest

from scripts.watchdog_report import archive_digest, report_bytes


class WatchdogReportTests(unittest.TestCase):
    def fixture(self):
        return {"schemaVersion": 1, "auditId": "20261222T140000Z-0123456789ab",
                "revision": "a" * 40, "completeness": "partial",
                "findings": [{"component": "discovery_endpoint", "state": "failed",
                              "runIds": [123], "issueNumbers": [6]}]}

    def test_canonical_bytes_and_digest(self):
        report = self.fixture()
        reordered = dict(reversed(list(report.items())))
        self.assertEqual(report_bytes(report), report_bytes(reordered))
        self.assertEqual(archive_digest(report), archive_digest(reordered))
        reordered["completeness"] = "complete"
        self.assertNotEqual(archive_digest(report), archive_digest(reordered))

    def test_reject_arbitrary_payloads(self):
        for field, value in (("component", "https://example.invalid/private"),
                             ("state", "secret-token"), ("runIds", ["private-token"]),
                             ("issueNumbers", [True]), ("rawResponse", "secret")):
            with self.subTest(field=field):
                report = copy.deepcopy(self.fixture())
                report["findings"][0][field] = value
                with self.assertRaises(ValueError):
                    report_bytes(report)

    def test_reject_extra_top_level_fields(self):
        report = self.fixture()
        report["credentials"] = "synthetic-secret"
        with self.assertRaises(ValueError):
            report_bytes(report)
