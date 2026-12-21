import unittest
from unittest.mock import AsyncMock,patch
from audio_engine.mp4_audio_init import inspect_mp4_audio_init,has_fragment_prefix
from audio_engine.known_media import verify_known_media
from audio_engine.core import SearchRequest
from addon_server.unified import Unified
from fastapi import HTTPException

def box(kind,data):
    return (len(data)+8).to_bytes(4,"big")+kind+data

def initialization(kind=b"fLaC",encrypted=False):
    packed=(96000<<44)|(1<<41)|(23<<36)
    streaminfo=bytes(10)+packed.to_bytes(8,"big")+bytes(16)
    cfg=box(b"dfLa",bytes(4)+bytes([0x80,0,0,34])+streaminfo) if kind==b"fLaC" else box(b"dec3",bytes(5))
    entry=box(kind,bytes(28)+cfg+(box(b"sinf",b"") if encrypted else b""))
    stsd=box(b"stsd",bytes(4)+(1).to_bytes(4,"big")+entry)
    return box(b"ftyp",bytes(8))+box(b"moov",box(b"trak",box(b"mdia",box(b"hdlr",bytes(8)+b"soun")+box(b"minf",box(b"stbl",stsd)))))

class InitTests(unittest.TestCase):
    def test_flac_header_and_eac3_family(self):
        row=inspect_mp4_audio_init(initialization())
        self.assertEqual(row["codec"],"flac")
        self.assertEqual(row["sample_rate"],96000)
        self.assertEqual(row["bit_depth"],24)
        row=inspect_mp4_audio_init(initialization(b"ec-3"))
        self.assertEqual(row["codec"],"eac3")
        self.assertNotIn("atmos",row)

    def test_malformed_and_protected_boxes_never_promoted(self):
        for data in (initialization()[:-1], initialization(encrypted=True),initialization(b"enca"),
                     box(b"free",b"fLaC")+box(b"mdat",b"dfLa")):
            self.assertEqual(inspect_mp4_audio_init(data),{})

    def test_fragment_needs_real_moof_and_mdat(self):
        frag=box(b"moof",box(b"traf",bytes(8)))+box(b"mdat",bytes(30))
        self.assertTrue(has_fragment_prefix(frag[:-10]))
        self.assertFalse(has_fragment_prefix(box(b"mdat",bytes(10))))
        self.assertFalse(has_fragment_prefix(box(b"moof",bytes(10))+box(b"mdat",bytes(10))))

class VerificationTests(unittest.IsolatedAsyncioTestCase):
    async def test_direct_lossless_and_duration(self):
        probe={"integrity":"verified_flac","detected_codec":"flac","sample_rate":96000,
               "bit_depth":24,"channels":2,"total_samples":96000*180}
        with patch("audio_engine.known_media.probe_media_url_async",AsyncMock(return_value=probe)), \
             patch("audio_engine.known_media.probe_media_range_async",AsyncMock(return_value={"status":"range_supported"})):
            result=await verify_known_media("https://example.org/a",SearchRequest("Song",duration_seconds=180),{})
            self.assertEqual(result["status"],"header_verified")
            self.assertEqual(result["durationVerification"],"duration_matched")
            result=await verify_known_media("https://example.org/a",SearchRequest("Song",duration_seconds=300),{})
            self.assertEqual(result["status"],"rejected")

    async def test_dash_transport_and_header_evidence_distinct(self):
        dash={"status":"segments_probed","initialization":{"audio_init":inspect_mp4_audio_init(initialization())},
              "media":{"fragment_prefix":True},"media_nonzero_range":{"range_supported":True}}
        with patch("audio_engine.known_media.probe_media_url_async",AsyncMock(return_value={"content_type":"application/dash+xml"})), \
             patch("audio_engine.known_media.probe_dash_manifest_segments",return_value=dash):
            result=await verify_known_media("https://example.org/manifest",SearchRequest("Song"),{})
            self.assertEqual(result["status"],"header_verified")
            self.assertEqual(result["transport"],"segment_range_supported")
            dash["media"]["fragment_prefix"]=False
            result=await verify_known_media("https://example.org/manifest",SearchRequest("Song"),{})
            self.assertEqual(result["status"],"transport_only")

    async def test_protected_does_not_probe(self):
        with patch("audio_engine.known_media.probe_media_url_async",AsyncMock()) as probe:
            result=await verify_known_media("https://example.org/a",SearchRequest("Song"),{"encrypted":True})
            self.assertEqual(result["status"],"unverified")
            probe.assert_not_awaited()

    async def test_unified_rejects_false_lossless_even_auto(self):
        provider=AsyncMock(return_value={"url":"https://example.org/a","audioQuality":"LOSSLESS"})
        verifier=AsyncMock(return_value={"status":"header_verified","codec":"mp3","quality":"LOSSY"})
        service=Unified(AsyncMock(),provider,lambda:[],media_verifier=verifier)
        with self.assertRaises(HTTPException):
            await service._resolve_known("serein.primary.id","","",SearchRequest("Song"))
        verifier.return_value={"status":"header_verified","codec":"flac","quality":"LOSSLESS","sample_rate":96000,"bit_depth":24}
        result=await service._resolve_known("serein.primary.id","LOSSLESS","",SearchRequest("Song"))
        self.assertEqual(result["qualityEvidence"],"media_header")
        self.assertEqual(result["bitDepth"],24)

    async def test_atmos_remains_provider_declared(self):
        provider=AsyncMock(return_value={"url":"https://example.org/a","quality":"Dolby Atmos"})
        verifier=AsyncMock(return_value={"status":"header_verified","codec":"eac3","quality":"LOSSY"})
        service=Unified(AsyncMock(),provider,lambda:[],media_verifier=verifier)
        result=await service._resolve_known("serein.primary.id","","true",SearchRequest("Song"))
        self.assertEqual(result["qualityEvidence"],"provider_reported")
