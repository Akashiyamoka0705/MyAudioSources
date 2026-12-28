import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from addon_server import han_quota as quota

BOOT_A = "11111111-1111-1111-1111-111111111111"
BOOT_B = "22222222-2222-2222-2222-222222222222"
NS = 1_000_000_000
REAL_CLOCK = quota._clock


class HanQuotaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "quota.sqlite"
        self.boot = BOOT_A
        self.mono = 100 * NS
        guard = patch.object(quota, "_clock", side_effect=lambda: (self.boot, self.mono))
        guard.start()
        self.addCleanup(guard.stop)

    def exhaust(self):
        quota.initialize(self.path)
        for _ in range(quota.LIMIT):
            self.assertTrue(quota.reserve(self.path))
        self.assertFalse(quota.reserve(self.path))

    def test_missing_fails_closed(self):
        self.assertFalse(quota.reserve(self.path))
        self.assertEqual(quota.status(self.path).reason, "missing")
        self.assertFalse(self.path.exists())

    def test_persistent_limit_and_window(self):
        self.exhaust()
        quota.initialize(self.path)
        self.assertFalse(quota.reserve(self.path))
        self.mono += quota.WINDOW_NS - 1
        self.assertFalse(quota.reserve(self.path))
        self.mono += 1
        self.assertTrue(quota.reserve(self.path))

    def test_wall_clock_jumps_do_not_expire_usage(self):
        self.exhaust()
        for wall in (9999999999, 1):
            with patch.object(quota.time, "time", return_value=wall):
                self.assertFalse(quota.reserve(self.path))

    def test_monotonic_rollback_denied(self):
        quota.initialize(self.path)
        self.assertTrue(quota.reserve(self.path))
        self.mono -= 1
        self.assertEqual(quota.reserve_result(self.path).reason, "clock_unavailable")

    def test_reboot_does_not_credit_unknown_elapsed_time(self):
        self.exhaust()
        self.boot = BOOT_B
        self.mono = 900000 * NS
        self.assertFalse(quota.reserve(self.path))
        self.mono += quota.WINDOW_NS - 1
        self.assertFalse(quota.reserve(self.path))
        self.mono += 1
        self.assertTrue(quota.reserve(self.path))

    def test_concurrent_reservations(self):
        quota.initialize(self.path)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: quota.reserve(self.path), range(110)))
        self.assertEqual(sum(results), quota.LIMIT)

    def test_corrupt_database_denied(self):
        self.path.write_bytes(b"invalid database")
        self.assertFalse(quota.reserve(self.path))
        with self.assertRaises(quota.InvalidLedger):
            quota.initialize(self.path)
        self.assertEqual(self.path.read_bytes(), b"invalid database")

    def test_inconsistent_reservation_denied(self):
        quota.initialize(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO reservations VALUES (100001)")
        self.assertFalse(quota.reserve(self.path))

    def test_invalid_clock_type_denied(self):
        quota.initialize(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE clock SET stamp='invalid'")
        self.assertFalse(quota.reserve(self.path))

    def test_deleted_reservation_denied(self):
        self.exhaust()
        with sqlite3.connect(self.path) as db:
            db.execute("DELETE FROM reservations WHERE rowid = (SELECT min(rowid) FROM reservations)")
        self.assertEqual(quota.reserve_result(self.path).reason, "ledger_invalid")

    def test_changed_reservation_denied(self):
        quota.initialize(self.path)
        self.mono += NS
        self.assertTrue(quota.reserve(self.path))
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE reservations SET stamp=0")
        self.assertEqual(quota.status(self.path).reason, "ledger_invalid")

    def test_status_read_only_and_sanitized(self):
        quota.initialize(self.path)
        initial = self.path.read_bytes()
        self.assertEqual(quota.status(self.path), quota.QuotaStatus("ready", 90))
        self.assertEqual(self.path.read_bytes(), initial)
        self.assertEqual(quota.reserve_result(self.path), quota.QuotaStatus("reserved", 89))
        self.assertEqual(quota.status(self.path), quota.QuotaStatus("ready", 89))

    def test_legacy_schema_preserved_and_denied(self):
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE reservations (stamp INTEGER NOT NULL)")
            db.execute("INSERT INTO reservations VALUES (100)")
        original = self.path.read_bytes()
        self.assertFalse(quota.reserve(self.path))
        with self.assertRaises(quota.InvalidLedger):
            quota.initialize(self.path)
        self.assertEqual(self.path.read_bytes(), original)

    def test_missing_boot_identity_denied(self):
        quota.initialize(self.path)
        with patch.object(quota, "_clock", side_effect=quota.InvalidClock):
            self.assertEqual(quota.status(self.path).reason, "clock_unavailable")
            self.assertFalse(quota.reserve(self.path))

    def test_missing_clock_row_denied(self):
        quota.initialize(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute("DELETE FROM clock")
        self.assertEqual(quota.status(self.path).reason, "ledger_invalid")

    def test_forward_logical_clock_tampering_denied(self):
        self.exhaust()
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE clock SET stamp=?", (quota.WINDOW_NS,))
        self.assertEqual(quota.reserve_result(self.path).reason, "ledger_invalid")

    def test_locked_storage_cannot_consume(self):
        quota.initialize(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            self.assertEqual(quota.reserve_result(self.path).reason, "storage_unavailable")
        self.assertEqual(quota.status(self.path).remaining, quota.LIMIT)

    def test_status_does_not_reanchor_after_reboot(self):
        self.exhaust()
        self.boot = BOOT_B
        self.mono = 900000 * NS
        original = self.path.read_bytes()
        self.assertEqual(quota.status(self.path).reason, "exhausted")
        self.assertEqual(self.path.read_bytes(), original)
        self.mono += quota.WINDOW_NS
        self.assertFalse(quota.reserve(self.path))

    @unittest.skipUnless(quota.BOOT_ID.is_file(), "requires Linux boot identity")
    def test_real_linux_clock_concurrent_workers(self):
        # Override the deterministic clock only for a real local concurrency check.
        with patch.object(quota, "_clock", wraps=REAL_CLOCK):
            quota.initialize(self.path)
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(lambda _: quota.reserve(self.path), range(110)))
        self.assertEqual(sum(results), quota.LIMIT)
