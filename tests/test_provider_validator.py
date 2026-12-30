import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.provider_validator import (
    ValidationError, validate_target, validate_one, fetch_json, assert_public_dns,
    has_required_failures, diagnostic_line
)


class ProviderValidatorTests(unittest.TestCase):
    def target(self, **overrides):
        item = {"candidate": "owner/provider", "client": "rechord",
                "baseUrl": "https://addon.example.com", "allowedHost": "addon.example.com"}
        item.update(overrides)
        return item

    def test_rechord_and_bitchord_targets_are_independent(self):
        from scripts.provider_validator import CONFIG
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        targets = config["targets"]
        pairs = {(item["candidate"].split(" ")[0], item["client"]) for item in targets}
        self.assertIn(("Serein", "rechord"), pairs)
        self.assertIn(("Muzo", "rechord"), pairs)
        self.assertIn(("Serein", "bitchord"), pairs)
        self.assertIn(("Muzo", "bitchord"), pairs)
        serein = [item for item in targets if item["candidate"].startswith("Serein ")]
        self.assertEqual(len(serein), 4)
        self.assertEqual({(item["client"], item["manifestUrlEnv"]) for item in serein},
                         {(client, env) for client in ("rechord", "bitchord")
                          for env in ("SEREIN_ADDON_URL", "SEREIN_ALT_ADDON_URL")})
        self.assertTrue(all(item["allowedHost"] == "addon.serein.gaury.dev" for item in serein))
        rechord = [item for item in targets if item["client"] == "rechord"]
        self.assertEqual(len(rechord), 3)
        self.assertTrue(all(item.get("streamTrackId") for item in rechord
                            if "alternate" not in item["candidate"].lower()))
        self.assertEqual(
            {item["allowedHost"] for item in rechord},
            {"addon.serein.gaury.dev", "bitchord-addon.kouzu.in"},
        )

    def test_muzo_targets_use_current_search_result_without_relaxing_required_gate(self):
        from scripts.provider_validator import CONFIG
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        muzo = [item for item in config["targets"]
                if item["candidate"].startswith("Muzo ")]
        self.assertEqual({item["client"] for item in muzo}, {"rechord", "bitchord"})
        self.assertEqual(len(muzo), 2)
        for target in muzo:
            self.assertIs(target.get("required", True), True)
            self.assertEqual(target["streamTrackId"], "first_search_result")
            self.assertEqual(target["manifestUrlEnv"], "MUZO_ADDON_URL")
            self.assertEqual(target["allowedHost"], "bitchord-addon.kouzu.in")

    def test_first_search_result_without_eligible_id_is_required_failure(self):
        def fake_fetch(url):
            if url.endswith("/manifest.json"):
                return {"id": "id", "name": "name", "version": "1",
                        "resources": ["search"]}
            if "/search?" in url:
                return {"tracks": []}
            self.fail("must not fetch a stream without a valid track ID")
        target = self.target(streamTrackId="first_search_result", required=True)
        result = validate_one(target, fake_fetch)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"], "search_returned_no_stream_test_track")
        self.assertTrue(has_required_failures([target], [result]))

    def test_optional_diagnostic_failure_does_not_fail_required_gate(self):
        targets = [{"required": False}, {"required": True}]
        results = [{"status": "failed"}, {"status": "passed"}]
        self.assertFalse(has_required_failures(targets, results))
        results[1] = {"status": "failed"}
        self.assertTrue(has_required_failures(targets, results))

    def test_diagnostic_line_uses_only_approved_fields(self):
        target = self.target(candidate="private-token", required=False)
        result = {"status": "failed", "checks": {"manifest": "passed"},
                  "error": "http_503", "evidence": ["private-token"]}
        line = diagnostic_line(2, target, result)
        self.assertEqual(line, "Provider validation: target=2 client=rechord required=false status=failed manifest=passed search=not_run stream=not_run error=http_503")
        self.assertNotIn("private-token", line)

    def test_diagnostic_line_redacts_unrecognized_values(self):
        secret = "https://example.com/private-token"
        line = diagnostic_line(1, {"client": secret}, {
            "status": secret, "checks": {"manifest": secret}, "error": secret})
        self.assertNotIn(secret, line)
        self.assertIn("error=unclassified", line)
        self.assertIn("client=unknown", line)

    def test_required_flag_must_be_boolean(self):
        with self.assertRaisesRegex(ValidationError, "required_must_be_boolean"):
            validate_target(self.target(required="false"))

    def test_exact_https_host_allowlist_required(self):
        validate_target(self.target())
        for bad in ("http://addon.example.com", "https://evil.example",
                    "https://user:pass@addon.example.com", "https://addon.example.com:8443"):
            with self.subTest(url=bad), self.assertRaises(ValidationError):
                validate_target(self.target(baseUrl=bad))

    def test_secret_manifest_url_requires_exact_host_and_manifest_path(self):
        target = self.target(baseUrl=None, manifestUrlEnv="SEREIN_ADDON_URL",
                             allowedHost="serein-alt.gaury.dev")
        validate_target(target)
        from scripts.provider_validator import resolve_target_base
        with patch.dict("os.environ", {"SEREIN_ADDON_URL":
              "https://serein-alt.gaury.dev/addon/private-token/manifest.json"}):
            base, host = resolve_target_base(target)
        self.assertEqual(base, "https://serein-alt.gaury.dev/addon/private-token")
        self.assertEqual(host, "serein-alt.gaury.dev")
        with patch.dict("os.environ", {"SEREIN_ADDON_URL":
              "https://evil.example/addon/private-token/manifest.json"}):
            with self.assertRaisesRegex(ValidationError, "host_or_path_policy"):
                resolve_target_base(target)
        alternate = self.target(baseUrl=None, manifestUrlEnv="SEREIN_ALT_ADDON_URL",
                                allowedHost="serein-alt.gaury.dev")
        with patch.dict("os.environ", {"SEREIN_ALT_ADDON_URL":
              "https://serein-alt.gaury.dev/alternate/private-token/manifest.json"}):
            base, host = resolve_target_base(alternate)
        self.assertEqual(base, "https://serein-alt.gaury.dev/alternate/private-token")
        self.assertEqual(host, "serein-alt.gaury.dev")

    def test_missing_secret_is_skipped_without_leaking_url(self):
        target = self.target(baseUrl=None, manifestUrlEnv="SEREIN_ADDON_URL",
                             allowedHost="serein-alt.gaury.dev")
        with patch.dict("os.environ", {}, clear=True):
            result = validate_one(target, lambda _url: self.fail("must not fetch"))
        self.assertEqual(result["status"], "skipped")
        self.assertNotIn("private-token", json.dumps(result))

    def test_private_url_path_is_not_written_to_evidence(self):
        target = self.target(baseUrl=None, manifestUrlEnv="SEREIN_ADDON_URL",
                             allowedHost="serein-alt.gaury.dev")
        def fake_fetch(url):
            if url.endswith("/manifest.json"):
                return {"id":"id","name":"name","version":"1","resources":["search"]}
            return {"tracks":[]}
        with patch.dict("os.environ", {"SEREIN_ADDON_URL":
              "https://serein-alt.gaury.dev/addon/private-token/manifest.json"}):
            result = validate_one(target, fake_fetch)
        self.assertEqual(result["status"], "partial")
        self.assertNotIn("private-token", json.dumps(result))
        self.assertEqual(result["evidence"][0]["host"], "serein-alt.gaury.dev")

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
        self.assertEqual(result["evidence"][1]["samples"][0]["id"], "track-1")
        self.assertNotIn("streamURL", json.dumps(result["evidence"][1]["samples"]))
        self.assertTrue(all("cdn.example.net" not in url for url in calls))
        self.assertFalse(result["evidence"][-1]["mediaUrlFetched"])
        self.assertEqual(
            result["evidence"][-1]["declaredAudioMetadata"],
            {"codec": "flac"},
        )

    def test_first_search_result_is_used_for_stream_validation(self):
        calls = []
        def fake_fetch(url):
            calls.append(url)
            if url.endswith("/manifest.json"):
                return {"id":"id","name":"name","version":"1","resources":["search"]}
            if "/search?" in url:
                return {"tracks":[{"id":"fresh-track-id","title":"test"}]}
            if "/stream/" in url:
                self.assertTrue(url.endswith("/stream/fresh-track-id"))
                return {"url":"https://cdn.example.net/audio.flac"}
            raise AssertionError("unexpected endpoint")
        result = validate_one(self.target(streamTrackId="first_search_result"), fake_fetch)
        self.assertEqual(result["status"], "passed")
        self.assertTrue(calls[-1].endswith("/stream/fresh-track-id"))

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
