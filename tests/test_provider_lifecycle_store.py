import sqlite3
import tempfile
import unittest
from pathlib import Path

from addon_server.provider_lifecycle import ProviderState as S
from addon_server.provider_lifecycle_store import initialize, read, apply_event, StateUnavailable


class LifecycleStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "state.sqlite"

    def test_missing_never_created(self):
        with self.assertRaises(StateUnavailable):
            read(self.path)
        with self.assertRaises(StateUnavailable):
            apply_event(self.path, "muzo.primary", 0, "qualified_success")
        self.assertFalse(self.path.exists())

    def test_initialization_and_reopen(self):
        initialize(self.path)
        self.assertEqual(read(self.path)["han.primary"].state, S.DISABLED)
        self.assertEqual(read(self.path)["muzo.primary"].state, S.SUSPENDED)
        r = apply_event(self.path, "muzo.primary", 0, "authorized_recovery_due")
        self.assertEqual(r.state, S.RECOVERING)
        self.assertEqual(read(self.path)["muzo.primary"], r)
        with self.assertRaises(FileExistsError):
            initialize(self.path)

    def test_stale_writer_rejected(self):
        initialize(self.path)
        apply_event(self.path, "muzo.primary", 0, "authorized_recovery_due")
        with self.assertRaises(StateUnavailable):
            apply_event(self.path, "muzo.primary", 0, "qualified_success")
        self.assertEqual(read(self.path)["muzo.primary"].state, S.RECOVERING)

    def test_invalid_record_fails_closed(self):
        initialize(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute("DELETE FROM lifecycle WHERE provider='muzo.primary'")
        with self.assertRaises(StateUnavailable):
            read(self.path)
        with self.assertRaises(StateUnavailable):
            apply_event(self.path, "serein.primary", 0, "authorized_recovery_due")
