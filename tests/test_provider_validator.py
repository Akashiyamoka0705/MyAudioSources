import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.provider_validator import (
    ValidationError, validate_target, validate_one, fetch_json, assert_public_dns
)


class ProviderValidatorTests(unittest.TestCase):
    def target(self, **overrides):
        item = {"candidate": "owner/provider", "client": "rechord",
                "baseUrl": "https://addon.example.com", "allowedHost": "addon.example.com"}
        item.update(overrides)
        return item

    def test_exact_https_host_allowlist_required(self):
        validate_target(self.target())
        for bad in ("http://addon.example.com", "https://evil.example",
                    "https://user:pass@addon.example.com", "https://addon.example.com:8443"):
            with self.subTest(url=bad), self.assertRaises(ValidationError):
                validate_target(self.target(baseUrl=bad))

    def test_private_dns_address_rejected(self):
        with patch("scripts.provider_validator.socket.getaddrinfo",
                   return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            with self.assertRaises(ValidationError):
                assert_public_dns("addon.example.com")

    def test_redirects_are_not_followed(self):
        import urllib.error
        class Opener:
            def open(self, request, timeout):
                raise urllib.error.HTTPError(request.full_url, 302, "redirect", {}, None)
        with patch("scripts.provider_validator.assert_public_dns"):
            with self.assertRaisesRegex(ValidationError, "redirect_refused"):
                fetch_json("https://addon.example.com/manifest.json", Opener())

    def test_response_content_type_and_size_are_bounded(self):
        class Headers(dict):
            def get(self, key, default=None):
                return super().get(key, default)
        class Response:
            status = 200
            headers = Headers({"Content-Type": "application/json"})
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, n): return b"x" * (512 * 1024 + 1)
        class Opener:
            def open(self, request, timeout): return Response()
        with patch("scripts.provider_validator.assert_public_dns"):
            with self.assertRaisesRegex(ValidationError, "response_too_large"):
                fetch_json("https://addon.example.com/manifest.json", Opener())

    def test_live_validation_runs_only_manifest_search_and_explicit_stream(self):
        from scripts.protocol_harness import validate_manifest
        calls = []
        def fake_fetch(url):
            calls.append(url)
            if url.endswith("/manifest.json"):
                return {"id":"id","name":"name","version":"1","resources":["search"]}
            if "/search?" in url:
                return {"tracks":[{"id":"track-1","title":"test"}]}
            if "/stream/" in url:
                return {"url":"https://cdn.example.net/audio.flac","codec":"flac"}
            raise AssertionError("unexpected endpoint")
        result = validate_one(self.target(streamTrackId="track-1"), fake_fetch)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(len(calls), 3)
        self.assertTrue(all("cdn.example.net" not in url for url in calls))
        self.assertFalse(result["evidence"][-1]["mediaUrlFetched"])

    def test_without_explicit_track_id_is_partial_not_passed(self):
        def fake_fetch(url):
            if url.endswith("/manifest.json"):
                return {"id":"id","name":"name","version":"1","resources":["search"]}
            return {"tracks":[]}
        result = validate_one(self.target(), fake_fetch)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["checks"]["stream"], "not_configured")

    def test_stream_miss_is_not_success(self):
        def fake_fetch(url):
            if url.endswith("/manifest.json"):
                return {"id":"id","name":"name","version":"1","resources":["search"]}
            if "/search?" in url:
                return {"tracks":[]}
            return {"error":"no stream"}
        result = validate_one(self.target(streamTrackId="known-id"), fake_fetch)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["checks"]["stream"], "miss")


if __name__ == "__main__":
    unittest.main()
