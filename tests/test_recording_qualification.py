import unittest
from audio_engine.core import Candidate, SearchRequest, match_score, media_qualification, rank_candidates, find_best_audio

def recording(**kw):
    defaults = dict(source_id="x",source_name="X",tier="discovery",track_id="1",title="Song 1",artist="Artist",album="Release",duration_seconds=180,isrc="USAAA1234567")
    defaults.update(kw)
    return Candidate(**defaults)

def request(**kw):
    defaults = dict(query="Song 1",title="Song 1",artist="Artist",album="Release",duration_seconds=180,isrc="USAAA1234567",strict_identity=True)
    defaults.update(kw)
    return SearchRequest(**defaults)

def flac(seconds=180,**kw):
    values = dict(integrity="verified_flac",sample_rate=44100,total_samples=44100*seconds,bit_depth=16,channels=2)
    values.update(kw)
    return values

class RecordingTests(unittest.TestCase):
    def test_requires_all_asserted_identity_fields(self):
        self.assertEqual(match_score(request(),recording())[0],1)
        for changes in ({"title":"Song 2"},{"artist":"Artiste"},{"album":"Other Release"},{"album":""},
                        {"duration_seconds":None},{"duration_seconds":30},{"isrc":""},{"isrc":"USBBB1234567"}):
            self.assertEqual(match_score(request(),recording(**changes))[0],0,changes)

    def test_unicode_does_not_collapse(self):
        req=request(query="夜に駆ける",title="夜に駆ける",artist="YOASOBI",album="",duration_seconds=None,isrc="")
        self.assertGreater(match_score(req,recording(title="夜に駆ける",artist="YOASOBI"))[0],.9)
        self.assertEqual(match_score(req,recording(title="群青",artist="YOASOBI"))[0],0)

    def test_explicit_previews(self):
        for name in ("Song 1 (Preview)","Song 1 - 30 second preview","Song 1 [Snippet]"):
            self.assertEqual(match_score(SearchRequest(name,browse=True,strict_identity=True),recording(title=name))[0],0,name)
        self.assertGreater(match_score(SearchRequest("Preview Song",browse=True,strict_identity=True),recording(title="Preview Song"))[0],.78)
        self.assertEqual(media_qualification(recording(),{},{"access_class":"preview"})["status"],"rejected")

    def test_flac_duration(self):
        item=recording()
        self.assertEqual(media_qualification(item,flac(180))["status"],"duration_matched")
        self.assertEqual(media_qualification(item,flac(30))["reason"],"media_duration_mismatch")
        self.assertEqual(media_qualification(item,flac(0))["status"],"duration_unverified")
        self.assertEqual(media_qualification(item,flac(sample_rate=0))["reason"],"invalid_flac_streaminfo")
        self.assertEqual(media_qualification(recording(duration_seconds=None),flac())["status"],"duration_unverified")
        self.assertEqual(media_qualification(item,{"integrity":"verified_lossy"})["status"],"duration_unverified")

    def test_rejected_media_not_ranked(self):
        item=recording(stream_url="https://example.org/file")
        item.evidence=flac(30)
        item.evidence["mediaQualification"]=media_qualification(item,item.evidence)
        self.assertEqual(rank_candidates(request(),[item]),[])

class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_preview_row_never_resolved(self):
        class Adapter:
            source_id="x";source_name="X";tier="discovery"
            async def search(self, req):
                return [{"id":"1","title":"Song","artist":"Artist","is_preview":True}]
            async def resolve(self,item):
                self.fail("preview resolved")
        adapter=Adapter()
        async def should_not_resolve(item):
            self.fail("preview resolved")
        adapter.resolve=should_not_resolve
        result=await find_best_audio(SearchRequest("Song Artist",browse=True,strict_identity=True),[adapter],[],[])
        self.assertIsNone(result["selected"])
        self.assertEqual(result["sourceDiagnostics"][0]["resolvedCount"],0)

class DiscoveryRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_probe_rejects_short_flac_before_seek(self):
        from unittest.mock import AsyncMock, patch
        from addon_server.discovery import _probe_candidate
        item=recording(stream_url="https://example.org/file.flac")
        with patch("addon_server.discovery.probe_media_url_async",new=AsyncMock(return_value=flac(30))), \
             patch("addon_server.discovery.probe_media_range_async",new=AsyncMock()) as seek:
            result=await _probe_candidate(item)
            self.assertEqual(result["mediaQualification"]["status"],"rejected")
            seek.assert_not_awaited()

    async def test_stream_requalification_rejects_changed_duration(self):
        from unittest.mock import AsyncMock, patch
        from fastapi import HTTPException
        from addon_server.discovery import discovery_stream
        item=recording()
        adapter=type("Adapter",(),{})()
        adapter.resolve=AsyncMock(return_value={"url":"https://example.org/file.flac"})
        with patch("addon_server.discovery._get_cached_candidate", return_value=item), \
             patch("addon_server.discovery.registry.get", return_value=adapter), \
             patch("addon_server.discovery.probe_media_url_async",new=AsyncMock(return_value=flac(30))), \
             patch("addon_server.discovery.probe_media_range_async",new=AsyncMock()) as seek:
            with self.assertRaises(HTTPException) as error:
                await discovery_stream("a"*32)
            self.assertEqual(error.exception.status_code,502)
            seek.assert_not_awaited()
