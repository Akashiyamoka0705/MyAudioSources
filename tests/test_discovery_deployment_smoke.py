"""Offline safety and exact-revision contract for the deployment gate."""
import contextlib
import io
import unittest

import httpx

from scripts import discovery_expansion_smoke as smoke


REVISION = "a" * 40


class DeploymentSmokeTests(unittest.TestCase):
    def run_check(self, *, revision=REVISION, reported_revision=REVISION,
                  manifest_ok=True, metadata=None, metadata_status=200):
        calls = []
        def handler(request):
            path = request.url.path
            calls.append(path)
            if path == "/healthz":
                return httpx.Response(200, json={"status": "ok", "deploymentRevision": reported_revision})
            if path == "/discovery/manifest.json":
                return httpx.Response(200, json={"id": "org.myaudiosources.discovery",
                    "searchMetadata": manifest_ok, "resources": ["search", "stream"]})
            if path == "/discovery/metadata/search":
                return httpx.Response(metadata_status, json={"results": [] if metadata is None else metadata})
            self.fail("Unexpected request: " + path)
        output = io.StringIO()
        with httpx.Client(transport=httpx.MockTransport(handler)) as client, contextlib.redirect_stdout(output):
            result = smoke.check(client, revision, attempts=2, sleep=lambda _: None)
        return result, calls, output.getvalue()

    def test_exact_revision_and_metadata_only(self):
        code, calls, output = self.run_check()
        self.assertEqual(code, 0)
        self.assertEqual(calls, ["/healthz", "/discovery/manifest.json"] +
                         ["/discovery/metadata/search"] * len(smoke.QUERIES))
        self.assertIn('"playback": "not_tested"', output)

    def test_stale_revision_stops_before_search(self):
        code, calls, _ = self.run_check(reported_revision="b" * 40)
        self.assertEqual(code, 1)
        self.assertEqual(calls, ["/healthz"] * 2)

    def test_missing_expected_revision_stops_before_network(self):
        code, calls, _ = self.run_check(revision="")
        self.assertEqual((code, calls), (1, []))

    def test_bad_manifest_stops_before_search(self):
        code, calls, _ = self.run_check(manifest_ok=False)
        self.assertEqual((code, calls), (1, ["/healthz", "/discovery/manifest.json"]))

    def test_playable_or_malformed_metadata_fails(self):
        for rows in ([{"playable": True, "metadataOnly": True}], [None], [{"playable": False}], {}):
            with self.subTest(rows=rows):
                code, _, output = self.run_check(metadata=rows)
                self.assertEqual(code, 1)
                self.assertIn('"metadata_contract": "failed"', output)

    def test_metadata_http_failure_fails(self):
        self.assertEqual(self.run_check(metadata_status=503)[0], 1)
