"""Alternate IETF spoken fixture: strict pinned metadata, no network."""
import unittest

import httpx

from addon_server import discovery_testbench as fixture


class AlternateFixtureTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_pins_and_bounded_requests(self):
        for fault, calls in ((None, 4), ("commit", 1), ("rights", 2), ("size", 2),
                             ("deny", 3), ("redirect", 3), ("ignored", 3), ("seek", 4)):
            with self.subTest(fault=fault):
                seen = []
                def handler(req):
                    seen.append(str(req.url))
                    if req.url.host == "api.github.com":
                        if "commits" in req.url.path:
                            return httpx.Response(200, json={"sha": fixture.COMMIT,
                                "tree": {"sha": "wrong" if fault == "commit" else fixture.TREE}})
                        self.assertIn(fixture.TREE, req.url.path)
                        rows = [{"path": path, "sha": sha, "size": size,
                                 "type": "blob", "mode": "100644"}
                                for path, (sha, size) in fixture.ENTRIES.items()]
                        if fault == "rights":
                            rows[0]["sha"] = "changed"
                        if fault == "size":
                            rows[-1]["size"] += 1
                        return httpx.Response(200, json={"sha": fixture.TREE, "truncated": False, "tree": rows})
                    self.assertEqual(str(req.url), fixture.RAW)
                    start, end = map(int, req.headers["Range"][6:].split("-"))
                    self.assertIn((start, end), ((0, 4095), (16384, 20479)))
                    if fault == "deny":
                        return httpx.Response(403)
                    if fault == "redirect":
                        return httpx.Response(302, headers={"Location": "https://unapproved.invalid"})
                    if fault == "ignored" or (fault == "seek" and start):
                        return httpx.Response(200)
                    packed = (44100 << 44) | (2 << 41) | (15 << 36) | 176400
                    prefix = (b"fLaC" + bytes([0x80, 0, 0, 34]) + bytes(10)
                              + packed.to_bytes(8, "big") + bytes(16)) if not start else b""
                    data = prefix.ljust(end-start+1, b"x")
                    return httpx.Response(206, headers={
                        "Content-Range": f"bytes {start}-{end}/{fixture.SIZE}"},
                        stream=httpx.ByteStream(data))
                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    result = await fixture.qualify_testbench(client)
                self.assertEqual(len(seen), calls)
                self.assertEqual(result["outcome"], "qualified_external_testbench" if fault is None else "failed")
                self.assertEqual(result["devicePlayback"], "not_tested")
                self.assertNotIn("https://", str(result))
                if fault is None:
                    self.assertEqual(result["durationVerification"], "not_independently_verified")
                if fault == "deny":
                    self.assertEqual(result["failureCode"], "range_http_403")
                    self.assertEqual(result["range"], "not_tested")

    async def test_scope_cannot_be_changed(self):
        def forbidden(_):
            raise AssertionError("No arbitrary request allowed")
        async with httpx.AsyncClient(transport=httpx.MockTransport(forbidden)) as client:
            with self.assertRaises(fixture.FixtureRejected):
                await fixture._metadata(client, "other")
