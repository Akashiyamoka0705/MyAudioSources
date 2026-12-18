import unittest

from scripts.inspect_candidates import analyze_repository


class StaticInspectionTests(unittest.TestCase):
    def test_flags_bearer_credential_forwarded_to_dynamic_url(self):
        source = """
        const url = body.url;
        fetch(url, { headers: { Authorization: `Bearer ${KEY}` } });
        """
        result = analyze_repository("owner/addon", "MIT", ["server.js"], {"server.js": source})
        codes = {item["code"] for item in result["findings"]}
        self.assertIn("credential_forwarding_to_dynamic_url", codes)
        self.assertEqual(result["riskLevel"], "critical")

    def test_flags_string_only_access_restriction_check(self):
        source = 'if (metadata.get("private") == "true"): return'
        result = analyze_repository("owner/addon", None, ["server.py"], {"server.py": source})
        codes = {item["code"] for item in result["findings"]}
        self.assertIn("string_only_access_restriction_check", codes)
        self.assertIn("license_not_found", codes)

    def test_flags_preview_mp3_not_lossless(self):
        result = analyze_repository(
            "owner/addon", "MIT", ["README.md", "test/test.js"],
            {"README.md": "Official preview MP3 only", "test/test.js": "test"}
        )
        codes = {item["code"] for item in result["findings"]}
        self.assertIn("preview_audio_only_signal", codes)
        self.assertTrue(result["hasTests"])

    def test_does_not_call_static_scan_a_certification(self):
        result = analyze_repository("owner/addon", "MIT", ["manifest.json"], {"manifest.json": "{}"})
        self.assertEqual(result["reviewState"], "not_approved")


if __name__ == "__main__":
    unittest.main()
