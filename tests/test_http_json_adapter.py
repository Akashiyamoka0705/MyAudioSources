import json
import os
import unittest

import httpx

from audio_engine.core import Candidate, SearchRequest
from audio_engine.http_json_adapter import (
    HTTPJSONAdapterConfig, HTTPJSONAdapterError, HTTPJSONSourceAdapter,
)


class HTTPJSONAdapterTests(unittest.IsolatedAsyncioTestCase):
    def make_config(self, **overrides):
        values = dict(
            source_id="public-catalog", source_name="Public Catalog", tier="discovery",
            api_base_url="https://api.example.test/v1",
            api_hosts=("api.example.test",), media_hosts=("cdn.example.test",),
            search_path="search", resolve_path="tracks/{track_id}/stream",
            result_path="data.items",
            search_fields={"id": "track.id", "title": "track.name", "artist": "track.artist",
                           "duration": "track.duration"},
            resolve_url_path="data.stream", resolve_fields={"codec": "data.codec"},
        )
        values.update(overrides)
        return HTTPJSONAdapterConfig(**values)

    async def test_search_normalizes_nested_json_and_caps_results(self):
        payload = {"data": {"items": [
            {"track": {"id": str(i), "name": "Song", "artist": "Artist", "duration": 180}}
            for i in range(25)
        ]}}
        def handler(request):
            self.assertEqual(request.url.params["q"], "Song")
            self.assertEqual(request.url.params["limit"], "20")
            return httpx.Response(200, json=payload)
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = HTTPJSONSourceAdapter(self.make_config(), client)
        rows = await adapter.search(SearchRequest(query="Song"))
        self.assertEqual(len(rows), 20)
        self.assertEqual(rows[0]["id"], "0")
        await client.aclose()

    async def test_resolve_accepts_only_allowlisted_media_host(self):
        def handler(request):
            return httpx.Response(200, json={"data": {"stream": "https://cdn.example.test/song.flac",
                                                     "codec": "flac"}})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = HTTPJSONSourceAdapter(self.make_config(), client)
        result = await adapter.resolve(Candidate("public-catalog", "Public Catalog", "discovery",
                                                 "a/b", "Song"))
        self.assertEqual(result["codec"], "flac")
        self.assertEqual(result["url"], "https://cdn.example.test/song.flac")
        await client.aclose()

    async def test_resolve_rejects_unapproved_stream_host(self):
        def handler(request):
            return httpx.Response(200, json={"data": {"stream": "https://evil.example/song.flac"}})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = HTTPJSONSourceAdapter(self.make_config(), client)
        with self.assertRaisesRegex(HTTPJSONAdapterError, "endpoint_host_not_allowed"):
            await adapter.resolve(Candidate("public-catalog", "Public Catalog", "discovery",
                                             "1", "Song"))
        await client.aclose()

    async def test_redirects_are_not_followed(self):
        def handler(request):
            return httpx.Response(302, headers={"Location": "https://evil.example/"})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = HTTPJSONSourceAdapter(self.make_config(), client)
        with self.assertRaisesRegex(HTTPJSONAdapterError, "upstream_redirect_rejected"):
            await adapter.search(SearchRequest(query="Song"))
        await client.aclose()

    async def test_api_key_is_read_from_environment_not_config_value(self):
        os.environ["TEST_AUDIO_API_KEY"] = "test-secret"
        seen = {}
        def handler(request):
            seen["authorization"] = request.headers.get("Authorization")
            return httpx.Response(200, json={"data": {"items": []}})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = HTTPJSONSourceAdapter(self.make_config(api_key_env="TEST_AUDIO_API_KEY"), client)
        await adapter.search(SearchRequest(query="Song"))
        self.assertEqual(seen["authorization"], "Bearer test-secret")
        await client.aclose()
        del os.environ["TEST_AUDIO_API_KEY"]

    def test_rejects_unpinned_api_host_and_absolute_endpoint_path(self):
        with self.assertRaises(HTTPJSONAdapterError):
            HTTPJSONSourceAdapter(self.make_config(api_base_url="https://evil.example/v1"))
        with self.assertRaises(HTTPJSONAdapterError):
            HTTPJSONSourceAdapter(self.make_config(search_path="https://evil.example/search"))


if __name__ == "__main__":
    unittest.main()
