import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from addon_server.audius_catalog import AudiusCatalog, CatalogError, checksum, snapshot_bytes, parse_snapshot, now_text


def record(**changes):
    row = dict(source_id="audius", native_id="example123", title="Test Song", artist="Example Artist",
               state="server_qualified", updated_at=now_text(), server_verified_at=now_text(),
               permitted_access=True, identity="metadata_matched", integrity="verified_flac",
               codec="flac", sample_rate=44100, bit_depth=16, channels=2, range_support="range_supported")
    return row | changes


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.db = AudiusCatalog(self.root)
        self.addCleanup(self.db.close)

    def test_search_and_reopen(self):
        self.db.upsert(record())
        self.assertEqual(len(self.db.search("artist SONG")), 1)
        self.assertEqual(self.db.search("other"), [])
        with AudiusCatalog(self.root) as other:
            self.assertEqual(other.count(), 1)

    def test_quarantine_and_stale(self):
        self.db.upsert(record(state="quarantined"))
        old = (datetime.now(timezone.utc)-timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.db.upsert(record(native_id="older", updated_at=old, server_verified_at=old))
        self.assertEqual(self.db.search("song"), [])

    def test_rejects_invalid_evidence(self):
        for changes in ({"stream_url":"https://example.org"}, {"source_id":[]}, {"state":"playback_confirmed"},
                        {"title":"https://example.org"}, {"permitted_access":False}, {"bit_depth":None},
                        {"native_id":"../../etc"}, {"identity":"isrc_exact"}, {"codec":"mp3"}):
            with self.subTest(changes=changes), self.assertRaises(CatalogError):
                self.db.upsert(record(**changes))

    def test_confirmed_playback(self):
        self.db.upsert(record(state="playback_confirmed", last_playback_at=now_text(), playback_success_count=1))
        self.assertEqual(self.db.search("test")[0]["state"], "playback_confirmed")
        with self.assertRaises(CatalogError):
            self.db.upsert(record())

    def test_restore_and_rollback(self):
        v1 = snapshot_bytes([], 1)
        v2 = snapshot_bytes([record()], 2)
        self.db.restore(v1, checksum(v1))
        self.db.restore(v2, checksum(v2))
        self.assertEqual(self.db.count(), 1)
        for data, sha in [(v1, checksum(v1)), (v2, "0"*64), (b"{}", checksum(b"{}"))]:
            with self.assertRaises(CatalogError):
                self.db.restore(data, sha)
            self.assertEqual(self.db.count(), 1)

    def test_unpublished_rows_protected(self):
        self.db.upsert(record())
        data = snapshot_bytes([], 1)
        with self.assertRaises(CatalogError):
            self.db.restore(data, checksum(data))
        self.assertEqual(self.db.count(), 1)

    def test_snapshot_strict_and_canonical(self):
        data = snapshot_bytes([record()], 1)
        self.assertEqual(parse_snapshot(data)["revision"], 1)
        with self.assertRaises(CatalogError):
            parse_snapshot(data + b" ")
        with self.assertRaises(CatalogError):
            snapshot_bytes([record(), record()], 1)
        value = json.loads(data)
        value["schema_version"] = 2
        with self.assertRaises(CatalogError):
            parse_snapshot(json.dumps(value).encode())
