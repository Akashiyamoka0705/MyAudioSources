"""No live requests: fixed scope, metadata pin, HTTP byte and deployment gates."""
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from starlette.requests import Request
from fastapi import HTTPException

from addon_server import discovery
from addon_server import discovery_fixture as f
from scripts.discovery_fixture_smoke import check
from test_wikimedia_adapter import Gate, fixture


class Bytes(httpx.AsyncByteStream):
    def __init__(self, data):
        self.data = data

    async def __aiter__(self):
        yield self.data


def page():
    item = fixture()
    item["title"] = f.TITLE
    info = item["imageinfo"][0]
    info.update({"url": "https://upload.wikimedia.org/wikipedia/commons/a/ab/" +
                 f.TITLE[5:].replace(" ", "_"), "sha1": f.SHA1,
                 "size": f.SIZE, "duration": f.DURATION})
    info["extmetadata"]["Artist"]["value"] = "Kimiko Ishizaka"
    info["extmetadata"]["ObjectName"]["value"] = "Aria"
    return item


def header():
    packed = (44100 << 44) | (1 << 41) | (15 << 36) | round(f.DURATION * 44100)
    return (b"fLaC" + bytes([0x80, 0, 0, 34]) + (4096).to_bytes(2, "big") * 2
            + bytes(6) + packed.to_bytes(8, "big") + bytes(16))


class FixtureTests(unittest.IsolatedAsyncioTestCase):
    async def test_fixed_source_and_fresh_gates(self):
        for fault in (None, "checksum", "rights", "size", "redirect", "range", "forbidden"):
            with self.subTest(fault=fault):
                meta, media = [], []
                item = page()

                def handler(req):
                    if req.url.host == "commons.wikimedia.org":
                        self.assertEqual(req.headers["User-Agent"], f.USER_AGENT)
                        meta.append(req.url.params)
                        if fault == "checksum":
                            item["imageinfo"][0]["sha1"] = "0" * 40
                        if fault == "size":
                            item["imageinfo"][0]["size"] = f.SIZE + 1
                        if fault == "rights" and len(meta) == 2:
                            item["imageinfo"][0]["extmetadata"]["LicenseShortName"]["value"] = "CC BY"
                        return httpx.Response(200, json={"query":{"pages":[item]}})
                    self.assertEqual(req.url.host, "upload.wikimedia.org")
                    self.assertEqual(req.headers["User-Agent"], f.USER_AGENT)
                    self.assertIn("https://github.com/", f.USER_AGENT)
                    media.append(req.headers["Range"])
                    if fault == "forbidden":
                        return httpx.Response(403)
                    start, end = map(int, req.headers["Range"][6:].split("-"))
                    if fault == "redirect":
                        return httpx.Response(302, headers={"Location": "https://other.invalid/file"})
                    if fault == "range" and start > 0:
                        return httpx.Response(200, stream=Bytes(b"x"))
                    data = header() if start == 0 else b""
                    data = data.ljust(end-start+1, b"x")
                    return httpx.Response(206, headers={"Content-Range": f"bytes {start}-{end}/{f.SIZE}"},
                                          stream=Bytes(data))

                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    native = f.PinnedFixtureAdapter(client, Gate())
                    result = await f.qualify_fixture(native, client)
                    self.assertTrue(all("generator" not in call for call in meta))
                    self.assertEqual(meta[0]["titles"], f.TITLE)
                    self.assertIn("sha1", meta[0]["iiprop"])
                    self.assertEqual(result["devicePlayback"], "not_tested")
                    self.assertNotIn("https://", str(result))
                    if fault in ("checksum", "size", "rights"):
                        self.assertEqual(media, [])
                        self.assertEqual(result["outcome"], "failed")
                    elif fault == "forbidden":
                        self.assertEqual(len(media), 1)
                        self.assertEqual(result["failureCode"], "range_http_403")
                        self.assertEqual(result["range"], "not_tested")
                    elif fault == "redirect":
                        self.assertEqual(len(media), 1)
                        self.assertEqual(result["media"], "failed")
                    elif fault == "range":
                        self.assertEqual(len(media), 2)
                        self.assertEqual(result["range"], "failed")
                    else:
                        self.assertEqual(meta[1]["pageids"], "123")
                        self.assertEqual(media, ["bytes=0-65535", "bytes=1048576-1064959"])
                        self.assertEqual(result["outcome"], "qualified_fixture")

    async def test_arbitrary_native_lookup_rejected_before_network(self):
        def fail(_):
            raise AssertionError("network must not be called")
        async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as client:
            adapter = f.PinnedFixtureAdapter(client, Gate())
            for params in ({"titles":"File:Other.flac"}, {"pageids":"123"}, {"generator":"search"}):
                with self.assertRaises(f.FixtureRejected):
                    await adapter._pages(params)

    async def test_public_route_rejects_parameters_and_cooldown(self):
        def req(query=b""):
            return Request({"type":"http","method":"GET","path":"/discovery/qualification/cc0",
                            "query_string":query,"headers":[]})
        with patch.object(discovery, "_fixture_next_at", 0), patch.object(
                discovery, "qualify_fixture", new=AsyncMock(return_value={"outcome":"qualified_fixture"})) as qualify:
            with self.assertRaises(HTTPException) as invalid:
                await discovery.discovery_cc0_qualification(req(b"url=other"))
            self.assertEqual(invalid.exception.status_code, 400)
            qualify.assert_not_awaited()
            await discovery.discovery_cc0_qualification(req())
            with self.assertRaises(HTTPException) as limited:
                await discovery.discovery_cc0_qualification(req())
            self.assertEqual(limited.exception.status_code, 429)
            qualify.assert_awaited_once()


