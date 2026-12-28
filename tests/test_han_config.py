import os
import unittest
from unittest.mock import patch

from addon_server.han_config import configured_manifest_url, validate_manifest_url


VALID = "https://hanhires.my.id/p/example/test-token/manifest.json"


class HanConfigTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(validate_manifest_url(VALID), VALID)
        explicit = VALID.replace("my.id/", "my.id:443/")
        self.assertEqual(validate_manifest_url(explicit), explicit)

    def test_missing_is_disabled(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(configured_manifest_url())

    def test_environment_configuration(self):
        with patch.dict(os.environ, {"HAN_HIRES_ADDON_URL": VALID}, clear=True):
            self.assertEqual(configured_manifest_url(), VALID)

    def test_rejected_urls_have_fixed_error(self):
        for value in (
            VALID.replace("https:", "http:"),
            VALID.replace("hanhires.my.id", "hanhires.my.id.evil.example"),
            VALID.replace("hanhires.my.id", "user@hanhires.my.id"),
            VALID.replace("my.id/", "my.id:444/"),
            VALID.replace("my.id/", "my.id:0443/"),
            VALID + "?", VALID + "#", VALID + "?token=secret",
            VALID.replace("example", ".."),
            VALID.replace("example", "%2e%2e"),
            VALID.replace("example", "a/b"),
            VALID.replace("example", "a\\b"),
            VALID.replace("example", "a\nb"),
            VALID + " ", " " + VALID, "", None, "https://[",
        ):
            with self.subTest(value_type=type(value).__name__):
                with self.assertRaisesRegex(ValueError, "^han_manifest_url_rejected$"):
                    validate_manifest_url(value)

    def test_invalid_environment_fails_closed(self):
        with patch.dict(os.environ, {"HAN_HIRES_ADDON_URL": "invalid"}, clear=True):
            with self.assertRaisesRegex(ValueError, "^han_manifest_url_rejected$"):
                configured_manifest_url()
