import unittest

import httpx

from audio_engine.audius import AudiusSourceAdapter
from audio_engine.core import SearchRequest
from audio_engine.internet_archive import InternetArchiveSourceAdapter
from audio_engine.registry import SourceRegistry
from audio_engine.search_diagnostics import classify_search_error, public_source_search
from audio_engine.wikimedia import WikimediaSourceAdapter, _SearchCooldown


class Gate:
    async def enter(self):
        pass

    def cooldown(self):
        pass


class PublicSourceDiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    async def test_upstream_failure_not_empty_and_no_secrets(self):
        def fail(request):
            return httpx.Response(429, json={"token": "private-token"})
        def empty(request):
            return httpx.Response(200, json={"data": []})
        async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as commons, \
                httpx.AsyncClient(transport=httpx.MockTransport(empty)) as audius:
            registry = SourceRegistry()
            registry.register(WikimediaSourceAdapter(commons, Gate()))
            registry.register(AudiusSourceAdapter(audius))
            result = await registry.find_best_audio(SearchRequest("private-query", browse=True))
        report = result["discoveryReport"]
        self.assertEqual(report["pipelineStatus"], "partial")
        self.assertEqual(report["stages"]["catalog_search"]["status"], "partial")
        self.assertEqual(report["sourceSearch"], [
            {"sourceId": "audius", "status": "no_candidates"},
            {"sourceId": "wikimedia-commons", "status": "search_error", "failureCode": "rate_limited"},
        ])
        self.assertNotIn("private-token", str(report))
        self.assertNotIn("private-query", str(report))

    def test_public_rows_disallow_unrecognized_fields_and_sources(self):
        rows = [
            {"sourceId": "https://signed.example/private", "status": "search_error"},
            {"sourceId": "audius", "status": "search_error", "failureCode": "private-marker", "raw": "secret"},
            {"sourceId": "wikimedia-commons", "status": "private-status"},
        ]
        self.assertEqual(public_source_search(rows), [
            {"sourceId": "audius", "status": "search_error", "failureCode": "internal_error"},
        ])

    def test_timeout_and_arbitrary_message_are_distinct(self):
        self.assertEqual(classify_search_error(TimeoutError("secret")), "timeout")
        self.assertEqual(classify_search_error(RuntimeError("openverse_http_429")), "internal_error")

    async def test_unknown_wikimedia_api_error(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"error": {"code": "unknown", "info": "private-marker"}})
        )) as client:
            registry = SourceRegistry()
            registry.register(WikimediaSourceAdapter(client, Gate(), search_cooldown=_SearchCooldown()))
            result = await registry.find_best_audio(SearchRequest("song", browse=True))
        report = result["discoveryReport"]
        self.assertEqual(report["sourceSearch"][0]["failureCode"], "api_error")
        self.assertNotIn("private-marker", str(report))

    async def test_malformed_response_is_not_empty_catalog(self):
        for adapter in (AudiusSourceAdapter, InternetArchiveSourceAdapter):
            with self.subTest(adapter=adapter.__name__):
                async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, json={"unexpected": "private-marker"})
                )) as client:
                    registry = SourceRegistry()
                    registry.register(adapter(client))
                    result = await registry.find_best_audio(SearchRequest("song", browse=True))
                report = result["discoveryReport"]
                self.assertEqual(report["pipelineStatus"], "failed")
                self.assertEqual(report["sourceSearch"][0]["failureCode"], "invalid_response")
                self.assertNotIn("private-marker", str(report))
