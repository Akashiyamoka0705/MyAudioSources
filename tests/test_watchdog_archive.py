import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from scripts.watchdog_archive import ArchiveError, WatchdogArchiveStore, archive_eligible
from scripts.watchdog_report import report_bytes, archive_digest


def fixture():
    return {"schemaVersion": 1, "auditId": "20261222T140000Z-0123456789ab",
            "revision": "a" * 40, "completeness": "complete",
            "findings": [{"component": "discovery_endpoint", "state": "failed",
                          "runIds": [123], "issueNumbers": [6]}]}


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.report = fixture()
        self.data = report_bytes(self.report)
        self.store = WatchdogArchiveStore(client=Mock(), environ={})
        self.store._folder = Mock(return_value="folder")
        sha = archive_digest(self.report)
        self.item = {"id": "archive", "name": f"{self.report['auditId']}-{sha}.json",
                     "mimeType": "application/json", "parents": ["folder"], "trashed": False,
                     "size": str(len(self.data)), "appProperties": {
                         "watchdogArchive": "MyAudioSources", "auditId": self.report["auditId"],
                         "sha256": sha}}
        self.store._matching = Mock(return_value=[self.item])
        self.store._request = Mock(return_value=SimpleNamespace(content=self.data))

    def test_partial_or_untracked_audit_never_uploads(self):
        self.report["completeness"] = "partial"
        self.assertFalse(archive_eligible(self.report))
        with self.assertRaises(ArchiveError):
            self.store.archive(self.report, verified_open_issues=[6])
        self.report["completeness"] = "complete"
        with self.assertRaises(ArchiveError):
            self.store.archive(self.report)
        self.store._request.assert_not_called()

    def test_idempotent_verified_readback(self):
        result = self.store.archive(self.report, verified_open_issues=[6])
        self.assertEqual(result, {"auditId": self.report["auditId"],
                                 "sha256": archive_digest(self.report),
                                 "bytes": len(self.data), "verified": True})
        self.assertEqual(self.store._request.call_args.args[0], "GET")

    def test_upload_then_verify(self):
        self.store._matching = Mock(side_effect=[[], [self.item]])
        self.store.archive(self.report, verified_open_issues=[6])
        self.assertEqual([c.args[0] for c in self.store._request.call_args_list], ["POST", "GET"])

    def test_mismatch_fails_without_delete_or_overwrite(self):
        self.store._request.return_value.content = b"wrong"
        with self.assertRaises(ArchiveError):
            self.store.archive(self.report, verified_open_issues=[6])
        self.assertEqual([c.args[0] for c in self.store._request.call_args_list], ["GET"])

    def test_existing_audit_with_different_digest_fails_closed(self):
        self.item["name"] = "different.json"
        with self.assertRaises(ArchiveError):
            self.store.archive(self.report, verified_open_issues=[6])
        self.store._request.assert_not_called()

    def test_duplicate_archive_is_not_overwritten(self):
        self.store._matching.return_value = [self.item, self.item]
        with self.assertRaises(ArchiveError):
            self.store.archive(self.report, verified_open_issues=[6])
        self.store._request.assert_not_called()

    def test_verified_root_rejects_unmanaged_folder(self):
        store = WatchdogArchiveStore(client=Mock(), environ={
            "GOOGLE_DRIVE_CLIENT_ID": "synthetic", "GOOGLE_DRIVE_CLIENT_SECRET": "synthetic",
            "GOOGLE_DRIVE_REFRESH_TOKEN": "synthetic", "GOOGLE_DRIVE_FOLDER_ID": "root"})
        store._request = Mock(return_value=SimpleNamespace(json=lambda: {
            "id": "root", "name": "MyAudioSources",
            "mimeType": "application/vnd.google-apps.folder", "trashed": False,
            "appProperties": {}}))
        with self.assertRaises(ArchiveError):
            store._folder()
        self.assertEqual(store._request.call_count, 1)
