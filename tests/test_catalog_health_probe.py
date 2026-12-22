import unittest
from datetime import datetime, timezone
from unittest.mock import Mock
from scripts.catalog_health_probe import collect, read_endpoint


class CatalogHealthProbeTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 23, tzinfo=timezone.utc)
        self.refresh = {"last_success_at": self.now.isoformat(),
                        "last_attempt_at": self.now.isoformat(),
                        "consecutive_failures": 0, "outcome": "verified"}

    def test_healthy(self):
        read = Mock(side_effect=[{"state": "ready", "private": "synthetic-secret"},
                                 self.refresh])
        result = collect(read, lambda: self.now)
        self.assertEqual(result, {"state": "healthy", "transport": "received",
                                  "observedAt": self.now.isoformat()})
        self.assertEqual([c.args for c in read.call_args_list],
                         [("status",), ("refresh-status",)])

    def test_transport_failure(self):
        result = collect(Mock(side_effect=OSError("synthetic-secret")), lambda: self.now)
        self.assertEqual(result["state"], "unverified")
        self.assertEqual(result["transport"], "probe_failed")
        self.assertNotIn("synthetic-secret", str(result))

    def test_invalid_payload(self):
        result = collect(Mock(side_effect=[{}, {}]), lambda: self.now)
        self.assertEqual(result["state"], "unverified")
        self.assertEqual(result["transport"], "received")

    def test_unknown_endpoint_rejected(self):
        with self.assertRaises(ValueError):
            read_endpoint("other")
