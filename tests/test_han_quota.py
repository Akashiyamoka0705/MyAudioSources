import tempfile
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from addon_server import han_quota as quota


class HanQuotaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "quota.sqlite"

    def test_missing_fails_closed(self):
        self.assertFalse(quota.reserve(self.path))
        self.assertFalse(self.path.exists())

    def test_persistent_limit_and_window(self):
        quota.initialize(self.path)
        with patch.object(quota.time, "time", return_value=100000):
            for _ in range(90):
                self.assertTrue(quota.reserve(self.path))
            quota.initialize(self.path)
            self.assertFalse(quota.reserve(self.path))
        with patch.object(quota.time, "time", return_value=186399):
            self.assertFalse(quota.reserve(self.path))
        with patch.object(quota.time, "time", return_value=186400):
            self.assertTrue(quota.reserve(self.path))

    def test_clock_rollback_denied(self):
        quota.initialize(self.path)
        with patch.object(quota.time, "time", return_value=100000):
            self.assertTrue(quota.reserve(self.path))
        with patch.object(quota.time, "time", return_value=99999):
            self.assertFalse(quota.reserve(self.path))

    def test_concurrent_reservations(self):
        quota.initialize(self.path)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: quota.reserve(self.path), range(110)))
        self.assertEqual(sum(results), 90)

    def test_corrupt_database_denied(self):
        self.path.write_bytes(b"invalid database")
        self.assertFalse(quota.reserve(self.path))

    def test_inconsistent_reservation_denied(self):
        quota.initialize(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO reservations VALUES (100001)")
        with patch.object(quota.time, "time", return_value=100000):
            self.assertFalse(quota.reserve(self.path))

    def test_invalid_clock_type_denied(self):
        quota.initialize(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE clock SET stamp='invalid'")
        self.assertFalse(quota.reserve(self.path))
