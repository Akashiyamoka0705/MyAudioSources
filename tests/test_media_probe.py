import unittest
from unittest.mock import patch
from audio_engine.media_probe import (
    MediaProbeError, inspect_media_prefix, inspect_dash_manifest_structure, is_stream_manifest_content_type,
    _validate_public_https, _validate_content_range, _PinnedHTTPSConnection, resolve_dash_probe_urls,
)

class MediaProbeTests(unittest.TestCase):
    def test_flac_streaminfo_is_parsed_from_bytes(self):
        # STREAMINFO packed fields: 48 kHz, 2 channels, 24-bit, 48000 samples.
        packed = (48000 << 44) | (1 << 41) | (23 << 36) | 48000
        data = b"fLaC" + bytes([0x80, 0, 0, 34]) + (4096).to_bytes(2, "big") * 2
        data += bytes(6) + packed.to_bytes(8, "big") + bytes(16)
        result = inspect_media_prefix(data)
        self.assertEqual(result["integrity"], "verified_flac")
        self.assertEqual(result["sample_rate"], 48000)
        self.assertEqual(result["channels"], 2)
        self.assertEqual(result["bit_depth"], 24)
    def test_streaming_manifests_are_not_classified_as_audio(self):
        self.assertTrue(is_stream_manifest_content_type("application/dash+xml"))
        self.assertTrue(is_stream_manifest_content_type("application/vnd.apple.mpegurl; charset=utf-8"))
        self.assertFalse(is_stream_manifest_content_type("audio/mpeg"))
        self.assertFalse(is_stream_manifest_content_type("application/octet-stream"))


    def test_dash_manifest_structure_is_summarized_without_urls(self):
        xml = b"""<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
          <Period><AdaptationSet><Representation id="a">
          <SegmentTemplate initialization="init-$RepresentationID$.m4s" media="seg-$Number$.m4s">
            <SegmentTimeline><S d="1000" r="2"/></SegmentTimeline>
          </SegmentTemplate></Representation></AdaptationSet></Period></MPD>"""
        result = inspect_dash_manifest_structure(xml)
        self.assertEqual(result["manifest_type"], "dash_mpd")
        self.assertEqual(result["representation_count"], 1)
        self.assertEqual(result["segment_template_count"], 1)
        self.assertTrue(result["has_initialization"])
        self.assertTrue(result["has_timeline"])
        self.assertTrue(result["has_template_media"])
        self.assertTrue(result["media_template_uses_number"])
        self.assertTrue(result["initialization_uses_representation_id"])
        self.assertEqual(result["period_count"], 1)
        self.assertEqual(result["adaptation_set_count"], 1)
        self.assertNotIn("media", result)
        self.assertNotIn("initialization", result)
    def test_dash_segment_template_resolves_first_init_and_media_urls(self):
        xml = b"""<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
          <BaseURL>audio/</BaseURL>
          <Period><AdaptationSet mimeType="audio/flac">
          <SegmentTemplate initialization="init-$RepresentationID$.m4s" media="chunk-$Number%05d$.m4s" startNumber="7">
            <SegmentTimeline><S t="0" d="96000" r="2"/></SegmentTimeline>
          </SegmentTemplate>
          <Representation id="flac" bandwidth="900000"/>
          </AdaptationSet></Period></MPD>"""
        with patch("audio_engine.media_probe._validate_public_https", return_value="cdn.example"):
            result = resolve_dash_probe_urls(xml, "https://cdn.example/path/manifest.mpd")
        self.assertEqual(result["initialization_url"], "https://cdn.example/path/audio/init-flac.m4s")
        self.assertEqual(result["media_url"], "https://cdn.example/path/audio/chunk-00007.m4s")

    def test_dash_segment_resolution_rejects_ambiguous_audio_and_unsafe_base(self):
        xml = b"""<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
          <Period><AdaptationSet mimeType="audio/flac"><BaseURL>https://127.0.0.1/</BaseURL>
          <SegmentTemplate initialization="init.m4s" media="seg-$Number$.m4s"/>
          <Representation id="a"/></AdaptationSet></Period></MPD>"""
        with self.assertRaises(MediaProbeError):
            resolve_dash_probe_urls(xml, "https://cdn.example/manifest.mpd")

    def test_dash_segment_resolution_rejects_dynamic_and_unknown_template_tokens(self):
        dynamic = b'<MPD type="dynamic"/>'
        with patch("audio_engine.media_probe._validate_public_https", return_value="cdn.example"):
            with self.assertRaises(MediaProbeError):
                resolve_dash_probe_urls(dynamic, "https://cdn.example/manifest.mpd")

    def test_dash_manifest_rejects_entities_and_non_mpd_roots(self):
        for xml in (b'<!DOCTYPE MPD [<!ENTITY x "x">]><MPD/>', b'<not-mpd/>'):
            with self.subTest(xml=xml), self.assertRaises(MediaProbeError):
                inspect_dash_manifest_structure(xml)

    def test_mp3_signature_detected_from_bytes(self):
        self.assertEqual(inspect_media_prefix(b"ID3" + bytes(32))["detected_codec"], "mp3")
    def test_mp3_consecutive_frame_headers_verify_lossy_codec_and_properties(self):
        # MPEG-1 Layer III, 128 kbps, 44.1 kHz, joint stereo.
        header = bytes.fromhex("FF FB 90 64")
        frame_length = 417
        frame = header + bytes(frame_length - len(header))
        result = inspect_media_prefix(frame + frame)
        self.assertEqual(result["integrity"], "verified_lossy")
        self.assertEqual(result["detected_codec"], "mp3")
        self.assertEqual(result["sample_rate"], 44100)
        self.assertEqual(result["channels"], 2)
        self.assertEqual(result["frame_bitrate_kbps"], 128)
        self.assertEqual(result["verified_frame_headers"], 2)

    def test_mp3_id3_tag_is_skipped_before_frame_validation(self):
        header = bytes.fromhex("FF FB 90 64")
        frame = header + bytes(417 - len(header))
        id3 = b"ID3" + bytes([4, 0, 0, 0, 0, 0, 0])
        result = inspect_media_prefix(id3 + frame + frame)
        self.assertEqual(result["integrity"], "verified_lossy")
        self.assertEqual(result["detected_codec"], "mp3")

    def test_mp3_single_frame_is_not_promoted_to_verified_lossy(self):
        header = bytes.fromhex("FF FB 90 64")
        frame = header + bytes(417 - len(header))
        result = inspect_media_prefix(frame)
        self.assertEqual(result["integrity"], "valid_media_container")
        self.assertEqual(result["detected_codec"], "mp3")

    def test_unknown_prefix_is_not_promoted(self):
        self.assertEqual(inspect_media_prefix(b"not audio")["integrity"], "unknown")
    def test_rejects_non_https_and_credentials(self):
        for url in ("http://cdn.example/audio", "https://user:pass@cdn.example/audio",
                    "https://cdn.example:8443/audio"):
            with self.subTest(url=url), self.assertRaises(MediaProbeError):
                _validate_public_https(url)
    def test_rejects_private_dns(self):
        with patch("audio_engine.media_probe.socket.getaddrinfo",
                   return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            with self.assertRaises(MediaProbeError):
                _validate_public_https("https://cdn.example/audio")

    def test_https_connection_uses_the_validated_ip_and_hostname_for_tls(self):
        class FakeSocket:
            def __init__(self):
                self.connected = None
                self.closed = False
            def settimeout(self, value):
                pass
            def connect(self, sockaddr):
                self.connected = sockaddr
            def close(self):
                self.closed = True

        class FakeContext:
            def __init__(self):
                self.server_hostname = None
            def wrap_socket(self, sock, server_hostname):
                self.server_hostname = server_hostname
                return sock

        fake_socket = FakeSocket()
        fake_context = FakeContext()
        dns_record = (2, 1, 6, "", ("93.184.216.34", 443))
        connection = _PinnedHTTPSConnection("cdn.example", context=fake_context)
        with patch("audio_engine.media_probe.socket.getaddrinfo", return_value=[dns_record]) as dns:
            with patch("audio_engine.media_probe.socket.socket", return_value=fake_socket):
                connection.connect()
        self.assertEqual(fake_socket.connected, ("93.184.216.34", 443))
        self.assertEqual(fake_context.server_hostname, "cdn.example")
        dns.assert_called_once()
        connection.close()

    def test_flac_magic_without_streaminfo_is_not_verified(self):
        result = inspect_media_prefix(b"fLaC" + bytes([0x80, 0, 0, 0]) + bytes(40))
        self.assertEqual(result["integrity"], "valid_media_container")
    def test_valid_content_range_is_accepted(self):
        self.assertTrue(_validate_content_range("bytes 0-3/10", 4))
        self.assertTrue(_validate_content_range("bytes 0-3/*", 4))
    def test_invalid_content_range_is_rejected(self):
        cases = [("bytes 1-4/10", 4), ("bytes 0-3/10", 5),
                 ("bytes 0-3/3", 4), ("bad", 4)]
        for header, length in cases:
            with self.subTest(header=header), self.assertRaises(MediaProbeError):
                _validate_content_range(header, length)

if __name__ == "__main__": unittest.main()
