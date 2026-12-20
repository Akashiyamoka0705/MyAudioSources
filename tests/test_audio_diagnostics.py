import unittest

from audio_engine.core import SearchRequest, find_best_audio


class FakeAdapter:
    def __init__(self, source_id, tier="discovery", rows=None, search_error=False, resolve_error=False):
        self.source_id = source_id
        self.source_name = source_id.title()
        self.tier = tier
        self.rows = rows or []
        self.search_error = search_error
        self.resolve_error = resolve_error

    async def search(self, request):
        if self.search_error:
            raise RuntimeError("private upstream detail")
        return self.rows

    async def resolve(self, candidate):
        if self.resolve_error:
            raise TimeoutError("private resolver detail")
        return {"url": "https://cdn.example/audio"}

class AudioDiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_failure_is_reported_without_exception_message(self):
        result = await find_best_audio(
            SearchRequest("Song", title="Song", artist="Artist"),
            [FakeAdapter("broken", search_error=True)], [], [],
        )
        diag = result["sourceDiagnostics"][0]
        self.assertEqual(diag["status"], "search_error")
        self.assertEqual(diag["failureType"], "RuntimeError")
        self.assertNotIn("private upstream detail", str(result))

    async def test_resolution_failure_is_distinguished_from_probe_failure(self):
        adapter = FakeAdapter("resolver", rows=[{"id": "1", "title": "Song", "artist": "Artist"}],
                              resolve_error=True)
        result = await find_best_audio(
            SearchRequest("Song", title="Song", artist="Artist"), [adapter], [], [],
        )
        diag = result["sourceDiagnostics"][0]
        self.assertEqual(diag["resolveFailures"], 1)
        self.assertEqual(diag["probeCount"], 0)
        self.assertEqual(diag["rejectedReasons"]["no_stream_url"], 1)
        self.assertNotIn("media_unverified", diag["rejectedReasons"])

    async def test_probe_failure_is_distinguished_and_candidate_is_rejected(self):
        adapter = FakeAdapter("probe", rows=[{"id": "1", "title": "Song", "artist": "Artist"}])

        async def failed_probe(candidate):
            raise OSError("private network detail")

        result = await find_best_audio(
            SearchRequest("Song", title="Song", artist="Artist"), [adapter], [], [],
            probe_candidate=failed_probe,
        )
        diag = result["sourceDiagnostics"][0]
        self.assertEqual(diag["resolvedCount"], 1)
        self.assertEqual(diag["probeFailures"], 1)
        self.assertEqual(diag["rejectedReasons"]["media_unverified"], 1)
        self.assertNotIn("private network detail", str(result))

    async def test_successful_probe_records_match_and_counts(self):
        adapter = FakeAdapter("healthy", rows=[{"id": "1", "title": "Song", "artist": "Artist"}])

        async def good_probe(candidate):
            return {"integrity": "verified_lossy", "stream_probe": "range_supported"}

        result = await find_best_audio(
            SearchRequest("Song", title="Song", artist="Artist"), [adapter], [], [],
            probe_candidate=good_probe,
        )
        diag = result["sourceDiagnostics"][0]
        self.assertEqual(result["status"], "match_found")
        self.assertEqual(diag["status"], "matched")
        self.assertEqual(diag["searchCount"], 1)
        self.assertEqual(diag["candidateCount"], 1)
        self.assertEqual(diag["resolvedCount"], 1)
        self.assertEqual(diag["probeCount"], 1)
        self.assertEqual(diag["eligibleCount"], 1)
        self.assertEqual(diag["rejectedCount"], 0)

    async def test_diagnostics_cover_fallback_stages_in_search_order(self):
        discovery = FakeAdapter("discovery", rows=[])
        curated = FakeAdapter("curated", tier="curated",
                              rows=[{"id": "2", "title": "Song", "artist": "Artist"}])

        async def good_probe(candidate):
            return {"integrity": "verified_lossy", "stream_probe": "range_supported"}

        result = await find_best_audio(
            SearchRequest("Song", title="Song", artist="Artist"),
            [discovery], [curated], [], probe_candidate=good_probe,
        )
        self.assertEqual(result["stage"], "curated")
        self.assertEqual([d["sourceId"] for d in result["sourceDiagnostics"]],
                         ["discovery", "curated"])


if __name__ == "__main__":
    unittest.main()
