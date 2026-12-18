import unittest

from scripts.protocol_harness import (
    ContractError,
    build_search_url,
    build_stream_url,
    run_http_smoke,
    validate_manifest,
    validate_search,
    validate_stream,
    validate_client,
)


class ProtocolFixtureTests(unittest.TestCase):
    def test_bitchord_fixture_set(self):
        self.assertEqual(validate_client("bitchord"), 3)

    def test_rechord_fixture_set_is_separate(self):
        self.assertEqual(validate_client("rechord"), 3)

    def test_bitchord_ignores_unknown_resource_labels_and_reads_settings_separately(self):
        validate_manifest("bitchord", {
            "id": "fixture.id", "name": "Fixture", "version": "1",
            "resources": ["search", "stream", "settings"],
            "settings": [{
                "key": "quality", "default": "LOSSLESS",
                "options": [{"label": "Lossless", "value": "LOSSLESS"}],
            }],
        })

    def test_bitchord_rejects_declared_resources_without_search(self):
        with self.assertRaises(ContractError):
            validate_manifest("bitchord", {
                "id": "fixture.id", "name": "Fixture", "version": "1",
                "resources": ["stream", "settings"],
            })

    def test_bitchord_accepts_empty_resources_as_inconclusive(self):
        validate_manifest("bitchord", {
            "id": "fixture.id", "name": "Fixture", "version": "1",
            "resources": [],
        })

    def test_rechord_accepts_empty_resources_for_behavioral_probe(self):
        validate_manifest("rechord", {
            "id": "fixture.id", "name": "Fixture", "version": "1",
            "resources": [],
        })

    def test_rechord_rejects_declared_resources_without_search(self):
        with self.assertRaises(ContractError):
            validate_manifest("rechord", {
                "id": "fixture.id", "name": "Fixture", "version": "1",
                "resources": ["stream"],
            })

    def test_rechord_does_not_require_stream_resource_when_search_is_declared(self):
        validate_manifest("rechord", {
            "id": "fixture.id", "name": "Fixture", "version": "1",
            "resources": ["search"],
        })

    def test_rechord_ignores_legacy_attestation_manifest_field(self):
        validate_manifest("rechord", {
            "id": "fixture.id", "name": "Fixture", "version": "1",
            "resources": ["search"], "bitchordAuth": True,
        })

    def test_search_allows_optional_track_fields_but_checks_types(self):
        validate_search({"tracks": [{"id": "", "title": "", "duration": 12.5}]})
        with self.assertRaises(ContractError):
            validate_search({"tracks": [{"id": "x", "duration": "12"}]})

    def test_track_stream_url_and_artwork_aliases_are_checked(self):
        validate_search({"tracks": [{
            "id": "x", "title": "Track",
            "artworkURL": "https://img.example.invalid/a.jpg",
            "albumArtworkURL": "https://img.example.invalid/b.jpg",
            "streamURL": "https://media.example.invalid/a.flac",
            "audioModes": ["STEREO"], "atmos": False,
        }]})
        with self.assertRaises(ContractError):
            validate_search({"tracks": [{"id": "x", "streamURL": "http://insecure.invalid/a"}]})

    def test_stream_codec_and_container_aliases_are_supported(self):
        validate_stream({
            "url": "https://media.example.invalid/a",
            "fileCodec": "flac", "containerFormat": "mp4",
            "mediaType": "dash", "mimeType": "audio/flac",
            "streamQuality": "HI_RES_LOSSLESS",
            "sampleRate": 96000.0, "bitDepth": 24.0, "bitrate": 4608000.0,
        })

    def test_stream_accepts_unencrypted_spellings_and_absent_url_miss(self):
        validate_stream({"url": "https://media.example.invalid/a", "encrypted": "false"})
        validate_stream({"url": "", "error": "No playable audio"})
        validate_stream({"encrypted": "none"})

    def test_stream_rejects_encrypted_or_malformed_metadata(self):
        for value in (True, "widevine", "true", 1):
            with self.subTest(value=value), self.assertRaises(ContractError):
                validate_stream({"url": "https://media.example.invalid/a", "encrypted": value})
        with self.assertRaises(ContractError):
            validate_stream({"url": "https://user:pass@media.example.invalid/a"})

    def test_metadata_hints_are_only_sent_when_enabled(self):
        base = "https://addon.example.invalid"
        no_metadata = build_search_url(base, "hello", "Song", "Artist", False)
        self.assertIn("q=hello", no_metadata)
        self.assertNotIn("title=", no_metadata)
        metadata = build_search_url(base, "hello", " Song ", " Artist ", True)
        self.assertIn("title=Song", metadata)
        self.assertIn("artist=Artist", metadata)

    def test_stream_id_is_encoded_as_one_path_segment(self):
        self.assertTrue(build_stream_url("https://addon.example.invalid", "a/b?c").endswith("/stream/a%2Fb%3Fc"))

    def test_loopback_http_contract(self):
        self.assertEqual(run_http_smoke(), 3)


if __name__ == "__main__":
    unittest.main()
