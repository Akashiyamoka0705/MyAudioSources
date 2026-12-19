import unittest
from unittest.mock import AsyncMock, patch

from addon_server import app as gateway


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
