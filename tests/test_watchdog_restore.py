import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from types import SimpleNamespace

from scripts.watchdog_archive import ArchiveError, WatchdogArchiveStore
from scripts.watchdog_restore import restore, retire
from scripts.watchdog_report import report_bytes
from test_watchdog_archive import fixture


def receipt_for(report):
    data = report_bytes(report)
    return {"auditId": report["auditId"], "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data), "verified": True, "revision": report["revision"],
            "issueNumbers": sorted({n for i in report["findings"] for n in i["issueNumbers"]})}


class RestoreTests(unittest.TestCase):
    def test_retrieve_uses_receipt_and_validates_content(self):
        report = fixture()
        data = report_bytes(report)
        receipt = receipt_for(report)
        store = WatchdogArchiveStore(client=Mock(), environ={})
        store._folder = Mock(return_value="folder")
        meta = store._metadata("folder", report["auditId"], data)
        store._matching = Mock(return_value=[{**meta, "id": "file", "trashed": False,
                                               "size": str(len(data))}])
        store._request = Mock(return_value=SimpleNamespace(content=data))
        self.assertEqual(store.retrieve(receipt), data)
        store._folder.assert_called_once_with(create=False)
        self.assertEqual(store._request.call_args.args[0], "GET")
        store._request.return_value.content = b"x" * len(data)
        with self.assertRaises(ArchiveError):
            store.retrieve(receipt)

    def test_restore_rejects_invalid_id(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                restore(Path(temp), Mock(), "../anything")

    def test_retirement_requires_receipt_and_fresh_match(self):
        report = fixture()
        data = report_bytes(report)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "active").mkdir()
            (root / "archive-index").mkdir()
            path = root / "active" / f"{report['auditId']}.json"
            path.write_bytes(data)
            store = Mock()
            self.assertEqual(retire(root, store), 0)
            self.assertTrue(path.exists())
            store.retrieve.assert_not_called()
            (root / "archive-index" / path.name).write_text(json.dumps(receipt_for(report)))
            store.retrieve.return_value = b"wrong"
            self.assertEqual(retire(root, store), 1)
            self.assertTrue(path.exists())
            store.retrieve.return_value = data
            self.assertEqual(retire(root, store), 0)
            self.assertFalse(path.exists())
            self.assertTrue((root / "archive-index" / path.name).exists())

    def test_partial_report_never_retired_even_with_receipt(self):
        report = fixture()
        report["completeness"] = "partial"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "active").mkdir()
            (root / "archive-index").mkdir()
            path = root / "active" / f"{report['auditId']}.json"
            path.write_bytes(report_bytes(report))
            (root / "archive-index" / path.name).write_text(json.dumps(receipt_for(report)))
            store = Mock()
            self.assertEqual(retire(root, store), 1)
            self.assertTrue(path.exists())
            store.retrieve.assert_not_called()
