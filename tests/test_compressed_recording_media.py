import unittest
from audio_engine.media_probe import inspect_media_prefix
from audio_engine.core import Candidate, media_qualification
from audio_engine.recording_media import mp3_duration_tag, inspect_adts

def mp3(tag=b"Xing", count=6891, size=2_000_000):
    header=bytes.fromhex("FF FB 90 64")
    frame=bytearray(header+b"\x00"*(417-4))
    if tag in (b"Xing",b"Info"):
        frame[36:52]=tag+(3).to_bytes(4,"big")+count.to_bytes(4,"big")+size.to_bytes(4,"big")
    elif tag==b"VBRI":
        frame[36:54]=tag+b"\x00\x01"+bytes(4)+size.to_bytes(4,"big")+count.to_bytes(4,"big")
    return bytes(frame)+header+bytes(417-4)

def adts(index=4, config=2, size=32):
    h=bytes([0xff,0xf1,0x40|(index<<2)|(config>>2),
             ((config&3)<<6)|(size>>11),(size>>3)&255,
             ((size&7)<<5)|0x1f,0xfc])
    return h+bytes(size-7)

def candidate(duration=180):
    return Candidate("test","Test","discovery","1","Track","Artist",duration_seconds=duration)

class CompressedMediaTests(unittest.TestCase):
    def test_xing_info_and_vbri_duration(self):
        for tag in (b"Xing",b"Info",b"VBRI"):
            with self.subTest(tag=tag):
                result=inspect_media_prefix(mp3(tag))
                self.assertEqual(result["integrity"],"verified_lossy")
                self.assertAlmostEqual(result["header_duration_seconds"],180,places=1)
                self.assertEqual(media_qualification(candidate(),result)["status"],"duration_matched")

    def test_short_tag_rejected_against_catalog(self):
        result=inspect_media_prefix(mp3(count=1148))
        self.assertEqual(media_qualification(candidate(),result)["reason"],"media_duration_mismatch")

    def test_tag_larger_than_http_object_rejected(self):
        result=inspect_media_prefix(mp3())
        result["object_length"]=100000
        self.assertEqual(media_qualification(candidate(),result)["reason"],"mp3_tag_exceeds_object_length")

    def test_no_tag_or_zero_count_not_claimed(self):
        for data in (mp3(b""),mp3(count=0)):
            result=inspect_media_prefix(data)
            self.assertNotIn("header_duration_seconds",result)
            self.assertEqual(media_qualification(candidate(),result)["status"],"duration_unverified")

    def test_tag_outside_first_frame_ignored(self):
        self.assertEqual(mp3_duration_tag(mp3(),0,dict(layer=3,frame_length=40,
                         version_id=3,sample_rate=44100,channels=2)),{})

    def test_adts_two_frames_and_no_duration_claim(self):
        probe=inspect_media_prefix(adts()+adts())
        self.assertEqual(probe["detected_codec"],"aac")
        self.assertEqual(probe["integrity"],"valid_media_container") # shared probe unchanged
        self.assertEqual(probe["aac_adts_verified_headers"],2)
        self.assertNotIn("header_duration_seconds",probe)
        from addon_server.discovery import _discovery_codec_evidence
        promoted=_discovery_codec_evidence(probe)
        self.assertEqual(promoted["integrity"],"verified_lossy")
        self.assertEqual(probe["integrity"],"valid_media_container")
        self.assertEqual(media_qualification(candidate(),promoted)["status"],"duration_unverified")

    def test_adts_requires_complete_consistent_frames(self):
        for payload in (adts(),adts()+adts()[:-1],adts()+adts(index=3),adts(config=0)*2,adts(index=15)*2):
            self.assertEqual(inspect_adts(payload),{})
