import asyncio
import unittest
from audio_engine.core import SearchRequest
from audio_engine.registry import SourceRegistry

class FakeAdapter:
    def __init__(self, source_id, tier, rows=()):
        self.source_id = source_id
        self.source_name = source_id.title()
        self.tier = tier
        self.rows = list(rows)
        self.search_calls = 0
    async def search(self, request):
        self.search_calls += 1
        return self.rows
    async def resolve(self, candidate):
        return {"url": "https://cdn.example/audio"}

class RegistryRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_curated_only_runs_when_discovery_has_no_verified_match(self):
        discovery = FakeAdapter("broad", "discovery", [
            {"id": "d1", "title": "Song", "artist": "Artist"}
        ])
        curated = FakeAdapter("curated", "curated", [
            {"id": "c1", "title": "Song", "artist": "Artist"}
        ])
        last = FakeAdapter("last", "last_resort", [
            {"id": "l1", "title": "Song", "artist": "Artist"}
        ])
        registry = SourceRegistry()
        for adapter in (discovery, curated, last): registry.register(adapter)
        async def probe(candidate):
            if candidate.source_id == "curated":
                return {"integrity": "verified_flac", "stream_probe": "range_supported"}
            return {"stream_probe": "unverified"}
        result = await registry.find_best_audio(SearchRequest("Song", title="Song", artist="Artist"), probe)
        self.assertEqual(result["stage"], "curated")
        self.assertEqual(result["discoveryReport"]["pipelineStatus"], "completed_with_qualified_sources")
        self.assertEqual(result["discoveryReport"]["selectedSourceId"], "curated")
        self.assertNotIn("https://cdn.example/audio", str(result["discoveryReport"]))
        self.assertEqual(discovery.search_calls, 1)
        self.assertEqual(curated.search_calls, 1)
        self.assertEqual(last.search_calls, 0)

    async def test_deadline_retains_completed_qualified_adapter(self):
        fast = FakeAdapter("fast", "discovery", [
            {"id":"d1","title":"Song","artist":"Artist"}
        ])
        slow = FakeAdapter("slow", "discovery")
        async def delayed(request):
            await asyncio.sleep(10)
        slow.search = delayed
        registry = SourceRegistry()
        registry.register(fast)
        registry.register(slow)
        async def probe(_):
            return {"integrity":"verified_flac","stream_probe":"range_supported"}
        result = await registry.find_best_audio(
            SearchRequest("Song",title="Song",artist="Artist"), probe,
            deadline=asyncio.get_running_loop().time()+0.04)
        self.assertEqual(result["selected"].source_id,"fast")
        diagnostics = {row["sourceId"]:row for row in result["sourceDiagnostics"]}
        self.assertEqual(diagnostics["slow"]["failureCode"],"timeout")
        self.assertEqual(diagnostics["fast"]["status"],"matched")

    async def test_early_accept_returns_without_waiting_for_slow_source(self):
        fast=FakeAdapter("fast","discovery",[{"id":"d1","title":"Song","artist":"Artist"}])
        slow=FakeAdapter("slow","discovery")
        async def delayed(request):
            await asyncio.sleep(10)
        slow.search=delayed
        registry=SourceRegistry()
        registry.register(fast)
        registry.register(slow)
        async def probe(_):
            return {"integrity":"verified_flac","stream_probe":"range_supported"}
        outcome=await asyncio.wait_for(registry.find_best_audio(
            SearchRequest("Song",title="Song",artist="Artist"),probe,
            deadline=asyncio.get_running_loop().time()+5,
            early_accept=lambda candidate: candidate.evidence.get("integrity")=="verified_flac"),1)
        self.assertEqual(outcome["selected"].source_id,"fast")

    async def test_early_accept_does_not_stop_for_wrong_quality(self):
        low=FakeAdapter("low","discovery",[{"id":"d1","title":"Song","artist":"Artist"}])
        high=FakeAdapter("high","discovery",[{"id":"d2","title":"Song","artist":"Artist"}])
        async def probe(candidate):
            if candidate.source_id=="high":
                await asyncio.sleep(0.25)
            return {"integrity":"verified_flac","stream_probe":"range_supported",
                    "sample_rate":96000 if candidate.source_id=="high" else 44100}
        registry=SourceRegistry()
        registry.register(low)
        registry.register(high)
        outcome=await registry.find_best_audio(SearchRequest("Song",title="Song",artist="Artist"),probe,
            deadline=asyncio.get_running_loop().time()+1,
            early_accept=lambda candidate: candidate.evidence.get("sample_rate",0)>=96000)
        self.assertEqual({c.source_id for c in [outcome["selected"]]+outcome["alternatives"]},{"low","high"})

    async def test_discovery_success_prevents_curated_and_last_resort_search(self):
        discovery = FakeAdapter("broad", "discovery", [
            {"id": "d1", "title": "Song", "artist": "Artist"}
        ])
        curated = FakeAdapter("curated", "curated")
        last = FakeAdapter("last", "last_resort")
        registry = SourceRegistry()
        for adapter in (discovery, curated, last): registry.register(adapter)
        async def probe(_candidate):
            return {"integrity": "verified_flac", "stream_probe": "range_supported"}
        result = await registry.find_best_audio(SearchRequest("Song", title="Song", artist="Artist"), probe)
        self.assertEqual(result["stage"], "discovery")
        self.assertEqual(result["discoveryReport"]["selectedSourceId"], "broad")
        self.assertEqual(result["discoveryReport"]["sourceTiers"]["curated"]["attemptedSources"], 0)
        self.assertEqual(result["discoveryReport"]["sourceTiers"]["last_resort"]["configuredSources"], 1)
        self.assertEqual(result["discoveryReport"]["sourceTiers"]["last_resort"]["attemptedSources"], 0)
        self.assertEqual(curated.search_calls, 0)
        self.assertEqual(last.search_calls, 0)

if __name__ == "__main__": unittest.main()
