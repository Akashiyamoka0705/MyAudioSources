import unittest
from unittest.mock import AsyncMock,patch
from types import SimpleNamespace

from fastapi import HTTPException
from audio_engine.core import Candidate,SearchRequest
from addon_server.unified import Unified,ORDER
from addon_server import discovery

def req(**kwargs):
    return SearchRequest("Track Artist",title="Track",artist="Artist",strict_identity=True,**kwargs)

def item():
    c=Candidate("audius","Audius","discovery","native","Track","Artist","",180)
    c.evidence.update(stream_probe="range_supported",integrity="verified_flac",sample_rate=96000,bit_depth=24)
    return c

def known_row(provider="serein",instance="primary",title="Track",**kwargs):
    return dict(id=f"{provider}.{instance}.native",title=title,artist="Artist",duration=180,**kwargs)

def context():
    return SimpleNamespace(client=SimpleNamespace(host="test-unified"))

def config():
    return [SimpleNamespace(provider=p,instance=i) for p,i in ORDER]

class UnifiedTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.known=AsyncMock()
        self.resolver=AsyncMock()
        self.verifier=AsyncMock(return_value={"status":"unverified","reason":"test"})
        self.service=Unified(self.known,self.resolver,config,media_verifier=self.verifier)
        self.rate=patch.object(discovery,"_enforce_search_rate_limit")
        self.rate.start()
        self.addCleanup(self.rate.stop)

    async def test_discovery_wins_without_spending_provider_searches(self):
        with patch.object(discovery,"discovery_search",AsyncMock(return_value={"tracks":[known_row(audioQuality="LOSSLESS")]})), \
             patch.object(discovery,"_get_cached_candidate",return_value=item()):
            result=await self.service.search(context(),req(),"lossless","")
        self.assertEqual(result["tracks"][0]["sourceTier"],"discovery")
        self.assertEqual(len(result["tracks"][0]["id"]),32)
        self.known.assert_not_awaited()

    async def test_lossy_discovery_does_not_block_lossless_fallback(self):
        self.known.return_value={"tracks":[known_row()]}
        with patch.object(discovery,"discovery_search",AsyncMock(return_value={"tracks":[known_row(audioQuality="LOSSY")]})), \
             patch.object(discovery,"_get_cached_candidate",return_value=item()):
            result=await self.service.search(context(),req(),"LOSSLESS","")
        self.assertEqual(result["tracks"][0]["sourceTier"],"known_provider")
        self.known.assert_awaited_once()
        self.assertEqual(self.known.await_args.kwargs["quality"],"LOSSLESS")

    async def test_provider_order_and_identity_mismatch(self):
        self.known.side_effect=[{"tracks":[known_row(title="Wrong track")]},
                                {"tracks":[known_row(instance="alternate",title="Track (Preview)")]},
                                {"tracks":[known_row("muzo")]}]
        with patch.object(discovery,"discovery_search",AsyncMock(return_value={"tracks":[]})):
            result=await self.service.search(context(),req(),"","")
        self.assertEqual(result["tracks"][0]["source"],"muzo.primary")
        self.assertEqual([(c.kwargs["provider"],c.kwargs["instance"]) for c in self.known.await_args_list],list(ORDER))

    async def test_atmos_does_not_query_discovery(self):
        self.known.return_value={"tracks":[known_row()]}
        with patch.object(discovery,"discovery_search",AsyncMock()) as d:
            await self.service.search(context(),req(),"","true")
        d.assert_not_awaited()
        self.assertEqual(self.known.await_args.kwargs["atmos"],"true")

    async def test_failed_discovery_resolves_exact_recording_via_known_only(self):
        self.known.return_value={"tracks":[known_row()]}
        self.resolver.return_value={"url":"https://cdn.example/audio","format":"flac","audioQuality":"LOSSLESS"}
        with patch.object(discovery,"discovery_search",AsyncMock(return_value={"tracks":[known_row(audioQuality="LOSSLESS")]})), \
             patch.object(discovery,"_get_cached_candidate",return_value=item()), \
             patch.object(discovery,"discovery_stream",AsyncMock(side_effect=HTTPException(502,"failed"))):
            result=await self.service.search(context(),req(),"","")
            payload=await self.service.stream(result["tracks"][0]["id"],"","")
        self.assertEqual(payload["sourceTier"],"known_provider")
        self.assertEqual(payload["qualityEvidence"],"provider_reported")
        self.assertEqual(self.known.await_args.kwargs["quality"],"LOSSLESS")

    async def test_known_stream_cannot_silently_downgrade(self):
        self.known.side_effect=[{"tracks":[known_row()]},{"tracks":[]},{"tracks":[]}]
        self.resolver.return_value={"url":"https://cdn.example/audio","format":"mp3","audioQuality":"LOSSY"}
        with patch.object(discovery,"discovery_search",AsyncMock(return_value={"tracks":[]})):
            found=await self.service.search(context(),req(),"LOSSLESS","")
            with self.assertRaises(HTTPException) as error:
                await self.service.stream(found["tracks"][0]["id"],"","")
        self.assertEqual(error.exception.status_code,502)

    async def test_unsupported_identity_cannot_bypass_filters(self):
        self.known.return_value={"tracks":[known_row()]}
        with patch.object(discovery,"discovery_search",AsyncMock(return_value={"tracks":[]})):
            rows=await self.service.search(context(),req(isrc="USAAA1234567"),"","")
        self.assertEqual(rows,{"tracks":[]})

    async def test_guessed_token_rejected_without_provider(self):
        with self.assertRaises(HTTPException):
            await self.service.stream("0"*32,"","")
        self.resolver.assert_not_awaited()

    def test_routes_mounted_separately(self):
        from addon_server.app import app
        paths=set(app.openapi()["paths"])
        for path in ("/manifest.json","/search","/stream/{track_id}","/discovery/manifest.json",
                     "/unified/manifest.json","/unified/search","/unified/stream/{track_id}"):
            self.assertIn(path,paths)

    async def test_http_manifest_and_search_context(self):
        import httpx
        from addon_server.app import app,unified_service
        with patch.object(unified_service,"search",AsyncMock(return_value={"tracks":[]})) as search:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
                manifest=await client.get("/unified/manifest.json")
                response=await client.get("/unified/search",params={"q":"Track Artist","quality":"LOSSLESS"})
        self.assertEqual(manifest.json()["id"],"org.myaudiosources.unified")
        self.assertEqual(response.status_code,200)
        self.assertEqual(search.await_args.args[1].query,"Track Artist")
