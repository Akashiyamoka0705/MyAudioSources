import hashlib
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from scripts.watchdog_archive import ArchiveError, WatchdogArchiveStore
from scripts.watchdog_drive_probe import PROBE_BYTES, PROBE_ID, run_probe


class DriveProbeTests(unittest.TestCase):
    def test_two_independent_clients(self):
        writer, reader = Mock(), Mock()
        expected = {"auditId": PROBE_ID, "sha256": hashlib.sha256(PROBE_BYTES).hexdigest(),
                    "bytes": len(PROBE_BYTES), "verified": True}
        writer._archive_payload.return_value = expected
        reader._verify_payload.return_value = expected
        self.assertEqual(run_probe(writer, reader), expected)
        writer._archive_payload.assert_called_once_with(PROBE_ID, PROBE_BYTES)
        reader._verify_payload.assert_called_once_with(PROBE_ID, PROBE_BYTES)

    def test_readback_missing_or_wrong_fails(self):
        writer, reader = Mock(), Mock()
        writer._archive_payload.return_value = {
            "auditId": PROBE_ID, "sha256": hashlib.sha256(PROBE_BYTES).hexdigest(),
            "bytes": len(PROBE_BYTES), "verified": True}
        reader._verify_payload.return_value = {"verified": False}
        with self.assertRaises(RuntimeError):
            run_probe(writer, reader)

    def test_retrieval_does_not_upload_missing_file(self):
        store = WatchdogArchiveStore(client=Mock(), environ={})
        store._folder = Mock(return_value="folder")
        store._matching = Mock(return_value=[])
        store._request = Mock()
        with self.assertRaises(ArchiveError):
            store._verify_payload(PROBE_ID, PROBE_BYTES)
        store._folder.assert_called_once_with(create=False)
        store._request.assert_not_called()

    def test_existing_payload_retrieved_without_upload(self):
        store = WatchdogArchiveStore(client=Mock(), environ={})
        store._folder = Mock(return_value="folder")
        meta = store._metadata("folder", PROBE_ID, PROBE_BYTES)
        store._matching = Mock(return_value=[{**meta, "id": "file",
            "trashed": False, "size": str(len(PROBE_BYTES))}])
        store._request = Mock(return_value=SimpleNamespace(content=PROBE_BYTES))
        self.assertTrue(store._verify_payload(PROBE_ID, PROBE_BYTES)["verified"])
        self.assertEqual(store._request.call_args.args[0], "GET")
