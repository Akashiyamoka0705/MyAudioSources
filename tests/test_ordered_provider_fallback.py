import unittest
from unittest.mock import AsyncMock, patch

from addon_server import app as gateway


class SharedSereinHostTests(unittest.TestCase):
    def test_shared_host_accepts_both_instances_and_deduplicates(self):
        url = "https://addon.serein.gaury.dev/addon/ephemera/test-token/manifest.json"
        for instance in ("primary", "alternate"):
            upstream = gateway._base_from_manifest(url, "serein", instance)
            self.assertEqual(upstream.instance, instance)
        with patch.dict("os.environ", {"SEREIN_ADDON_URL": url,
                                      "SEREIN_ALT_ADDON_URL": url}, clear=True):
            upstreams = gateway.configured_upstreams()
        self.assertEqual(len(upstreams), 1)
        self.assertEqual(upstreams[0].instance, "primary")

    def test_shared_endpoint_indicator_requires_two_valid_equal_urls(self):
        url = "https://addon.serein.gaury.dev/addon/ephemera/test-token/manifest.json"
        for alternate, expected in (
            (url, True),
            ("", False),
            (url.replace("test-token", "different-token"), False),
            (url.replace("https:", "http:"), False),
        ):
            with self.subTest(expected=expected):
                with patch.dict("os.environ", {"SEREIN_ADDON_URL": url,
                                              "SEREIN_ALT_ADDON_URL": alternate}, clear=True):
                    self.assertIs(gateway._serein_shared_endpoint(), expected)

    def test_shared_host_does_not_allow_unapproved_variants(self):
        for url in (
            "https://addon.serein.gaury.dev.example.com/manifest.json",
            "http://addon.serein.gaury.dev/manifest.json",
            "https://addon.serein.gaury.dev/manifest.json?token=test",
            "https://addon.serein.gaury.dev:8443/manifest.json",
        ):
            for instance in ("primary", "alternate"):
                with self.subTest(url=url, instance=instance):
                    with self.assertRaises(ValueError):
                        gateway._base_from_manifest(url, "serein", instance)


class HanReservedPriorityTests(unittest.TestCase):
    def test_reserved_priority_after_muzo(self):
        rows = [
            gateway.Upstream("hanhires", "primary", "https://hanhires.my.id/p/example/test", "hanhires.my.id"),
            gateway.Upstream("muzo", "primary", "https://example.invalid", "example.invalid"),
            gateway.Upstream("serein", "alternate", "https://example.invalid", "example.invalid"),
            gateway.Upstream("serein", "primary", "https://example.invalid", "example.invalid"),
        ]
        self.assertEqual(gateway._ranked_upstreams(rows), list(reversed(rows)))

    def test_configured_han_secret_does_not_activate_provider(self):
        with patch.dict("os.environ", {
            "HAN_HIRES_ADDON_URL": "https://hanhires.my.id/p/example/test/manifest.json"
        }, clear=True):
            self.assertEqual(gateway.configured_upstreams(), [])
        self.assertNotIn("hanhires", gateway.ALLOWED_HOSTS)


class OrderedProviderFallbackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.serein = gateway._base_from_manifest(
            "https://serein-alt.gaury.dev/private/serein/manifest.json",
            "serein", "alternate",
            "serein-alt.gaury.dev",
        )
        self.muzo = gateway._base_from_manifest(
            "https://bitchord-addon.kouzu.in/private/muzo/manifest.json",
            "muzo", "primary",
        )

    async def run_search(self, responses):
        with patch.object(
            gateway, "_refresh_provider_database", new_callable=AsyncMock
        ), patch.object(
            gateway, "configured_upstreams",
            return_value=[self.serein, self.muzo],
        ), patch.object(
            gateway, "_get_json", new_callable=AsyncMock
        ) as fetch:
            fetch.side_effect = responses
            result = await gateway.search(q="test track")
        return result, fetch

    async def test_stops_after_serein_returns_tracks_and_does_not_query_muzo(self):
        result, fetch = await self.run_search([
            {"tracks": [{"id": "serein-track", "title": "Found by Serein"}]},
        ])

        self.assertEqual(len(result["tracks"]), 1)
        self.assertTrue(result["tracks"][0]["id"].startswith("serein.alternate."))
        self.assertEqual(fetch.await_count, 1)
        self.assertEqual(fetch.await_args.args[0].provider, "serein")

    async def test_uses_muzo_only_when_serein_returns_no_tracks(self):
        result, fetch = await self.run_search([
            {"tracks": []},
            {"tracks": [{"id": "muzo-track", "title": "Found by Muzo"}]},
        ])

        self.assertEqual(len(result["tracks"]), 1)
        self.assertTrue(result["tracks"][0]["id"].startswith("muzo.primary."))
        self.assertEqual(fetch.await_count, 2)
        self.assertEqual(fetch.await_args.args[0].provider, "muzo")

    async def test_uses_muzo_when_serein_fails(self):
        result, fetch = await self.run_search([
            ValueError("simulated Serein failure"),
            {"tracks": [{"id": "muzo-track", "title": "Fallback result"}]},
        ])

        self.assertEqual(len(result["tracks"]), 1)
        self.assertTrue(result["tracks"][0]["id"].startswith("muzo.primary."))
        self.assertEqual(fetch.await_count, 2)


if __name__ == "__main__":
    unittest.main()
