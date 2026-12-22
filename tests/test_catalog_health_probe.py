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
        self.assertEqual(result["state"], "healthy")
        self.assertEqual(result["transport"], "received")
        self.assertEqual(result["observedAt"], self.now.isoformat())
        self.assertEqual(result["metrics"]["verifiedReadAgeSeconds"], 0)
        self.assertEqual(result["metrics"]["refreshDurationSeconds"], 0)
        self.assertNotIn("synthetic-secret", str(result))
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

    def test_metrics_reject_untrusted_values(self):
        result = collect(Mock(side_effect=[{"state": "restored_previous",
            "revision": "synthetic-secret", "record_count": True}, self.refresh]),
            lambda: self.now)
        self.assertEqual(result["state"], "warning")
        self.assertEqual(result["metrics"]["readiness"], "restored_previous")
        self.assertIsNone(result["metrics"]["revision"])
        self.assertIsNone(result["metrics"]["record_count"])
        self.assertNotIn("synthetic-secret", str(result))

    def test_failed_refresh_has_no_duration(self):
        self.refresh.update(outcome="failed", consecutive_failures=3)
        result = collect(Mock(side_effect=[{"state": "ready", "revision": 2,
            "record_count": 1}, self.refresh]), lambda: self.now)
        self.assertEqual(result["state"], "repeated_failures")
        self.assertEqual(result["metrics"]["revision"], 2)
        self.assertEqual(result["metrics"]["consecutiveFailures"], 3)
        self.assertIsNone(result["metrics"]["refreshDurationSeconds"])
