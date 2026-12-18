import unittest

from scripts.protocol_harness import (
    ContractError,
    validate_manifest,
    validate_search,
    validate_stream,
    validate_client,
)


class ProtocolFixtureTests(unittest.TestCase):
    def test_bitchord_fixture_set(self):
        self.assertEqual(validate_client("bitchord"), 3)

    def test_rechord_fixture_set_is_separate_and_attestation_free(self):
        self.assertEqual(validate_client("rechord"), 3)

    def test_rechord_rejects_bitchord_attestation_requirement(self):
        with self.assertRaises(ContractError):
            validate_manifest("rechord", {
                "id": "fixture.id", "name": "Fixture", "version": "1",
                "resources": ["search", "stream"], "bitchordAuth": True,
            })

    def test_search_requires_track_id_and_title(self):
        with self.assertRaises(ContractError):
            validate_search({"tracks": [{"id": "x"}]})

    def test_stream_rejects_non_https_url(self):
        with self.assertRaises(ContractError):
            validate_stream({"url": "http://media.example.invalid/song.flac"})

    def test_stream_rejects_embedded_credentials(self):
        with self.assertRaises(ContractError):
            validate_stream({"url": "https://user:pass@media.example.invalid/song.flac"})

    def test_stream_rejects_encrypted_fixture(self):
        with self.assertRaises(ContractError):
            validate_stream({"url": "https://media.example.invalid/song.flac", "encrypted": True})


if __name__ == "__main__":
    unittest.main()
