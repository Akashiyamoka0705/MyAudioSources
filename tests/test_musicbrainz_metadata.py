import asyncio
import unittest

import httpx

from audio_engine.core import Candidate
from audio_engine.metadata import (
    MetadataAdapterError, MetadataRecord, MusicBrainzMetadataAdapter, enrich_candidate_metadata,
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

    async def test_rate_limit_response_preserves_retry_after_without_retry(self):
        class Gate:
            async def wait_turn(self):
                pass
        calls = []
        def handler(request):
            calls.append(request)
            return httpx.Response(503, headers={"Retry-After":"120"})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = MusicBrainzMetadataAdapter(client, rate_limiter=Gate())
            with self.assertRaisesRegex(MetadataAdapterError, "musicbrainz_http_503") as caught:
                await adapter.search("Song")
            self.assertEqual(caught.exception.retry_after, 120)
            self.assertEqual(len(calls), 1)

    async def test_search_preserves_artist_credit_join_phrases(self):
        payload = {"recordings": [{
            "id": "recording-credit", "title": "Example Song", "length": 201000,
            "artist-credit": [
                {"name": "Daft Punk", "joinphrase": " feat. "},
                {"name": "Pharrell Williams", "joinphrase": " & "},
                {"name": "Nile Rodgers", "joinphrase": ""},
            ],
        }]}
        client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=payload)))
        adapter = MusicBrainzMetadataAdapter(client)
        try:
            rows = await adapter.search("Example Song")
            self.assertEqual(rows[0].artist,
                             "Daft Punk feat. Pharrell Williams & Nile Rodgers")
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

    async def test_rate_limit_is_shared_across_adapter_instances(self):
        times = []
        def handler(request):
            times.append(asyncio.get_running_loop().time())
            return httpx.Response(200, json={"recordings": []})
        client_one = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        client_two = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter_one = MusicBrainzMetadataAdapter(client_one)
        adapter_two = MusicBrainzMetadataAdapter(client_two)
        try:
            await asyncio.gather(adapter_one.search("one"), adapter_two.search("two"))
            self.assertEqual(len(times), 2)
            self.assertGreaterEqual(max(times) - min(times), 0.9)
        finally:
            await client_one.aclose()
            await client_two.aclose()


    async def test_candidate_enrichment_accepts_exact_isrc_without_changing_stream(self):
        from audio_engine.core import Candidate
        candidate = Candidate("audius", "Audius", "discovery", "track-1", "Example Song",
                              "Example Artist", duration_seconds=201, isrc="USAAA2400001",
                              stream_url="https://media.example/audio.mp3")
        record = MetadataRecord("musicbrainz", "mb-1", "Example Song", "Example Artist",
                                duration_seconds=201, isrcs=("USAAA2400001",))
        evidence = enrich_candidate_metadata(candidate, [record])
        self.assertEqual(evidence["metadata_status"], "corroborated")
        self.assertEqual(evidence["metadata_match_type"], "isrc_exact")
        self.assertEqual(candidate.stream_url, "https://media.example/audio.mp3")

    async def test_candidate_enrichment_flags_conflicting_isrc(self):
        from audio_engine.core import Candidate
        candidate = Candidate("audius", "Audius", "discovery", "track-1", "Example Song",
                              "Example Artist", duration_seconds=201, isrc="USAAA2400001")
        record = MetadataRecord("musicbrainz", "mb-2", "Example Song", "Example Artist",
                                duration_seconds=201, isrcs=("USBBB2400002",))
        evidence = enrich_candidate_metadata(candidate, [record])
        self.assertEqual(evidence["metadata_status"], "conflict")
        self.assertEqual(evidence["metadata_conflict"], "isrc_mismatch")

    async def test_candidate_enrichment_requires_close_title_artist_and_duration(self):
        from audio_engine.core import Candidate
        candidate = Candidate("audius", "Audius", "discovery", "track-1", "Example Song",
                              "Example Artist", duration_seconds=201)
        good = MetadataRecord("musicbrainz", "mb-good", "Example Song", "Example Artist",
                              duration_seconds=204)
        wrong_duration = MetadataRecord("musicbrainz", "mb-bad", "Example Song", "Example Artist",
                                         duration_seconds=230)
        evidence = enrich_candidate_metadata(candidate, [wrong_duration, good])
        self.assertEqual(evidence["metadata_status"], "corroborated")
        self.assertEqual(evidence["metadata_record_id"], "mb-good")



    async def test_candidate_enrichment_does_not_merge_live_and_studio_versions(self):
        from audio_engine.core import Candidate
        candidate = Candidate("audius", "Audius", "discovery", "track-1", "Example Song (Live)",
                              "Example Artist", duration_seconds=201)
        record = MetadataRecord("musicbrainz", "mb-studio", "Example Song", "Example Artist",
                                duration_seconds=201)
        evidence = enrich_candidate_metadata(candidate, [record])
        self.assertEqual(evidence["metadata_status"], "no_match")

    async def test_find_best_audio_uses_metadata_conflict_as_identity_gate(self):
        from audio_engine.core import SearchRequest, find_best_audio

        class Source:
            source_id = "test-source"
            source_name = "Test Source"
            tier = "discovery"
            async def search(self, request):
                return [{"id": "t1", "title": "Example Song", "artist": "Example Artist",
                         "duration": 201, "isrc": "USAAA2400001"}]
            async def resolve(self, candidate):
                return {"url": "https://media.example/audio.mp3"}

        class Metadata:
            source_id = "musicbrainz"
            async def lookup_isrc(self, isrc, limit=10):
                return [MetadataRecord("musicbrainz", "mb-conflict", "Completely Different",
                                       "Unrelated Artist", duration_seconds=201,
                                       isrcs=(isrc,))]

        result = await find_best_audio(
            SearchRequest("Example Song", title="Example Song", artist="Example Artist",
                          duration_seconds=201, isrc="USAAA2400001"),
            [Source()], [], [], probe_candidate=lambda candidate: asyncio.sleep(
                0, result={"stream_probe": "range_supported"}), metadata_enricher=Metadata()
        )
        self.assertEqual(result["status"], "no_verified_match")

    async def test_metadata_enrichment_failure_does_not_break_source_search(self):
        from audio_engine.core import SearchRequest, find_best_audio

        class Source:
            source_id = "test-source"
            source_name = "Test Source"
            tier = "discovery"
            async def search(self, request):
                return [{"id": "t1", "title": "Example Song", "artist": "Example Artist",
                         "duration": 201}]
            async def resolve(self, candidate):
                return {"url": "https://media.example/audio.mp3"}

        class Metadata:
            source_id = "musicbrainz"
            async def search(self, query, limit=10):
                raise RuntimeError("temporarily unavailable")

        result = await find_best_audio(
            SearchRequest("Example Song", title="Example Song", artist="Example Artist",
                          duration_seconds=201),
            [Source()], [], [], probe_candidate=lambda candidate: asyncio.sleep(
                0, result={"stream_probe": "range_supported"}), metadata_enricher=Metadata()
        )
        self.assertEqual(result["status"], "match_found")
        self.assertEqual(result["selected"].evidence["metadata_enrichment"]["metadata_status"],
                         "unavailable")


    async def test_metadata_budget_targets_top_ranked_candidates_not_provider_order(self):
        from audio_engine.core import SearchRequest, find_best_audio
        metadata_queries = []

        class Source:
            source_id = "test-source"
            source_name = "Test Source"
            tier = "discovery"
            async def search(self, request):
                rows = [{"id": f"lower-{i}", "title": "Example Song",
                         "artist": f"Example Artist Version {i}", "duration": 201}
                        for i in range(5)]
                rows.append({"id": "best", "title": "Example Song",
                             "artist": "Example Artist", "duration": 201})
                return rows
            async def resolve(self, candidate):
                return {"url": "https://media.example/audio.mp3"}

        class Metadata:
            source_id = "musicbrainz"
            async def search(self, query, limit=10):
                metadata_queries.append(query)
                return []

        result = await find_best_audio(
            SearchRequest("Example Song", title="Example Song", artist="Example Artist",
                          duration_seconds=201),
            [Source()], [], [], probe_candidate=lambda candidate: asyncio.sleep(
                0, result={"stream_probe": "range_supported"}), metadata_enricher=Metadata()
        )
        self.assertEqual(result["status"], "match_found")
        self.assertTrue(any('artist:"Example Artist"' in query for query in metadata_queries))
        self.assertLessEqual(len(metadata_queries), 5)
        self.assertEqual(result["selected"].track_id, "best")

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

    async def test_search_maps_release_and_release_group_identity(self):
        payload = {"recordings": [{
            "id": "recording-123", "title": "Example Song", "length": 201000,
            "artist-credit": [{"name": "Example Artist"}],
            "releases": [{
                "id": "release-456", "title": "Example Album (Deluxe)",
                "date": "2024-01-02", "country": "US", "status": "Official",
                "release-group": {"id": "group-789"},
                "media": [{"format": "CD"}, {"format": "Digital Media"}],
            }],
        }]}
        client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=payload)))
        adapter = MusicBrainzMetadataAdapter(client)
        try:
            rows = await adapter.search("recording:Example")
            release = rows[0].releases[0]
            self.assertEqual(release.release_id, "release-456")
            self.assertEqual(release.release_group_id, "group-789")
            self.assertEqual(release.country, "US")
            self.assertEqual(release.media_formats, ("CD", "Digital Media"))
        finally:
            await client.aclose()

    async def test_metadata_cache_reuses_normalized_queries(self):
        from audio_engine.metadata import CachedMetadataEnricher
        class Adapter:
            source_id = "musicbrainz"
            def __init__(self):
                self.calls = 0
            async def search(self, query, *, limit=10):
                self.calls += 1
                return [MetadataRecord("musicbrainz", "mb-1", "Example Song")]
        adapter = Adapter()
        cached = CachedMetadataEnricher(adapter, positive_ttl=60)
        first = await cached.search('recording:"Example Song"')
        second = await cached.search('  RECORDING:"EXAMPLE SONG"  ')
        self.assertEqual(first, second)
        self.assertEqual(adapter.calls, 1)

    async def test_metadata_cache_keeps_lookup_types_separate(self):
        from audio_engine.metadata import CachedMetadataEnricher
        class Adapter:
            source_id = "musicbrainz"
            def __init__(self):
                self.calls = []
            async def search(self, query, *, limit=10):
                self.calls.append(("search", query))
                return []
            async def lookup_isrc(self, isrc, *, limit=10):
                self.calls.append(("isrc", isrc))
                return []
        adapter = Adapter()
        cached = CachedMetadataEnricher(adapter)
        await cached.search("USAAA2400001")
        await cached.lookup_isrc("USAAA2400001")
        await cached.lookup_isrc("USAAA2400001")
        self.assertEqual([call[0] for call in adapter.calls], ["search", "isrc"])

    async def test_candidate_enrichment_records_exact_release_edition_match(self):
        from audio_engine.core import Candidate
        from audio_engine.metadata import MetadataRelease
        candidate = Candidate("audius", "Audius", "discovery", "track-1",
                              "Example Song", "Example Artist",
                              album="Example Album (Deluxe)", duration_seconds=201,
                              isrc="USAAA2400001")
        record = MetadataRecord(
            "musicbrainz", "mb-1", "Example Song", "Example Artist",
            duration_seconds=201, isrcs=("USAAA2400001",),
            releases=(MetadataRelease("release-1", "Example Album (Deluxe)",
                                      release_group_id="group-1"),),
        )
        evidence = enrich_candidate_metadata(candidate, [record])
        self.assertEqual(evidence["metadata_status"], "corroborated")
        self.assertTrue(evidence["metadata_release_match"])
        self.assertEqual(evidence["metadata_matching_release_ids"], ["release-1"])
        self.assertEqual(evidence["metadata_matching_release_group_ids"], ["group-1"])

    async def test_metadata_cache_coalesces_concurrent_identical_lookups(self):
        from audio_engine.metadata import CachedMetadataEnricher
        class Adapter:
            source_id = "musicbrainz"
            def __init__(self):
                self.calls = 0
            async def search(self, query, *, limit=10):
                self.calls += 1
                await asyncio.sleep(0.02)
                return [MetadataRecord("musicbrainz", "mb-1", "Example Song")]
        adapter = Adapter()
        cached = CachedMetadataEnricher(adapter)
        results = await asyncio.gather(*[
            cached.search('recording:"Example Song"') for _ in range(8)
        ])
        self.assertEqual(adapter.calls, 1)
        self.assertTrue(all(result == results[0] for result in results))

    async def test_release_mismatch_is_reported_but_not_treated_as_recording_conflict(self):
        from audio_engine.core import Candidate
        from audio_engine.metadata import MetadataRelease
        candidate = Candidate("source", "Source", "discovery", "track-1",
                              "Example Song", "Example Artist",
                              album="Different Compilation", duration_seconds=201,
                              isrc="USAAA2400001")
        record = MetadataRecord(
            "musicbrainz", "mb-1", "Example Song", "Example Artist",
            duration_seconds=201, isrcs=("USAAA2400001",),
            releases=(MetadataRelease("release-1", "Original Album",
                                      date="2020", country="GB",
                                      release_group_id="group-1",
                                      media_formats=("CD",)),),
        )
        evidence = enrich_candidate_metadata(candidate, [record])
        self.assertEqual(evidence["metadata_status"], "corroborated")
        self.assertEqual(evidence["metadata_release_match_status"],
                         "not_listed_by_metadata_source")
        self.assertEqual(evidence["metadata_matching_release_details"], [])

    async def test_release_data_absence_is_not_reported_as_release_mismatch(self):
        from audio_engine.core import Candidate
        candidate = Candidate("source", "Source", "discovery", "track-1",
                              "Example Song", "Example Artist",
                              album="Example Album", duration_seconds=201,
                              isrc="USAAA2400001")
        record = MetadataRecord("musicbrainz", "mb-1", "Example Song", "Example Artist",
                                duration_seconds=201, isrcs=("USAAA2400001",))
        evidence = enrich_candidate_metadata(candidate, [record])
        self.assertEqual(evidence["metadata_release_match_status"],
                         "release_data_unavailable")

    async def test_distributed_gate_retries_using_atomic_shared_reservation(self):
        from audio_engine.metadata import DistributedMusicBrainzRequestGate
        class FakeRedis:
            def __init__(self):
                self.calls = 0
            async def eval(self, script, numkeys, key, interval_ms):
                self.calls += 1
                return 0 if self.calls == 1 else 0
        redis = FakeRedis()
        gate = DistributedMusicBrainzRequestGate(redis)
        await gate.wait_turn()
        self.assertEqual(redis.calls, 1)

    async def test_distributed_gate_fails_closed_when_redis_unavailable(self):
        from audio_engine.metadata import DistributedMusicBrainzRequestGate
        class BrokenRedis:
            async def eval(self, *args):
                raise OSError("redis unavailable")
        gate = DistributedMusicBrainzRequestGate(BrokenRedis())
        with self.assertRaisesRegex(MetadataAdapterError,
                                    "musicbrainz_shared_rate_limiter_unavailable"):
            await gate.wait_turn()

    async def test_musicbrainz_adapter_uses_injected_distributed_gate_before_request(self):
        calls = []
        class Gate:
            async def wait_turn(self):
                calls.append("gate")
        def handler(request):
            calls.append("http")
            return httpx.Response(200, json={"recordings": []})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = MusicBrainzMetadataAdapter(client, rate_limiter=Gate())
        try:
            await adapter.search("test")
            self.assertEqual(calls, ["gate", "http"])
        finally:
            await client.aclose()

    async def test_distributed_gate_coordinates_separate_workers(self):
        from audio_engine.metadata import DistributedMusicBrainzRequestGate
        class SharedRedis:
            def __init__(self):
                self.next_at = 0.0
                self.lock = asyncio.Lock()
                self.reservations = []
            async def eval(self, script, numkeys, key, interval_ms):
                async with self.lock:
                    # Match Redis TIME/Lua integer millisecond arithmetic.
                    now = int(asyncio.get_running_loop().time() * 1000)
                    if self.next_at > now:
                        return self.next_at - now
                    self.reservations.append(now)
                    self.next_at = now + interval_ms
                    return 0
        shared = SharedRedis()
        worker_a = DistributedMusicBrainzRequestGate(shared)
        worker_b = DistributedMusicBrainzRequestGate(shared)
        await asyncio.gather(worker_a.wait_turn(), worker_b.wait_turn())
        self.assertEqual(len(shared.reservations), 2)
        self.assertGreaterEqual(shared.reservations[1] - shared.reservations[0], 1000)


    async def test_candidate_enrichment_marks_equally_strong_recordings_ambiguous(self):
        from audio_engine.metadata import MetadataRecord, enrich_candidate_metadata
        candidate = Candidate("test", "Test", "discovery", "track-1",
                              "Example Song", "Example Artist",
                              duration_seconds=201)
        records = [
            MetadataRecord("musicbrainz", "recording-a", "Example Song",
                           "Example Artist", duration_seconds=201),
            MetadataRecord("musicbrainz", "recording-b", "Example Song",
                           "Example Artist", duration_seconds=201),
        ]
        evidence = enrich_candidate_metadata(candidate, records)
        self.assertEqual(evidence["metadata_status"], "ambiguous")
        self.assertEqual(evidence["metadata_ambiguity"],
                         "multiple_equally_strong_recordings")
        self.assertEqual(evidence["metadata_candidate_record_ids"],
                         ["recording-a", "recording-b"])
        self.assertNotIn("metadata_record_id", evidence)

    async def test_candidate_enrichment_accepts_single_unambiguous_recording(self):
        from audio_engine.metadata import MetadataRecord, enrich_candidate_metadata
        candidate = Candidate("test", "Test", "discovery", "track-1",
                              "Example Song", "Example Artist",
                              duration_seconds=201)
        record = MetadataRecord("musicbrainz", "recording-a", "Example Song",
                                "Example Artist", duration_seconds=201)
        evidence = enrich_candidate_metadata(candidate, [record])
        self.assertEqual(evidence["metadata_status"], "corroborated")
        self.assertEqual(evidence["metadata_record_id"], "recording-a")

    async def test_ambiguous_metadata_identity_is_an_eligibility_gate(self):
        from audio_engine.core import SearchRequest, find_best_audio

        class Source:
            source_id = "test-source"
            source_name = "Test Source"
            tier = "discovery"
            async def search(self, request):
                return [{"id": "t1", "title": "Example Song", "artist": "Example Artist",
                         "duration": 201}]
            async def resolve(self, candidate):
                return {"url": "https://media.example/audio.mp3"}

        class Metadata:
            source_id = "musicbrainz"
            async def search(self, query, limit=10):
                return [
                    MetadataRecord("musicbrainz", "recording-a", "Example Song",
                                   "Example Artist", duration_seconds=201),
                    MetadataRecord("musicbrainz", "recording-b", "Example Song",
                                   "Example Artist", duration_seconds=201),
                ]

        result = await find_best_audio(
            SearchRequest("Example Song", title="Example Song", artist="Example Artist",
                          duration_seconds=201),
            [Source()], [], [],
            probe_candidate=lambda candidate: asyncio.sleep(
                0, result={"integrity": "verified_lossy", "stream_probe": "range_supported"}),
            metadata_enricher=Metadata(),
        )
        self.assertEqual(result["status"], "no_verified_match")
        diagnostic = result["sourceDiagnostics"][0]
        self.assertEqual(diagnostic["eligibleCount"], 0)
        self.assertEqual(diagnostic["rejectedReasons"]["metadata_ambiguous"], 1)


    async def test_cover_with_same_title_is_not_mistaken_for_original_recording(self):
        candidate = Candidate("source", "Source", "discovery", "track-1",
                              "Example Song", "Original Artist", duration_seconds=201)
        cover = MetadataRecord("musicbrainz", "cover-recording", "Example Song",
                               "Different Cover Artist", duration_seconds=201)
        evidence = enrich_candidate_metadata(candidate, [cover])
        self.assertEqual(evidence["metadata_status"], "no_match")
        self.assertEqual(evidence["metadata_no_match_reason"], "artist_credit_mismatch")
        self.assertNotIn("metadata_record_id", evidence)

    async def test_remake_or_cover_metadata_with_same_artist_but_different_duration_is_not_merged(self):
        candidate = Candidate("source", "Source", "discovery", "track-1",
                              "Example Song", "Example Artist", duration_seconds=201)
        alternate = MetadataRecord("musicbrainz", "alternate-recording", "Example Song",
                                   "Example Artist", duration_seconds=245)
        evidence = enrich_candidate_metadata(candidate, [alternate])
        self.assertEqual(evidence["metadata_status"], "no_match")
        self.assertEqual(evidence["metadata_no_match_reason"], "recording_duration_mismatch")

if __name__ == "__main__":
    unittest.main()

