"""Scoped route acceptance: real router/registry, mock metadata, synthetic bytes only."""
import unittest
from collections import OrderedDict
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from fastapi import FastAPI

from addon_server import discovery
from audio_engine.media_probe import inspect_media_prefix
from audio_engine.registry import SourceRegistry
from audio_engine.wikimedia import WikimediaSourceAdapter
from test_wikimedia_adapter import Gate, fixture


def flac_header():
    # Header measurements only, not a real recording or playable audio.
    packed = (44100 << 44) | (1 << 41) | (15 << 36) | (180 * 44100)
    return (b"fLaC" + bytes([0x80, 0, 0, 34]) + (4096).to_bytes(2, "big") * 2
            + bytes(6) + packed.to_bytes(8, "big") + bytes(16))


class ScopedAcceptanceTests(unittest.IsolatedAsyncioTestCase):
    async def test_scoped_acceptance_and_fresh_license_range_gates(self):
        for failure in (None, "license_changed", "range_ignored"):
            with self.subTest(failure=failure):
                await self.run_fixture(failure)

    async def run_fixture(self, failure):
        page = fixture()
        media_url = page["imageinfo"][0]["url"]
        metadata = page["imageinfo"][0]["extmetadata"]
        native_calls, prefix_calls, range_calls = [], [], []

        def native_response(request):
            self.assertEqual(request.url.host, "commons.wikimedia.org")
            native_calls.append(request.url.params)
            return httpx.Response(200, json={"query": {"pages": [page]}})

        async def prefix(url):
            self.assertEqual(url, media_url)
            prefix_calls.append(url)
            return inspect_media_prefix(flac_header())

        def range_response(request, timeout):
            self.assertEqual(request.full_url, media_url)
            start, end = map(int, request.get_header("Range").removeprefix("bytes=").split("-"))
            self.assertGreater(start, 0)
            self.assertLessEqual(end - start + 1, 16384)
            range_calls.append(start)
            response = MagicMock()
            response.status = 200 if failure == "range_ignored" and len(range_calls) == 2 else 206
            response.headers = {"Content-Range": f"bytes {start}-{end}/9000000"}
            response.read.return_value = b"x" * (end - start + 1)
            response.__enter__.return_value = response
            return response

        async def identity(request):
            return request

        app = FastAPI()
        app.include_router(discovery.router, prefix="/discovery")
        async with httpx.AsyncClient(transport=httpx.MockTransport(native_response)) as native:
            registry = SourceRegistry()
            registry.register(discovery._LimitedAdapter(WikimediaSourceAdapter(native, Gate())))
            with patch.object(discovery, "registry", registry), patch.object(discovery, "_cache", OrderedDict()), \
                 patch.object(discovery, "_rate_hits", {}), \
                 patch.object(discovery, "resolve_gateway_intent", side_effect=identity), \
                 patch.object(discovery, "_musicbrainz_cache", return_value=None), \
                 patch.object(discovery, "probe_media_url_async", side_effect=prefix), \
                 patch("audio_engine.media_range_probe._validate_public_https"), \
                 patch("audio_engine.media_range_probe.build_opener") as opener, \
                 patch("socket.create_connection", side_effect=AssertionError("external connection forbidden")):
                opener.return_value.open.side_effect = range_response
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                             base_url="https://fixture.invalid") as client:
                    manifest = await client.get("/discovery/manifest.json")
                    self.assertEqual(manifest.json()["id"], "org.myaudiosources.discovery")
                    search = await client.get("/discovery/search", params={
                        "q": "Test Song Test Artist", "title": "Test Song", "artist": "Test Artist"})
                    self.assertEqual(search.status_code, 200, search.text)
                    rows = search.json()["tracks"]
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(rows[0]["sourcePage"], "https://commons.wikimedia.org/?curid=123")
                    self.assertEqual(rows[0]["audioQuality"], "LOSSLESS")
                    self.assertNotIn("url", rows[0])
                    self.assertEqual(len(prefix_calls), 1)
                    self.assertEqual(len(range_calls), 1)
                    if failure == "license_changed":
                        metadata["LicenseShortName"]["value"] = "CC BY"
                    stream = await client.get("/discovery/stream/" + rows[0]["id"])
                    if failure == "license_changed":
                        self.assertEqual(stream.status_code, 502)
                        self.assertEqual(len(prefix_calls), 1)
                        self.assertEqual(len(range_calls), 1)
                    else:
                        self.assertEqual(stream.status_code, 200, stream.text)
                        body = stream.json()
                        self.assertEqual(body["sourcePage"], rows[0]["sourcePage"])
                        self.assertEqual((body["sampleRate"], body["bitDepth"], body["channels"]), (44100, 16, 2))
                        self.assertEqual(body["rangeSupport"], "range_ignored" if failure else "range_supported")
                        self.assertEqual(len(prefix_calls), 2)
                        self.assertEqual(len(range_calls), 2)
                    self.assertEqual(native_calls[-1]["pageids"], "123")
