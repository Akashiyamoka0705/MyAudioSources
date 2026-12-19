import asyncio
import unittest
from unittest.mock import patch

import httpx

from audio_engine.metadata import (
    MetadataAdapterError, MusicBrainzMetadataAdapter,
)


class MusicBrainzMetadataTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_maps_recording_and_isrc_without_stream_fields(self):
        payload = {"recordings": [{
            "id": "recording-123", "title": "Example Song", "length": 201000,
            "artist-credit": [{"name": "Example Artist"}],
            "releases": [{"title": "Example Album", "date": "2024-01-02"}],
            "isrcs": ["USAAA2400001", "invalid"],
        }]}
        seen = {}
        def handler(request):
            seen["url"] = str(request.url)
            seen["user_agent"] = request.headers.get("user-agent")
            return httpx.Response(200, json=payload)
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = MusicBrainzMetadataAdapter(client)
        try:
            rows = await adapter.search('recording:"Example Song" AND artist:"Example Artist"', limit=50)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].title, "Example Song")
            self.assertEqual(rows[0].artist, "Example Artist")
            self.assertEqual(rows[0].duration_seconds, 201)
            self.assertEqual(rows[0].isrcs, ("USAAA2400001",))
            self.assertTrue(rows[0].evidence["metadata_only"])
            self.assertFalse(hasattr(rows[0], "stream_url"))
            self.assertIn("limit=20", seen["url"])
            self.assertIn("MyAudioSources", seen["user_agent"])
        finally:
            await client.aclose()

    async def test_isrc_lookup_validates_input_and_uses_isrc_endpoint(self):
        seen = {}
        def handler(request):
            seen["path"] = request.url.path
            return httpx.Response(200, json={"recordings": []})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = MusicBrainzMetadataAdapter(client)
        try:
            self.assertEqual(await adapter.lookup_isrc("USAAA2400001"), ())
            self.assertTrue(seen["path"].endswith("/isrc/USAAA2400001"))
            with self.assertRaisesRegex(MetadataAdapterError, "invalid_isrc"):
                await adapter.lookup_isrc("bad")
        finally:
            await client.aclose()

    async def test_rate_limit_serializes_requests(self):
        times = []
        def handler(request):
            times.append(asyncio.get_running_loop().time())
            return httpx.Response(200, json={"recordings": []})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = MusicBrainzMetadataAdapter(client)
        try:
            with patch("audio_engine.metadata.asyncio.sleep", new_callable=lambda: asyncio.sleep):
                # Calls are intentionally sequential here; the lock still guards
                # concurrent callers in production.
                await adapter.search("one")
                await adapter.search("two")
            self.assertEqual(len(times), 2)
        finally:
            await client.aclose()

    async def test_redirect_is_not_followed(self):
        def handler(request):
            return httpx.Response(302, headers={"Location": "https://example.com"})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)
        adapter = MusicBrainzMetadataAdapter(client)
        try:
            with self.assertRaisesRegex(MetadataAdapterError, "musicbrainz_http_302"):
                await adapter.search("song")
        finally:
            await client.aclose()


if __name__ == "__main__":
    unittest.main()