class DeploymentFixtureTests(unittest.TestCase):
    def test_exact_revision_precedes_one_scoped_call(self):
        for fresh in (True, False):
            paths = []
            def handler(req):
                paths.append(req.url.path)
                if req.url.path == "/healthz":
                    return httpx.Response(200, json={"status":"ok", "deploymentRevision":"a"*40 if fresh else "b"*40})
                if req.url.path == "/discovery/manifest.json":
                    return httpx.Response(200, json={"id":"org.myaudiosources.discovery",
                        "resources":["search","stream"], "searchMetadata":True})
                self.assertEqual(req.url.path, "/discovery/qualification/cc0")
                return httpx.Response(200,json={"scope":f.SCOPE,"outcome":"qualified_fixture",
                    "nativeLookup":"verified","resolution":"verified","media":"verified_flac",
                    "range":"range_supported","sampleRate":44100,"bitDepth":16,"channels":2,
                    "devicePlayback":"not_tested"})
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                report = check(client, "a"*40, attempts=1)
            self.assertEqual(paths, ["/healthz","/discovery/manifest.json",
                                    "/discovery/qualification/cc0"] if fresh else ["/healthz"])
            self.assertEqual(report["outcome"], "qualified_fixture" if fresh else "failed")

    def test_scoped_failure_reports_only_allowlisted_reason(self):
        for reason, expected in (("range_http_403", "range_http_403"),
                                  ("range_contract_mismatch", "range_contract_mismatch"),
                                  ("https://private.invalid/token", "unknown_fixture_failure")):
            def handler(req):
                if req.url.path == "/healthz":
                    return httpx.Response(200, json={"status":"ok","deploymentRevision":"a"*40})
                if req.url.path.endswith("manifest.json"):
                    return httpx.Response(200,json={"id":"org.myaudiosources.discovery",
                        "resources":["search","stream"],"searchMetadata":True})
                return httpx.Response(503,json={"detail":{"scope":f.SCOPE,"nativeLookup":"verified",
                    "resolution":"verified","media":"failed","range":"not_tested","failureCode":reason}})
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                report = check(client,"a"*40,attempts=1)
            self.assertEqual(report["fixtureFailureCode"],expected)
            self.assertEqual(report["media"],"failed")
            self.assertNotIn("private.invalid",str(report))
