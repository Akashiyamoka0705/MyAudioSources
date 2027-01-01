"""Synthetic snapshot contract, no route, Drive client or real credentials."""
import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from addon_server.audius_catalog import MAX_SNAPSHOT_BYTES, canonical_json, snapshot_bytes
from addon_server.catalog_replica_read import CatalogReplicaReader

TOKEN = "fixture-catalog-" + "c" * 32
WINDOWS = "fixture-windows-" + "w" * 32
LINUX = "fixture-linux-" + "l" * 32
from scripts.catalog_replica_parity import check, fixture


class ReplicaReadTests(unittest.TestCase):
    def setUp(self):
        self.reader = CatalogReplicaReader(catalog_token=TOKEN, windows_token=WINDOWS, linux_token=LINUX)
        self.latest = Mock(return_value=fixture())

    def read(self, token=TOKEN):
        return self.reader.read("Bearer " + token, latest=self.latest)

    def test_valid_response_matches_dev15_transport_contract(self):
        data, receipt = fixture()
        # Pinned schema-1 bytes verified by the original dev15 parity check.
        self.assertEqual(receipt["sha256"], "a806c1601675c8071ddafe24de3137855badb872b3114a31185bb2d79027b88e")
        status, headers, body = self.read()
        self.assertEqual(status, 200)
        self.assertEqual(body, data)
        self.assertEqual(headers, {"Content-Type": "application/json", "Content-Encoding": "identity",
                                   "Content-Length": str(len(data)), "X-Catalog-SHA256": receipt["sha256"],
                                   "Cache-Control": "no-store"})
        self.latest.assert_called_once_with()

    def test_disabled_and_cross_scope_rejected_before_store_access(self):
        for token in (WINDOWS, LINUX, "", "wrong", "x" * 32 + "\n"):
            self.assertEqual(self.read(token)[0], 401)
        self.assertEqual(self.reader.read(None, latest=self.latest)[0], 401)
        self.reader = CatalogReplicaReader(catalog_token=None, windows_token=WINDOWS, linux_token=LINUX)
        self.assertEqual(self.read()[0], 503)
        self.latest.assert_not_called()

    def test_config_rejects_shared_or_invalid_credentials(self):
        for token in (WINDOWS, LINUX):
            with self.assertRaisesRegex(ValueError, "^shared_replica_credential$"):
                CatalogReplicaReader(catalog_token=token, windows_token=WINDOWS, linux_token=LINUX)
        for token in ("", "short", "a"*513):
            with self.assertRaisesRegex(ValueError, "^invalid_replica_credential$"):
                CatalogReplicaReader(catalog_token=token, windows_token=WINDOWS, linux_token=LINUX)

    def test_missing_store_and_exception_do_not_disclose_details(self):
        self.latest.return_value = None
        self.assertEqual(self.read(), (503, {"Cache-Control": "no-store"}, b""))
        self.latest.side_effect = OSError("private Drive reference or secret")
        self.assertEqual(self.read(), (503, {"Cache-Control": "no-store"}, b""))

    def test_receipt_mismatch_and_recovered_previous(self):
        data, receipt = fixture()
        for field, value in (("revision", 1), ("revision", True), ("record_count", 4),
                             ("record_count", True), ("sha256", "0"*64), ("sha256", "bad"),
                             ("recovered_previous", True), ("recovered_previous", None)):
            with self.subTest(field=field, value=value):
                self.latest.return_value = (data, dict(receipt, **{field: value}))
                self.assertEqual(self.read()[0], 503)
        self.latest.return_value = (data, dict(receipt, drive_id="private"))
        self.assertEqual(self.read()[0], 503)

    def test_oversize_or_malformed_snapshot_rejected_even_with_matching_digest(self):
        data, receipt = fixture()
        for raw in (b"", b"x" * (MAX_SNAPSHOT_BYTES + 1), b"{", b" " + data,
                    b'{"schema_version":1,"schema_version":1}', b'{"schema_version":true}'):
            self.latest.return_value = (raw, dict(receipt, sha256=hashlib.sha256(raw).hexdigest()))
            self.assertEqual(self.read()[0], 503)

    def test_credential_like_and_url_fields_rejected(self):
        data, receipt = fixture()
        value = json.loads(data)
        for title in ("https://example.invalid/file", "Bearer secret", "access_token=x"):
            value["records"][0]["title"] = title
            raw = canonical_json(value)
            self.latest.return_value = (raw, dict(receipt, sha256=hashlib.sha256(raw).hexdigest()))
            self.assertEqual(self.read()[0], 503)

    def test_pinned_archive_digest_rejects_unknown_package(self):
        with TemporaryDirectory() as temp:
            archive = Path(temp) / "unknown.zip"
            archive.write_bytes(b"not the verified package")
            with self.assertRaisesRegex(ValueError, "^archive_digest_mismatch$"):
                check(archive)

    def test_read_only_no_revision_or_source_selection(self):
        # No callback parameters, no publish/initialize operation in contract.
        self.assertEqual(self.read()[0], 200)
        self.latest.assert_called_once_with()
        self.assertFalse(hasattr(self.reader, "publish"))
        self.assertFalse(hasattr(self.reader, "bootstrap"))
