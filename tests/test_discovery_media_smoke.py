import unittest
from argparse import Namespace
from unittest.mock import AsyncMock, patch

import httpx
from scripts import discovery_gateway_smoke as smoke


class MediaSmokeTests(unittest.IsolatedAsyncioTestCase):
    async def test_media_gate(self):
        good = dict(integrity="verified_flac", sample_rate=44100, bit_depth=16, channels=2)
        for enabled, media, seek, expected in (
            (False, {}, {}, "qualified_stream"),
            (True, good, {"status": "range_supported"}, "qualified_stream"),
            (True, {**good, "integrity": "verified_lossy"}, {}, "failed"),
            (True, {**good, "sample_rate": 0}, {}, "failed"),
            (True, {**good, "bit_depth": 0}, {}, "failed"),
            (True, {**good, "channels": 0}, {}, "failed"),
            (True, good, {"status": "range_ignored"}, "failed"),
            (True, RuntimeError("private"), {}, "failed"),
        ):
            with self.subTest(enabled=enabled, media=media, seek=seek):
                def handler(request):
                    if request.url.path.endswith("manifest.json"):
                        return httpx.Response(200, json={
                            "id": "org.myaudiosources.discovery",
                            "resources": ["search", "stream"], "searchMetadata": True})
                    if request.url.path.endswith("/search"):
                        return httpx.Response(200, json={"tracks": [{"id": "a"*32}]})
                    return httpx.Response(200, json={"url": "https://example.org/private"})
                client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
                prefix = AsyncMock(side_effect=media) if isinstance(media, Exception) else AsyncMock(return_value=media)
                with patch.object(smoke.httpx, "AsyncClient", return_value=client), patch(
                    "audio_engine.media_probe.probe_media_url_async", new=prefix
                ), patch("audio_engine.media_range_probe.probe_media_range_async", new=AsyncMock(return_value=seek)) as range_probe:
                    result = await smoke.check(Namespace(base_url="https://example.org",
                        query="fixture", title="fixture", artist="creator", verify_media=enabled))
                    self.assertEqual(result["outcome"], expected)
                    self.assertNotIn("private", str(result))
                    if not enabled:
                        prefix.assert_not_awaited()
                        range_probe.assert_not_awaited()
                    elif media == good:
                        range_probe.assert_awaited_once()
