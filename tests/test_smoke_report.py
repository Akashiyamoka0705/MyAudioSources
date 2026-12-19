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

    async def test_probe_report_omits_stream_url_and_records_bounded_evidence(self):
        adapter = FakeSmokeAdapter(rows=[{"id": "1", "title": "Song", "artist": "Artist"}])
        with patch("scripts.smoke_report.probe_media_url_async", new=AsyncMock(return_value={
            "integrity": "verified_lossy", "bytes_inspected": 65536,
            "stream_probe": "range_supported", "http_status": 206,
        })):
            report, code = await run_smoke_report(adapter, "Song", "fake")
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "probe_complete")
        self.assertEqual(report["results"][0]["probe"]["bytes_inspected"], 65536)
        self.assertNotIn("cdn.example", str(report))
        self.assertNotIn("token=secret", str(report))


if __name__ == "__main__":
    unittest.main()
