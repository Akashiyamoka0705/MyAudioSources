import unittest
from unittest.mock import AsyncMock, patch

from addon_server import app as gateway


class ProviderMetricsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        gateway.app.state.provider_metrics_loaded = True
        gateway.app.state.provider_metrics = {"schemaVersion": 1, "providers": {}}
        gateway.app.state.metrics_pending = 0

    async def test_records_aggregate_search_and_stream_outcomes(self):
        upstream = gateway._base_from_manifest(
            "https://serein-alt.gaury.dev/private/serein/manifest.json",
            "serein", "alternate", "serein-alt.gaury.dev",
        )
        await gateway._record_provider_event(upstream, "search_success", 120)
        await gateway._record_provider_event(upstream, "search_empty", 80)
        await gateway._record_provider_event(upstream, "stream_error", 200, "upstream_timeout")
        await gateway._record_provider_event(upstream, "stream_error", 220, "token=secret https://private.invalid/path")

        row = gateway.app.state.provider_metrics["providers"]["serein.alternate"]
        self.assertEqual(row["searchAttempts"], 2)
        self.assertEqual(row["searchSuccesses"], 1)
        self.assertEqual(row["searchEmpty"], 1)
        self.assertEqual(row["streamAttempts"], 2)
        self.assertEqual(row["streamErrors"], 2)
        self.assertEqual(row["errorCodeCounts"], {"upstream_timeout": 1, "upstream_error": 1})
        self.assertEqual(row["lastErrorCode"], "upstream_error")
        self.assertNotIn("secret", str(row["errorCodeCounts"]))
        self.assertEqual(row["avgSearchResponseMs"], 100.0)
        self.assertNotIn("query", row)
        self.assertNotIn("track", row)
        self.assertNotIn("url", row)

    def test_ranking_keeps_main_first_alternate_second_and_muzo_last(self):
        serein = gateway._base_from_manifest(
            "https://serein.gaury.dev/private/serein/manifest.json",
            "serein", "primary",
        )
        alternate = gateway._base_from_manifest(
            "https://serein-alt.gaury.dev/alternate/manifest.json",
            "serein", "alternate", "serein-alt.gaury.dev",
        )
        muzo = gateway._base_from_manifest(
            "https://bitchord-addon.kouzu.in/private/muzo/manifest.json",
            "muzo", "primary",
        )
        items = [serein, alternate, muzo]
        gateway.app.state.provider_metrics["providers"] = {
            "serein.primary": {"searchAttempts": 4, "searchSuccesses": 0},
            "muzo.primary": {"searchAttempts": 20, "searchSuccesses": 20},
        }
        self.assertEqual(gateway._ranked_upstreams(items), [serein, alternate, muzo])

        # Health history does not permanently override configured main-first priority.
        gateway.app.state.provider_metrics["providers"]["serein.primary"] = {
            "searchAttempts": 10, "searchSuccesses": 1, "avgSearchResponseMs": 900,
        }
        gateway.app.state.provider_metrics["providers"]["serein.alternate"] = {
            "searchAttempts": 10, "searchSuccesses": 9, "avgSearchResponseMs": 150,
        }
        ranked = gateway._ranked_upstreams([alternate, muzo, serein])
        self.assertEqual([(item.provider, item.instance) for item in ranked], [
            ("serein", "primary"), ("serein", "alternate"), ("muzo", "primary"),
        ])

    def test_alternate_accepts_either_allowlisted_serein_portal_host(self):
        upstream = gateway._base_from_manifest(
            "https://serein.gaury.dev/private/same/manifest.json",
            "serein", "alternate",
        )
        self.assertEqual(upstream.host, "serein.gaury.dev")

    def test_identical_serein_manifest_urls_are_deduplicated(self):
        manifest = "https://serein.gaury.dev/private/shared/manifest.json"
        with patch.dict("os.environ", {
            "SEREIN_ADDON_URL": manifest,
            "SEREIN_ALT_ADDON_URL": manifest,
            "MUZO_ADDON_URL": "",
        }, clear=False):
            upstreams = gateway.configured_upstreams()
        serein = [item for item in upstreams if item.provider == "serein"]
        self.assertEqual(len(serein), 1)
        self.assertEqual(serein[0].instance, "primary")

    async def test_live_search_failure_updates_sanitized_error_aggregate(self):
        upstream = gateway._base_from_manifest(
            "https://serein.gaury.dev/private/serein/manifest.json",
            "serein", "primary",
        )
        with patch.object(gateway, "configured_upstreams", return_value=[upstream]), \
             patch.object(gateway, "_refresh_provider_database", new=AsyncMock()), \
             patch.object(gateway, "_ensure_metrics_loaded", new=AsyncMock()), \
             patch.object(gateway, "_get_json", new=AsyncMock(side_effect=ValueError("upstream_http_401"))):
            with self.assertRaises(gateway.HTTPException) as raised:
                await gateway.search(q="diagnostic test", provider="serein", instance="primary")
        self.assertEqual(raised.exception.status_code, 503)
        row = gateway.app.state.provider_metrics["providers"]["serein.primary"]
        self.assertEqual(row["searchErrors"], 1)
        self.assertEqual(row["lastErrorCode"], "upstream_http_401")
        self.assertEqual(row["errorCodeCounts"], {"upstream_http_401": 1})

    def test_upstream_error_codes_are_sanitized_and_distinguish_auth(self):
        self.assertEqual(
            gateway._safe_upstream_error_code(ValueError("upstream_http_401")),
            "upstream_http_401",
        )
        self.assertEqual(
            gateway._safe_upstream_error_code(ValueError("upstream_http_503")),
            "upstream_http_5xx",
        )
        self.assertEqual(
            gateway._safe_upstream_error_code(ValueError("upstream_redirect_refused")),
            "upstream_redirect_refused",
        )
        self.assertEqual(
            gateway._safe_upstream_error_code(ValueError("upstream_dns_failed")),
            "upstream_dns_error",
        )
        self.assertEqual(
            gateway._safe_upstream_error_code(ValueError("upstream_tls_failed")),
            "upstream_tls_error",
        )
        self.assertEqual(
            gateway._safe_upstream_error_code(ValueError("upstream_connect_failed")),
            "upstream_connect_error",
        )
        self.assertEqual(
            gateway._safe_upstream_error_code(ValueError("https://example.invalid/private/token")),
            "upstream_error",
        )


if __name__ == "__main__":
    unittest.main()
