import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from starlette.requests import Request

from audio_engine.core import Candidate
from addon_server import discovery
from addon_server.app import app


class FakeAdapter:
    async def resolve(self, candidate):
        return {"url": "https://cdn.example/audio.flac", "codec": "flac"}


class FakeRegistry:
    def __init__(self, candidates):
        self.candidates = candidates
        self.adapter = FakeAdapter()
        self.last_request = None

    async def find_best_audio(self, request, **kwargs):
        self.last_request = request
        return {
            "status": "match_found",
            "selected": self.candidates[0],
            "alternatives": self.candidates[1:],
        }

    def get(self, source_id):
        return self.adapter if source_id in {"audius", "internet-archive"} else None


def request_context(client_ip="testclient"):
    return Request({"type": "http", "method": "GET", "path": "/discovery/search",
                    "headers": [], "query_string": b"", "client": (client_ip, 12345),
                    "server": ("testserver", 443), "scheme": "https"})


def candidate(track_id="raw-track-id"):
    item = Candidate(
        "audius", "Audius", "discovery", track_id, "Song", "Artist",
        "Album", 180, stream_url="https://cdn.example/audio.flac",
    )
    item.evidence.update({
        "integrity": "verified_flac",
        "detected_codec": "flac",
        "detected_container": "flac",
        "stream_probe": "range_supported",
        "eligible": True,
    })
    return item


class FakeNoMatchRegistry:
    def __init__(self, pipeline_status):
        self.pipeline_status = pipeline_status

    async def find_best_audio(self, request, **kwargs):
        return {"status": "no_verified_match", "selected": None, "alternatives": [],
                "discoveryReport": {"pipelineStatus": self.pipeline_status}}


class DiscoverySmokeWorkflowTests(unittest.TestCase):
    def test_live_discovery_smoke_follows_successful_deployment_check(self):
        from pathlib import Path
        workflow = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "discovery-rechord-endpoint-smoke.yml"
        content = workflow.read_text(encoding="utf-8")
        self.assertIn("workflow_run:", content)
        self.assertNotIn("  push:", content)
        self.assertIn('"Deployed gateway smoke check"', content)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", content)
        gateway_workflow = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "gateway-smoke.yml"
        gateway_content = gateway_workflow.read_text(encoding="utf-8")
        self.assertIn('"addon_server/discovery.py"', gateway_content)
        self.assertIn('"audio_engine/**"', gateway_content)


class FakeBrokenRegistry:
    async def find_best_audio(self, request, **kwargs):
        raise RuntimeError("internal detail must not be exposed")


class DiscoveryManifestTests(unittest.IsolatedAsyncioTestCase):
    def test_discovery_routes_are_mounted_without_replacing_root_gateway(self):
        paths = {route.path for route in app.routes}
        self.assertIn("/discovery/manifest.json", paths)
        self.assertIn("/discovery/search", paths)
        self.assertIn("/discovery/stream/{track_id}", paths)
        self.assertIn("/manifest.json", paths)
        self.assertIn("/search", paths)
        self.assertIn("/stream/{track_id:path}", paths)

    async def test_manifest_is_separate_rechord_discovery_addon(self):
        manifest = await discovery.discovery_manifest()
        self.assertEqual(manifest["id"], "org.myaudiosources.discovery")
        self.assertEqual(manifest["resources"], ["search", "stream"])
        self.assertTrue(manifest["searchMetadata"])
        self.assertFalse(manifest["bitchordAuth"])


class DiscoveryEndpointTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        with discovery._cache_lock:
            discovery._cache.clear()
        with discovery._rate_lock:
            discovery._rate_hits.clear()

    async def test_search_returns_only_qualified_candidates_with_opaque_ids(self):
        rows = [candidate(), candidate("raw-track-two")]
        fake = FakeRegistry(rows)
        with patch.object(discovery, "registry", fake):
            response = await discovery.discovery_search(
                request_context=request_context(), q="Song Artist", title="Song", artist="Artist", album="", duration=None, isrc=""
            )
        self.assertEqual(len(response["tracks"]), 2)
        self.assertEqual(fake.last_request.title, "Song")
        self.assertEqual(fake.last_request.artist, "Artist")
        for row in response["tracks"]:
            self.assertEqual(len(row["id"]), 32)
            self.assertNotIn("raw-track", row["id"])
            self.assertEqual(row["audioQuality"], "LOSSLESS")
            self.assertEqual(row["format"], "flac")
            self.assertNotIn("streamURL", row)
            self.assertNotIn("url", row)

    async def test_stream_re_resolves_and_reprobes_before_returning_url(self):
        fake = FakeRegistry([candidate()])
        with patch.object(discovery, "registry", fake):
            search = await discovery.discovery_search(
                request_context=request_context(), q="Song", title="Song", artist="Artist", album="", duration=None, isrc=""
            )
            token = search["tracks"][0]["id"]
            with patch.object(discovery, "probe_media_url_async", new=AsyncMock(return_value={
                "integrity": "verified_flac", "detected_codec": "flac",
                "detected_container": "flac", "sample_rate": 44100, "bit_depth": 16,
                "channels": 2, "total_samples": 44100 * 180,
            })), patch.object(discovery, "probe_media_range_async",
                              new=AsyncMock(return_value={"status": "range_supported"})):
                response = await discovery.discovery_stream(token)
        self.assertEqual(response["url"], "https://cdn.example/audio.flac")
        self.assertEqual(response["audioQuality"], "LOSSLESS")
        self.assertEqual(response["sampleRate"], 44100)
        self.assertEqual(response["bitDepth"], 16)
        self.assertEqual(response["durationVerification"], "duration_matched")
        self.assertNotIn("encrypted", response)

    async def test_empty_catalog_returns_empty_tracks_but_total_outage_returns_503(self):
        with patch.object(discovery, "registry", FakeNoMatchRegistry("completed_without_qualified_sources")):
            response = await discovery.discovery_search(
                request_context=request_context("empty-catalog"), q="No match", title="No match",
                artist="Unknown Artist", album="", duration=None, isrc=""
            )
        self.assertEqual(response, {"tracks": []})
        with patch.object(discovery, "registry", FakeNoMatchRegistry("failed")):
            with self.assertRaises(HTTPException) as caught:
                await discovery.discovery_search(
                    request_context=request_context("source-outage"), q="Song", title="Song",
                    artist="Artist", album="", duration=None, isrc=""
                )
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.detail["code"], "discovery_sources_unavailable")
        self.assertEqual(caught.exception.detail["pipelineStatus"], "failed")

    async def test_unavailable_sources_return_only_sanitized_search_diagnostics(self):
        fake = FakeNoMatchRegistry("partial")
        fake.find_best_audio = AsyncMock(return_value={
            "selected": None, "alternatives": [],
            "discoveryReport": {"pipelineStatus": "partial", "sourceSearch": [
                {"sourceId": "audius", "status": "search_error", "failureCode": "rate_limited",
                 "url": "https://example.invalid/private"},
                {"sourceId": "wikimedia-commons", "status": "no_candidates"},
                {"sourceId": "private", "status": "search_error", "failureCode": "secret"},
            ]},
        })
        with patch.object(discovery, "registry", fake):
            with self.assertRaises(HTTPException) as caught:
                await discovery.discovery_search(
                    request_context=request_context("sanitized"), q="Song", title="Song",
                    artist="Artist", album="", duration=None, isrc=""
                )
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.detail["sourceSearch"], [
            {"sourceId": "audius", "status": "search_error", "failureCode": "rate_limited"},
            {"sourceId": "wikimedia-commons", "status": "no_candidates"},
        ])
        self.assertNotIn("private", str(caught.exception.detail))

    async def test_internal_search_exception_returns_only_sanitized_error_type(self):
        with patch.object(discovery, "registry", FakeBrokenRegistry()):
            with self.assertRaises(HTTPException) as caught:
                await discovery.discovery_search(
                    request_context=request_context("internal-error"), q="Song", title="Song",
                    artist="Artist", album="", duration=None, isrc=""
                )
        self.assertEqual(caught.exception.status_code, 502)
        self.assertEqual(caught.exception.detail["code"], "discovery_search_internal_error")
        self.assertEqual(caught.exception.detail["errorType"], "RuntimeError")
        self.assertNotIn("internal detail must not be exposed", str(caught.exception.detail))

    async def test_search_rate_limit_is_enforced_per_client(self):
        with patch.object(discovery, "MAX_SEARCHES_PER_MINUTE", 1):
            discovery._enforce_search_rate_limit("rate-test-client")
            with self.assertRaises(HTTPException) as caught:
                discovery._enforce_search_rate_limit("rate-test-client")
        self.assertEqual(caught.exception.status_code, 429)

    async def test_media_url_must_be_public_https_without_credentials_or_custom_port(self):
        for url in (
            "http://cdn.example/audio",
            "https://user:pass@cdn.example/audio",
            "https://cdn.example:8443/audio",
            "https://cdn.example/audio#fragment",
        ):
            with self.subTest(url=url), self.assertRaises(HTTPException) as caught:
                discovery._require_public_https(url)
            self.assertEqual(caught.exception.status_code, 502)

    async def test_mp3_stream_is_labeled_lossy_only_after_frame_header_verification(self):
        item = candidate()
        item.evidence.update({"integrity": "verified_lossy", "detected_codec": "mp3"})
        fake = FakeRegistry([item])
        with patch.object(discovery, "registry", fake):
            search = await discovery.discovery_search(
                request_context=request_context("mp3-test"), q="Song", title="Song", artist="Artist",
                album="", duration=None, isrc=""
            )
            with patch.object(discovery, "probe_media_url_async", new=AsyncMock(return_value={
                "integrity": "verified_lossy", "detected_codec": "mp3", "detected_container": "mp3",
                "sample_rate": 44100, "channels": 2,
            })), patch.object(discovery, "probe_media_range_async",
                              new=AsyncMock(return_value={"status": "range_supported"})):
                response = await discovery.discovery_stream(search["tracks"][0]["id"])
        self.assertEqual(response["audioQuality"], "LOSSY")
        self.assertIn("frame headers verified", response["quality"])
        self.assertEqual(response["sampleRate"], 44100)
        self.assertEqual(response["channels"], 2)
        self.assertEqual(response["durationVerification"], "duration_unverified")

    async def test_unknown_or_expired_search_token_is_rejected(self):
        with self.assertRaises(HTTPException) as caught:
            await discovery.discovery_stream("0" * 32)
        self.assertEqual(caught.exception.status_code, 404)

    async def test_unsafe_stream_url_is_rejected(self):
        class UnsafeAdapter:
            async def resolve(self, candidate):
                return {"url": "http://cdn.example/audio"}
        fake = FakeRegistry([candidate()])
        fake.adapter = UnsafeAdapter()
        with patch.object(discovery, "registry", fake):
            search = await discovery.discovery_search(
                request_context=request_context(), q="Song", title="Song", artist="Artist", album="", duration=None, isrc=""
            )
            with self.assertRaises(HTTPException) as caught:
                await discovery.discovery_stream(search["tracks"][0]["id"])
        self.assertEqual(caught.exception.status_code, 502)

    async def test_stream_fails_closed_if_fresh_media_and_range_evidence_are_insufficient(self):
        fake = FakeRegistry([candidate()])
        with patch.object(discovery, "registry", fake):
            search = await discovery.discovery_search(
                request_context=request_context(), q="Song", title="Song", artist="Artist", album="", duration=None, isrc=""
            )
            with patch.object(discovery, "probe_media_url_async", new=AsyncMock(return_value={
                "integrity": "unknown", "detected_codec": "", "detected_container": "",
            })), patch.object(discovery, "probe_media_range_async",
                              new=AsyncMock(return_value={"status": "range_ignored"})):
                with self.assertRaises(HTTPException) as caught:
                    await discovery.discovery_stream(search["tracks"][0]["id"])
        self.assertEqual(caught.exception.status_code, 502)


if __name__ == "__main__":
    unittest.main()

