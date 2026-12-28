"""Controlled qualification: no provider access, real FLAC bytes and exact bounds."""
import hashlib
import unittest
from pathlib import Path

import httpx
from fastapi import FastAPI

from addon_server import discovery_control as control
from scripts.discovery_fixture_smoke import check_control, classify_report


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_ranges_and_no_arbitrary_media(self):
        app = FastAPI()
        app.include_router(control.router, prefix="/discovery")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://fixture.invalid") as client:
            meta = await client.get("/discovery/qualification/control")
            self.assertEqual(meta.json(), control.METADATA)
            self.assertEqual(hashlib.sha256(control.DATA).hexdigest(), control.SHA256)
            path = "/discovery/qualification/control/media"
            for start, length in (control.PREFIX, control.SEEK):
                end = start + length - 1
                r = await client.get(path, headers={"Range": f"bytes={start}-{end}"})
                self.assertEqual(r.status_code, 206)
                self.assertEqual(r.headers["Content-Range"], f"bytes {start}-{end}/{control.SIZE}")
                self.assertEqual(r.content, control.DATA[start:end + 1])
            for value in (None, "bytes=0-", "bytes=0-607", "bytes=1-2", "bytes=0-127,256-319"):
                r = await client.get(path, headers={"Range": value} if value else {})
                self.assertEqual(r.status_code, 416)
                self.assertFalse(r.content)
            r = await client.get(path + "?url=external", headers={"Range": "bytes=0-127"})
            self.assertEqual(r.status_code, 400)
            self.assertEqual((await client.get("/discovery/qualification/control?x=1")).status_code, 400)


class SmokeTests(unittest.TestCase):
    def test_control_reports_independent_stages_and_stops_on_failure(self):
        for fault, expected, calls in (
            (None, "qualified_control", 5), ("revision", "failed", 1),
            ("metadata", "failed", 3), ("denial", "failed", 4),
            ("corrupt", "failed", 4), ("bad_range", "failed", 5),
            ("oversize", "failed", 4), ("redirect", "failed", 4),
        ):
            with self.subTest(fault=fault):
                paths = []
                def handler(req):
                    path = req.url.path
                    paths.append(path)
                    if path == "/healthz":
                        return httpx.Response(200, json={"status": "ok",
                            "deploymentRevision": "b"*40 if fault == "revision" else "a"*40})
                    if path == "/discovery/manifest.json":
                        return httpx.Response(200, json={"id": "org.myaudiosources.discovery",
                            "resources": ["search", "stream"], "searchMetadata": True})
                    if path == "/discovery/qualification/control":
                        return httpx.Response(200, json={} if fault == "metadata" else control.METADATA)
                    self.assertEqual(path, "/discovery/qualification/control/media")
                    start, end = map(int, req.headers["Range"][6:].split("-"))
                    if fault == "denial":
                        return httpx.Response(403)
                    if fault == "redirect":
                        return httpx.Response(302, headers={"Location": "https://unapproved.invalid/"})
                    data = control.DATA[start:end + 1]
                    if fault == "corrupt":
                        data = b"x" * len(data)
                    if fault == "oversize":
                        data += b"x"
                    total = control.SIZE + 1 if fault == "bad_range" and start else control.SIZE
                    return httpx.Response(206, headers={"Content-Range": f"bytes {start}-{end}/{total}"},
                                          stream=httpx.ByteStream(data))
                with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                    report = classify_report(check_control(client, "a"*40, attempts=1), controlled=True)
                self.assertEqual(report["outcome"], expected)
                self.assertEqual(len(paths), calls)
                self.assertNotIn("/discovery/qualification/cc0", paths)
                self.assertEqual(report["nativeLookup"], "not_tested")
                self.assertEqual(report["devicePlayback"], "not_tested")
                if fault is None:
                    self.assertEqual(report["media"], "verified_flac")
                    self.assertEqual(report["range"], "range_supported")
                elif fault == "denial":
                    self.assertEqual(report["failureClass"], "access_denied")
                    self.assertEqual(report["failureStage"], "media")
                elif fault == "bad_range":
                    self.assertEqual(report["failureClass"], "range_contract")
                    self.assertEqual(report["failureStage"], "range")

    def test_external_failure_class_not_a_root_cause(self):
        result = classify_report({"outcome": "failed", "fixtureFailureCode": "range_http_403",
                                  "nativeLookup": "verified", "resolution": "verified", "media": "failed"})
        self.assertEqual(result["failureClass"], "access_denied")
        self.assertEqual(result["failureStage"], "media")
        self.assertEqual(result["scope"], "commons-cc0-goldberg-aria-v1")
        self.assertNotIn("rootCause", result)

    def test_workflow_external_opt_in_and_no_direct_push(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/discovery-rechord-endpoint-smoke.yml").read_text()
        self.assertIn("default: false", workflow)
        self.assertIn("run: python -m scripts.discovery_fixture_smoke --controlled-only", workflow)
        self.assertIn("if: github.event_name == 'schedule' || (github.event_name == 'workflow_dispatch' && inputs.external)", workflow)
        self.assertIn("branches: [main]", workflow)
        self.assertNotIn("  push:", workflow)
        self.assertIn("ref: ${{ github.event.workflow_run.head_sha || github.sha }}", workflow)
