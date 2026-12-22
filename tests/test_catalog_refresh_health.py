import unittest
from datetime import datetime, timedelta, timezone
from scripts.catalog_refresh_health import assess


class CatalogRefreshHealthTests(unittest.TestCase):
    def test_states(self):
        now = datetime(2026, 12, 23, tzinfo=timezone.utc)
        cases = [
            (30, 0, "verified", "ready", "healthy"),
            (45, 0, "verified", "ready", "healthy"),
            (46, 0, "verified", "ready", "warning"),
            (75, 0, "verified", "ready", "warning"),
            (76, 0, "verified", "ready", "stale"),
            (30, 3, "failed", "ready", "repeated_failures"),
            (30, 1, "failed", "ready", "warning"),
            (30, 0, "checking", "ready", "checking"),
            (30, 0, "verified", "restored_previous", "warning"),
            (30, 0, "verified", "unavailable", "no_verified_catalog"),
            (30, 0, "verified", "disabled", "disabled"),
            (-2, 0, "verified", "ready", "unverified"),
            (30, 1, "verified", "ready", "unverified"),
        ]
        for minutes, failures, outcome, state, expected in cases:
            with self.subTest(expected=expected, minutes=minutes):
                refresh = {"last_success_at": (now-timedelta(minutes=minutes)).isoformat(),
                           "last_attempt_at": now.isoformat(),
                           "consecutive_failures": failures, "outcome": outcome}
                self.assertEqual(assess({"state": state}, refresh, now), expected)

    def test_invalid_and_missing(self):
        now = datetime.now(timezone.utc)
        self.assertEqual(assess({}, {}, now), "unverified")
        refresh = {"last_success_at": None, "last_attempt_at": None,
                   "consecutive_failures": 0, "outcome": "not_attempted"}
        self.assertEqual(assess({"state": "not_started"}, refresh, now), "no_verified_catalog")
        refresh["consecutive_failures"] = True
        self.assertEqual(assess({"state": "ready"}, refresh, now), "unverified")

    def test_stuck_check(self):
        now = datetime.now(timezone.utc)
        refresh = {"last_success_at": (now-timedelta(minutes=30)).isoformat(),
                   "last_attempt_at": (now-timedelta(minutes=3)).isoformat(),
                   "consecutive_failures": 0, "outcome": "checking"}
        self.assertEqual(assess({"state": "ready"}, refresh, now), "warning")
