import asyncio
import tempfile
import unittest
from pathlib import Path

import httpx
from audio_engine.core import Candidate, SearchRequest, match_score, rank_candidates, find_best_audio
from audio_engine.audius import AudiusSourceAdapter, AudiusAdapterError
from audio_engine.commercial_metadata import ITunesMetadataAdapter, commercial_search
from audio_engine.metadata import MetadataRecord
from addon_server.discovery_catalog import catalog_task, lookup_catalog, search_with_catalog
from addon_server.audius_catalog import AudiusCatalog, now_text


class IdentityTests(unittest.TestCase):
    def test_free_text_title_artist_and_artist_only(self):
        item = Candidate("x","X","discovery","1","Still Into You","Paramore")
        for query in ("Still Into You Paramore","Paramore Still Into You","Still Into You by Paramore","Paramore"):
            self.assertGreaterEqual(match_score(SearchRequest(query,browse=True),item)[0],.78)
        self.assertEqual(match_score(SearchRequest("Still Into You Other Artist",browse=True),item)[0],0)

    def test_unicode_and_version(self):
        item = Candidate("x","X","discovery","1","夜に駆ける","YOASOBI")
        self.assertGreater(match_score(SearchRequest("夜に駆ける YOASOBI",browse=True),item)[0],.9)
        item.title += " Live"
        self.assertEqual(match_score(SearchRequest("夜に駆ける YOASOBI",browse=True),item)[0],0)

    def test_structured_request_cannot_match_wrong_artist_or_range_only(self):
        req = SearchRequest("Song",title="Song",artist="Artist",duration_seconds=180,strict_identity=True)
        item = Candidate("x","X","discovery","1","Song","Other",duration_seconds=180,stream_url="https://example.org/a")
        item.evidence["integrity"]="verified_flac"
        self.assertEqual(rank_candidates(req,[item]),[])
        item.artist="Artist"
        item.evidence={"stream_probe":"range_supported"}
        self.assertEqual(rank_candidates(req,[item]),[])


class FakeGate:
    async def wait_turn(self): pass


class AsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_commercial_metadata_never_returns_preview(self):
        def handler(req):
            self.assertEqual(req.url.host,"itunes.apple.com")
            return httpx.Response(200,json={"results":[{"kind":"song","trackId":1,
                "trackName":"Still Into You","artistName":"Paramore","trackTimeMillis":216000,
                "previewUrl":"https://example.org/preview","artworkUrl100":"https://example.org/art"}]})
        class MB:
            async def search(self,*args,**kwargs):
                return [MetadataRecord("musicbrainz","1","Still Into You","Paramore")]
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result=await commercial_search(SearchRequest("Still Into You Paramore",browse=True),
                itunes=ITunesMetadataAdapter(client,FakeGate()),musicbrainz=MB())
        self.assertEqual(len(result["results"]),2)
        self.assertTrue(all(not row["playable"] and row["metadataOnly"] for row in result["results"]))
        self.assertNotIn("https://",str(result))

    async def test_catalog_reference_revalidated_and_deduped(self):
        class Adapter:
            source_id="audius"; source_name="Audius"; tier="discovery"
            async def search(self,request):
                return [{"id":"fresh","title":"Song","artist":"Artist"}]
            async def lookup_public_track(self,identifier):
                return {"id":identifier,"title":"Song","artist":"Artist"}
        with tempfile.TemporaryDirectory() as path:
            root=Path(path).resolve()
            with AudiusCatalog(root) as db:
                for ident in ("fresh","saved"):
                    stamp=now_text()
                    db.upsert(dict(source_id="audius",native_id=ident,title="Song",artist="Artist",
                        state="server_qualified",updated_at=stamp,server_verified_at=stamp,
                        permitted_access=True,identity="metadata_matched",integrity="verified_flac",
                        codec="flac",sample_rate=44100,bit_depth=16,channels=2))
            runtime=type("Runtime",(),{"root":root,"status":{"state":"ready"}})()
            req=SearchRequest("Song Artist",browse=True,strict_identity=True)
            task=asyncio.create_task(lookup_catalog(runtime,req))
            ctx=catalog_task.set(task)
            try:
                rows=await search_with_catalog(Adapter(),req)
            finally:
                catalog_task.reset(ctx)
            self.assertEqual({r["id"] for r in rows},{"fresh","saved"})
            self.assertEqual(len(rows),2)

    async def test_gated_cached_track_rejected(self):
        def handler(req):
            return httpx.Response(200,json={"data":{"id":"saved","title":"Song","is_stream_gated":True}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(AudiusAdapterError):
                await AudiusSourceAdapter(client).lookup_public_track("saved")

    async def test_identity_filter_skips_resolver(self):
        class Adapter:
            source_id="x";source_name="X";tier="discovery"
            async def search(self,request): return [{"id":"1","title":"Wrong","artist":"Artist"}]
            async def resolve(self,candidate): raise AssertionError("must not resolve")
        result=await find_best_audio(SearchRequest("Song Artist",browse=True,strict_identity=True),[Adapter()],[],[])
        self.assertEqual(result["sourceDiagnostics"][0]["resolveFailures"],0)
        self.assertIsNone(result["selected"])

    async def test_free_text_short_variant_preserves_full_query(self):
        seen=[]
        def handler(req):
            query=req.url.params["query"]
            seen.append(query)
            data=[{"id":"wrong","title":"Still Into You","user":{"name":"Other"}}]
            if query=="Still Into You":
                data.append({"id":"right","title":"Still Into You","user":{"name":"Paramore"}})
            return httpx.Response(200,json={"data":data})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            rows=await AudiusSourceAdapter(client).search(SearchRequest("Still Into You Paramore",browse=True,strict_identity=True))
        self.assertEqual(seen,["Still Into You Paramore","Still Into You"])
        self.assertEqual(rows[0]["id"],"right")
        self.assertEqual(len(rows),2)
