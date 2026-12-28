"""Offline incident reproduction; no external source or media requests."""
import asyncio
import tempfile
import unittest
from pathlib import Path

from addon_server.audius_catalog import AudiusCatalog, now_text
from addon_server.discovery_catalog import catalog_task, lookup_catalog, search_with_catalog
from audio_engine.core import SearchRequest

QUERY = "Goldberg Variations BWV 988 01 Aria"


class NativeAdapter:
    source_id = "wikimedia-commons"
    source_name = "Wikimedia Commons"
    tier = "discovery"

    def __init__(self, *, native_title="Aria", native_file="File:" + QUERY + ".flac", fail=False):
        self.native_title = native_title
        self.native_file = native_file
        self.fail = fail
        self.search_calls = 0
        self.lookup_calls = []

    async def search(self, request):
        self.search_calls += 1
        raise ConnectionError("simulated unavailable search")

    async def lookup_public_track(self, identifier):
        self.lookup_calls.append(identifier)
        if self.fail:
            raise ValueError("simulated rights change")
        return {"id": identifier, "title": self.native_title, "artist": "Test Artist",
                "file_title": self.native_file}


class CatalogDiscoveryRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        stamp = now_text()
        with AudiusCatalog(self.root) as db:
            for source, ident in (("wikimedia-commons", "123"), ("audius", "other")):
                db.upsert(dict(source_id=source, native_id=ident, title="Aria", artist="Test Artist",
                               state="server_qualified", updated_at=stamp, server_verified_at=stamp,
                               permitted_access=True, identity="metadata_matched", integrity="verified_flac",
                               codec="flac", sample_rate=44100, bit_depth=16, channels=2))
        self.runtime = type("Runtime", (), {"root": self.root, "status": {"state": "ready"}})()

    async def run_search(self, request, adapter):
        task = asyncio.create_task(lookup_catalog(self.runtime, request))
        context = catalog_task.set(task)
        try:
            return await search_with_catalog(adapter, request)
        finally:
            catalog_task.reset(context)
            await asyncio.gather(task, return_exceptions=True)

    async def test_title_only_index_can_recover_full_native_filename_query(self):
        request = SearchRequest(QUERY, browse=True, strict_identity=True)
        with AudiusCatalog(self.root) as db:
            self.assertEqual(db.search(QUERY), [])
        adapter = NativeAdapter()
        rows = await self.run_search(request, adapter)
        self.assertEqual([row["id"] for row in rows], ["123"])
        self.assertEqual(adapter.lookup_calls, ["123"])
        self.assertEqual(adapter.search_calls, 0)
        self.assertNotIn("url", rows[0])

    async def test_wrong_work_or_movement_cannot_use_short_title_hint(self):
        for query in ("Goldberg Variations BWV 989 01 Aria", "Goldberg Variations BWV 988 02 Aria"):
            adapter = NativeAdapter()
            with self.assertRaises(ConnectionError):
                await self.run_search(SearchRequest(query, browse=True, strict_identity=True), adapter)
            self.assertEqual(adapter.lookup_calls, ["123"])
            self.assertEqual(adapter.search_calls, 1)

    async def test_changed_metadata_or_rights_rejected_without_repeat(self):
        for adapter in (NativeAdapter(native_title="Aria (Remix)"), NativeAdapter(fail=True)):
            with self.assertRaises(ConnectionError):
                await self.run_search(SearchRequest(QUERY, browse=True, strict_identity=True), adapter)
            self.assertEqual(adapter.lookup_calls, ["123"])
            self.assertEqual(adapter.search_calls, 1)

    async def test_structured_request_never_uses_movement_hint(self):
        for request in (SearchRequest(QUERY, title=QUERY, artist="Test Artist", strict_identity=True),
                        SearchRequest(QUERY, browse=True, strict_identity=True, album="Exact edition"),
                        SearchRequest(QUERY, browse=True, strict_identity=True, browse_kind="album")):
            self.assertEqual(await lookup_catalog(self.runtime, request), [])

    async def test_unready_catalog_uses_normal_search(self):
        self.runtime.status = {"state": "unavailable"}
        adapter = NativeAdapter()
        with self.assertRaises(ConnectionError):
            await self.run_search(SearchRequest(QUERY, browse=True, strict_identity=True), adapter)
        self.assertEqual(adapter.lookup_calls, [])
        self.assertEqual(adapter.search_calls, 1)

    async def test_runtime_lookup_method_also_uses_short_title_hint(self):
        def read(query):
            with AudiusCatalog(self.root) as db:
                return db.search(query)
        self.runtime.lookup = read
        rows = await lookup_catalog(self.runtime, SearchRequest(QUERY, browse=True, strict_identity=True))
        self.assertEqual([(r["source_id"], r["native_id"]) for r in rows], [("wikimedia-commons", "123")])

    async def test_cancelled_consumer_does_not_cancel_shared_catalog_task(self):
        ready = asyncio.Event()
        async def delayed():
            await ready.wait()
            return []
        shared = asyncio.create_task(delayed())
        context = catalog_task.set(shared)
        try:
            consumer = asyncio.create_task(search_with_catalog(NativeAdapter(), SearchRequest(QUERY, browse=True, strict_identity=True)))
            await asyncio.sleep(0)
            consumer.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await consumer
            self.assertFalse(shared.cancelled())
        finally:
            ready.set()
            await shared
            catalog_task.reset(context)

    async def test_real_native_adapter_revalidates_and_qualifies(self):
        outcome, calls, probes = await self.native_pipeline()
        self.assertEqual(outcome["status"], "match_found")
        self.assertEqual(outcome["selected"].track_id, "123")
        self.assertEqual(calls, ["123", "123"])
        self.assertEqual(probes, ["123"])

    async def test_license_change_after_lookup_blocks_resolution(self):
        outcome, calls, probes = await self.native_pipeline(change_license=True)
        self.assertEqual(outcome["status"], "no_verified_match")
        self.assertEqual(calls, ["123", "123"])
        self.assertEqual(probes, [])

    async def test_native_match_does_not_override_duration_mismatch(self):
        outcome, calls, probes = await self.native_pipeline(seconds=30)
        self.assertEqual(outcome["status"], "no_verified_match")
        self.assertEqual(calls, ["123", "123"])
        self.assertEqual(probes, ["123"])

    async def native_pipeline(self, *, change_license=False, seconds=180):
        # The real native adapter sees only in-memory HTTP responses. The media
        # probe receives synthetic header measurements, never media bytes.
        import httpx
        from audio_engine.core import media_qualification
        from audio_engine.registry import SourceRegistry
        from audio_engine.wikimedia import WikimediaSourceAdapter
        from test_wikimedia_adapter import Gate, fixture

        page = fixture()
        page["title"] = "File:" + QUERY + ".flac"
        metadata = page["imageinfo"][0]["extmetadata"]
        metadata["ObjectName"]["value"] = "Aria"
        calls, probes = [], []

        def handler(req):
            self.assertEqual(req.url.host, "commons.wikimedia.org")
            calls.append(req.url.params.get("pageids"))
            if change_license and len(calls) == 2:
                metadata["LicenseShortName"]["value"] = "CC BY"
            return httpx.Response(200, json={"query": {"pages": [page]}})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            native = WikimediaSourceAdapter(client, Gate())

            class CatalogAdapter:
                source_id = native.source_id
                source_name = native.source_name
                tier = native.tier

                async def search(self, request):
                    return await search_with_catalog(native, request)

                async def resolve(self, candidate):
                    return await native.resolve(candidate)

            async def probe(candidate):
                probes.append(candidate.track_id)
                evidence = {"integrity": "verified_flac", "sample_rate": 44100,
                            "bit_depth": 16, "channels": 2,
                            "total_samples": seconds * 44100,
                            "detected_codec": "flac", "stream_probe": "range_supported"}
                evidence["mediaQualification"] = media_qualification(
                    candidate, evidence, candidate.evidence.get("resolverEvidence"))
                return evidence

            registry = SourceRegistry()
            registry.register(CatalogAdapter())
            request = SearchRequest(QUERY, browse=True, strict_identity=True)
            task = asyncio.create_task(lookup_catalog(self.runtime, request))
            token = catalog_task.set(task)
            try:
                outcome = await registry.find_best_audio(request, probe)
            finally:
                catalog_task.reset(token)
                await asyncio.gather(task, return_exceptions=True)
        return outcome, calls, probes
