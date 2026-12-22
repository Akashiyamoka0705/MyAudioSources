import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from scripts.watchdog_archive_active import process, verified_open_issues
from scripts.watchdog_report import report_bytes
from test_watchdog_archive import fixture


class ActiveArchiveTests(unittest.TestCase):
    def test_issue_handoff_requires_explicit_marker(self):
        report = fixture()
        lookup = Mock(return_value={"number": 6, "state": "open", "body": "Unrelated"})
        self.assertEqual(verified_open_issues(report, lookup), set())
        lookup.return_value["body"] = f"Watchdog audit: {report['auditId']}"
        self.assertEqual(verified_open_issues(report, lookup), {6})
        lookup.return_value["state"] = "closed"
        self.assertEqual(verified_open_issues(report, lookup), set())

    def test_archive_failure_keeps_active_and_no_receipt(self):
        report = fixture()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            active = root / "active"
            active.mkdir()
            path = active / f"{report['auditId']}.json"
            path.write_bytes(report_bytes(report))
            store = Mock()
            store.archive.side_effect = RuntimeError("secret")
            self.assertEqual(process(root, store, Mock(return_value={})), 1)
            self.assertTrue(path.exists())
            self.assertFalse((root / "archive-index" / path.name).exists())

    def test_success_persists_receipt_and_keeps_active(self):
        report = fixture()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            active = root / "active"
            active.mkdir()
            path = active / f"{report['auditId']}.json"
            path.write_bytes(report_bytes(report))
            store = Mock()
            store.archive.return_value = {"auditId": report["auditId"], "verified": True}
            self.assertEqual(process(root, store, Mock(return_value={})), 0)
            self.assertTrue(path.exists())
            self.assertTrue((root / "archive-index" / path.name).exists())
            self.assertEqual(process(root, store, Mock(return_value={})), 0)
            self.assertEqual(store.archive.call_count, 1)
