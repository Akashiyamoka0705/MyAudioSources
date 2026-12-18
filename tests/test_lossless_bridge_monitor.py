import unittest
from unittest.mock import patch

from scripts.lossless_bridge_monitor import monitor


MANIFEST = {"id": "bridge", "name": "Lossless Bridge", "version": "1", "resources": ["search"]}


class LosslessBridgeMonitorTests(unittest.TestCase):
    def run_monitor(self, fake_fetch, secret="https://losslessbridge.velixir.run/private-token/manifest.json"):
        with patch.dict("os.environ", {"LOSSLESS_BRIDGE_ADDON_URL": secret}, clear=True):
            return monitor(fake_fetch)

    def test_manifest_and_search_success_means_up(self):
        def fake_fetch(url):
            if url.endswith("/manifest.json"):
                return MANIFEST
            return {"tracks": [{"id": "1", "title": "test"}]}
        result = self.run_monitor(fake_fetch)
        self.assertEqual(result["status"], "up")
        self.assertEqual(result["checks"], {"manifest": "passed", "search": "passed"})
        self.assertNotIn("private-token", str(result))

    def test_search_401_means_degraded_not_down(self):
        from scripts.provider_validator import ValidationError
        def fake_fetch(url):
            if url.endswith("/manifest.json"):
                return MANIFEST
            raise ValidationError("http_401")
        result = self.run_monitor(fake_fetch)
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["checks"]["search"], "auth_required")

    def test_search_503_means_down(self):
        from scripts.provider_validator import ValidationError
        def fake_fetch(url):
            if url.endswith("/manifest.json"):
                return MANIFEST
            raise ValidationError("http_503")
        result = self.run_monitor(fake_fetch)
        self.assertEqual(result["status"], "down")
        self.assertEqual(result["checks"]["search"], "server_error")

    def test_manifest_timeout_means_down(self):
        from scripts.provider_validator import ValidationError
        result = self.run_monitor(lambda _url: (_ for _ in ()).throw(ValidationError("network_or_timeout")))
        self.assertEqual(result["status"], "down")

    def test_missing_secret_is_not_configured(self):
        with patch.dict("os.environ", {}, clear=True):
            result = monitor(lambda _url: self.fail("must not request"))
        self.assertEqual(result["status"], "not_configured")

    def test_rejects_wrong_host_without_leaking_secret(self):
        result = self.run_monitor(lambda _url: self.fail("must not request"),
                                  "https://evil.example/private-token/manifest.json")
        self.assertEqual(result["status"], "degraded")
        self.assertNotIn("private-token", str(result))
        self.assertNotIn("evil.example", str(result))


if __name__ == "__main__":
    unittest.main()
