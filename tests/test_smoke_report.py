import unittest
from unittest.mock import AsyncMock, patch

from audio_engine.core import Candidate
from scripts.smoke_report import run_smoke_report


class FakeSmokeAdapter:
    source_id = "fake"
    source_name = "Fake"
    tier = "discovery"

    def __init__(self, rows=None, search_error=False, resolve_error=False):
        self.rows = rows or []
        self.search_error = search_error
        self.resolve_error = resolve_error

    async def search(self, request):
        if self.search_error:
            raise RuntimeError("secret query endpoint")
        return self.rows

    async def resolve(self, candidate):
        if self.resolve_error:
            raise TimeoutError("signed stream URL must not leak")
        return {"url": "https://cdn.example/private?token=secret", "codec": "mp3",
                "evidence": {"access_class": "public_only"}}


class SmokeReportTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_error_is_structured_and_sanitized(self):
        report, code = await run_smoke_report(FakeSmokeAdapter(search_error=True), "Song", "fake")
        self.assertEqual(code, 2)
        self.assertEqual(report["status"], "search_error")
        self.assertNotIn("secret query endpoint", str(report))

    async def test_resolve_error_is_distinguished(self):
        adapter = FakeSmokeAdapter(rows=[{"id": "1", "title": "Song", "artist": "Artist"}],
                                   resolve_error=True)
        report, code = await run_smoke_report(adapter, "Song", "fake")
        self.assertEqual(code, 2)
        self.assertEqual(report["results"][0]["failure_stage"], "resolve")
        self.assertEqual(report["resolve_failures"], 1)
        self.assertNotIn("signed stream URL", str(report))

    async def test_probe_report_omits_stream_url_and_records_seek_evidence(self):
        adapter = FakeSmokeAdapter(rows=[{"id": "1", "title": "Song", "artist": "Artist"}])
        with patch("scripts.smoke_report.probe_media_url_async", new=AsyncMock(return_value={
            "integrity": "verified_lossy", "bytes_inspected": 65536,
            "stream_probe": "range_supported", "http_status": 206,
        })), patch("scripts.smoke_report.probe_media_range_async", new=AsyncMock(return_value={
            "status": "range_supported", "http_status": 206, "range_start": 1048576,
            "range_end": 1064959, "bytes_inspected": 16384, "total_bytes": 9000000,
        })):
            report, code = await run_smoke_report(adapter, "Song", "fake")
        self.assertEqual(code, 0)
        self.assertEqual(report["schema_version"], 3)
        self.assertEqual(report["results"][0]["probe"]["bytes_inspected"], 65536)
        self.assertEqual(report["seek_supported_count"], 1)
        self.assertEqual(report["results"][0]["seek_probe"]["range_start"], 1048576)
        self.assertNotIn("cdn.example", str(report))
        self.assertNotIn("token=secret", str(report))

    async def test_seek_probe_failure_does_not_erase_successful_stream_probe(self):
        adapter = FakeSmokeAdapter(rows=[{"id": "1", "title": "Song", "artist": "Artist"}])
        with patch("scripts.smoke_report.probe_media_url_async", new=AsyncMock(return_value={
            "integrity": "valid_media_container", "bytes_inspected": 65536,
            "stream_probe": "range_supported", "http_status": 206,
        })), patch("scripts.smoke_report.probe_media_range_async", new=AsyncMock(
            side_effect=TimeoutError("private signed URL"))):
            report, code = await run_smoke_report(adapter, "Song", "fake")
        self.assertEqual(code, 0)
        self.assertTrue(report["results"][0]["stream_reachable"])
        self.assertEqual(report["seek_probe_failures"], 1)
        self.assertEqual(report["results"][0]["seek_probe"]["status"], "probe_error")
        self.assertNotIn("private signed URL", str(report))


if __name__ == "__main__":
    unittest.main()


class SmokeReportIdentityGateTests(unittest.IsolatedAsyncioTestCase):
    class IdentityAdapter:
        source_id = "fake"
        source_name = "Fake"
        tier = "discovery"

        def __init__(self, title="Example Song", artist="Example Artist"):
            self.title = title
            self.artist = artist

        async def search(self, request):
            return [{"id": "track-1", "title": self.title, "artist": self.artist}]

        async def resolve(self, candidate):
            return {"url": "https://cdn.example/audio", "codec": "mp3"}

    async def _run(self, adapter, **kwargs):
        with patch("scripts.smoke_report.probe_media_url_async", new=AsyncMock(return_value={
            "integrity": "valid_media_container", "detected_codec": "mp3",
            "detected_container": "mpeg_audio", "bytes_inspected": 1024,
            "stream_probe": "prefix_valid", "http_status": 206,
            "content_type": "audio/mpeg", "sample_rate": 44100,
            "channels": 2, "bit_depth": None,
        })), patch("scripts.smoke_report.probe_media_range_async", new=AsyncMock(return_value={
            "status": "range_supported", "http_status": 206,
            "range_start": 1048576, "bytes_inspected": 16384,
        })):
            return await run_smoke_report(adapter, "Example Song", "fake", **kwargs)

    async def test_without_explicit_title_and_artist_is_transport_only(self):
        report, code = await self._run(self.IdentityAdapter())
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "transport_only_identity_unverified")
        self.assertFalse(report["identity_evaluated"])
        self.assertEqual(report["results"][0]["identity"]["status"], "not_evaluated")

    async def test_matching_title_and_artist_qualify_identity_separately(self):
        report, code = await self._run(
            self.IdentityAdapter(), title="Example Song", artist="Example Artist"
        )
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "identity_and_transport_qualified")
        self.assertEqual(report["identity_qualified_count"], 1)
        self.assertEqual(report["results"][0]["identity"]["status"], "qualified")
        self.assertEqual(report["results"][0]["seek_probe"]["status"], "range_supported")

    async def test_version_mismatch_cannot_qualify_identity(self):
        report, code = await self._run(
            self.IdentityAdapter(title="Example Song - Live"),
            title="Example Song", artist="Example Artist"
        )
        self.assertEqual(code, 0)  # Transport worked; the recording identity did not.
        self.assertEqual(report["status"], "transport_only_identity_unverified")
        self.assertEqual(report["identity_qualified_count"], 0)
        self.assertEqual(report["identity_rejected_count"], 1)
        self.assertEqual(report["results"][0]["identity"]["reason"], "version_mismatch")
