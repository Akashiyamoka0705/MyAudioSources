"""Release-gate states without contacting external providers."""
import unittest

import httpx

from scripts.unified_gateway_smoke import check_fallback, readiness_exit_code


ROW = {"title": "Yellow", "artist": "Coldplay", "sourceTier": "known_provider", "id": "a"*32}
MEDIA = {"url": "https://example.com/audio", "sourceTier": "known_provider",
         "qualityEvidence": "media_header", "audioQuality": "LOSSLESS",
         "mediaVerification": {"status": "header_verified"}}


class ReleaseReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def check(self, rows=None, media=None, search_status=200, stream_status=200):
        def handler(request):
            if request.url.path.endswith("/search"):
                return httpx.Response(search_status, json={"tracks": [ROW] if rows is None else rows})
            return httpx.Response(stream_status, json=MEDIA if media is None else media)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await check_fallback(client)

    async def test_verified_fallback(self):
        self.assertEqual(await self.check(), "server_qualified")

    async def test_empty_and_discovery_only_do_not_qualify_fallback(self):
        self.assertEqual(await self.check(rows=[]), "fallback_not_exercised")
        self.assertEqual(await self.check(rows=[{**ROW, "sourceTier": "discovery"}]), "fallback_not_exercised")

    async def test_unavailable_search_and_stream(self):
        self.assertEqual(await self.check(search_status=503), "fallback_unavailable")
        self.assertEqual(await self.check(stream_status=401), "fallback_unavailable")

    async def test_wrong_identity_and_invalid_id(self):
        self.assertEqual(await self.check(rows=[ROW, {**ROW, "artist": "Other"}]), "identity_or_contract_failed")
        self.assertEqual(await self.check(rows=[{**ROW, "id": "unsafe"}]), "identity_or_contract_failed")

    async def test_unverified_media_does_not_qualify(self):
        self.assertEqual(await self.check(media={**MEDIA, "qualityEvidence": "provider_reported"}), "fallback_media_unverified")
        self.assertEqual(await self.check(media={**MEDIA, "mediaVerification": {}}), "fallback_media_unverified")
        self.assertEqual(await self.check(media={**MEDIA, "audioQuality": "UNKNOWN"}), "fallback_media_unverified")

    async def test_wrong_tier_lossy_and_unsafe_url_fail(self):
        for override in ({"sourceTier": "discovery"}, {"audioQuality": "LOSSY"}, {"url": "http://example.com/audio"},
                         {"url": "https://user:password@example.com/audio"}):
            self.assertEqual(await self.check(media={**MEDIA, **override}), "identity_or_contract_failed")

    def test_strict_release_exit_codes(self):
        for state in ("fallback_unavailable", "fallback_not_exercised", "fallback_media_unverified"):
            self.assertEqual(readiness_exit_code(state), 0)
            self.assertEqual(readiness_exit_code(state, strict=True), 1)
        self.assertEqual(readiness_exit_code("identity_or_contract_failed"), 1)
        self.assertEqual(readiness_exit_code("server_qualified", strict=True), 0)
