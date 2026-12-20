import unittest

import httpx

from audio_engine.core import Candidate, SearchRequest
from audio_engine.audius import AudiusSourceAdapter, AudiusAdapterError


class AudiusAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_maps_track_metadata_and_filters_gated_and_unlisted(self):
        payload = {"data": [
            {"id": "abc123", "title": "Example Song", "user": {"name": "Example Artist"},
             "duration": 201, "isrc": "USAAA1234567", "is_stream_gated": False},
            {"id": "gated", "title": "Gated Song", "user": {"name": "Artist"},
             "duration": 190, "is_stream_gated": True},
            {"id": "hidden", "title": "Hidden Song", "user": {"name": "Artist"},
             "duration": 190, "is_unlisted": True},
        ]}
        seen = {}
        def handler(request):
            seen["host"] = request.url.host
            seen["path"] = request.url.path
            seen["query"] = request.url.params["query"]
            return httpx.Response(200, json=payload)
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = AudiusSourceAdapter(client)
        rows = await adapter.search(SearchRequest(query="Example Song", artist="Example Artist"))
        self.assertEqual(seen["host"], "api.audius.co")
        self.assertEqual(seen["path"], "/v1/tracks/search")
        self.assertEqual(seen["query"], "Example Song")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "abc123")
        self.assertEqual(rows[0]["artist"], "Example Artist")
        self.assertEqual(rows[0]["duration"], 201)
        self.assertEqual(rows[0]["isrc"], "USAAA1234567")
        await client.aclose()

    async def test_search_reorders_loose_results_by_title_and_artist_relevance(self):
        payload = {"data": [
            {"id": "loose", "title": "Twice Blessed at Death's Call",
             "user": {"name": "AloramystCreatives"}, "duration": 201},
            {"id": "exact", "title": "Twice", "user": {"name": "TWICE"}, "duration": 201},
            {"id": "near", "title": "Think Twice", "user": {"name": "Other Artist"},
             "duration": 201},
        ]}
        def handler(request):
            return httpx.Response(200, json=payload)
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        try:
            adapter = AudiusSourceAdapter(client)
            rows = await adapter.search(SearchRequest(query="Twice", artist="TWICE"))
            self.assertEqual(rows[0]["id"], "exact")
        finally:
            await client.aclose()

    async def test_search_expands_title_artist_variants_and_deduplicates(self):
        seen = []
        def handler(request):
            query = request.url.params["query"]
            seen.append(query)
            if query == "Yellow Coldplay":
                return httpx.Response(200, json={"data": [
                    {"id": "loose", "title": "Yellow Submarine", "user": {"name": "Other Artist"}},
                ]})
            return httpx.Response(200, json={"data": [
                {"id": "loose", "title": "Yellow Submarine", "user": {"name": "Other Artist"}},
                {"id": "exact", "title": "Yellow", "user": {"name": "Coldplay"}, "duration": 269},
            ]})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        try:
            adapter = AudiusSourceAdapter(client)
            rows = await adapter.search(SearchRequest(
                query="Yellow Coldplay", title="Yellow", artist="Coldplay"
            ))
            self.assertEqual(seen, ["Yellow Coldplay", "Yellow"])
            self.assertEqual([row["id"] for row in rows], ["exact", "loose"])
        finally:
            await client.aclose()

    async def test_resolve_uses_official_stream_endpoint_and_declares_not_verifies_mp3(self):
        adapter = AudiusSourceAdapter()
        result = await adapter.resolve(Candidate("audius", "Audius", "discovery", "abc123", "Song"))
        self.assertEqual(result["url"], "https://api.audius.co/v1/tracks/abc123/stream")
        self.assertEqual(result["codec"], "mp3")
        self.assertIn("unverified", result["quality"])
        self.assertEqual(result["evidence"]["access_class"], "public_only")

    async def test_resolve_rejects_malformed_track_ids(self):
        adapter = AudiusSourceAdapter()
        with self.assertRaisesRegex(AudiusAdapterError, "invalid_audius_track_id"):
            await adapter.resolve(Candidate("audius", "Audius", "discovery", "../secret", "Song"))

    async def test_api_redirects_are_rejected(self):
        def handler(request):
            return httpx.Response(302, headers={"Location": "https://evil.example/"})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = AudiusSourceAdapter(client)
        with self.assertRaisesRegex(AudiusAdapterError, "audius_api_redirect_rejected"):
            await adapter.search(SearchRequest(query="Song"))
        await client.aclose()


if __name__ == "__main__":
    unittest.main()
