import unittest
from unittest.mock import patch

from addon_server import app as gateway


class ProviderCooldownTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        gateway.app.state.provider_metrics_loaded = True
        gateway.app.state.provider_metrics = {"schemaVersion": 1, "providers": {}}
        gateway.app.state.metrics_pending = 0

    def upstream(self):
        return gateway._base_from_manifest(
            "https://serein-alt.gaury.dev/private/serein/manifest.json",
            "serein", "alternate", "serein-alt.gaury.dev",
        )

    async def test_three_consecutive_failures_start_one_minute_cooldown(self):
        upstream = self.upstream()
        with patch.object(gateway.time, "time", return_value=1000):
            for _ in range(3):
                await gateway._record_provider_event(upstream, "search_error", 100)
            row = gateway.app.state.provider_metrics["providers"]["serein.alternate"]
            self.assertEqual(row["consecutiveFailures"], 3)
            self.assertEqual(row["cooldownUntil"], 1060)
            self.assertTrue(gateway._is_provider_cooling_down(upstream, now=1059))
            self.assertFalse(gateway._is_provider_cooling_down(upstream, now=1060))

    async def test_cooldown_increases_with_repeated_failure_streaks(self):
        upstream = self.upstream()
        with patch.object(gateway.time, "time", return_value=2000):
            for _ in range(6):
                await gateway._record_provider_event(upstream, "stream_error", 100)
            row = gateway.app.state.provider_metrics["providers"]["serein.alternate"]
            self.assertEqual(row["cooldownCount"], 4)
            self.assertEqual(row["cooldownUntil"], 2900)

    async def test_success_resets_failure_streak_and_cooldown(self):
        upstream = self.upstream()
        with patch.object(gateway.time, "time", return_value=3000):
            for _ in range(3):
                await gateway._record_provider_event(upstream, "search_error", 100)
            await gateway._record_provider_event(upstream, "search_success", 100)
            row = gateway.app.state.provider_metrics["providers"]["serein.alternate"]
            self.assertEqual(row["consecutiveFailures"], 0)
            self.assertIsNone(row["cooldownUntil"])
            self.assertFalse(gateway._is_provider_cooling_down(upstream, now=3001))

    async def test_empty_search_is_not_counted_as_provider_failure(self):
        upstream = self.upstream()
        await gateway._record_provider_event(upstream, "search_empty", 100)
        row = gateway.app.state.provider_metrics["providers"]["serein.alternate"]
        self.assertEqual(row["consecutiveFailures"], 0)
        self.assertIsNone(row["cooldownUntil"])


if __name__ == "__main__":
    unittest.main()
