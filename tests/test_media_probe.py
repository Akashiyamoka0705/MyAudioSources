import unittest
from unittest.mock import patch
from audio_engine.media_probe import (
    MediaProbeError, inspect_media_prefix, _validate_public_https, _validate_content_range,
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
    def test_mp3_signature_detected_from_bytes(self):
        self.assertEqual(inspect_media_prefix(b"ID3" + bytes(32))["detected_codec"], "mp3")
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
