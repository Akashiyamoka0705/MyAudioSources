"""Synthetic ASGI boundary tests; no sockets, real credentials or Drive."""
import asyncio
import hashlib
import json
import unittest
from unittest.mock import Mock, patch

from addon_server.agent_http_contract import (
    build_test_app, HEALTH_PATH, CATALOG_PATH, MAX_EVENTS,
)
from addon_server.agent_identity import AgentIdentityStore, MAX_BODY
from addon_server.audius_catalog import snapshot_bytes
from addon_server.catalog_replica_read import CatalogReplicaReader
from test_agent_relay import NOW, TOKEN, WINDOWS, report, encode

CATALOG = "fixture-catalog-" + "c" * 32


class HttpContractTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.identity = AgentIdentityStore(windows_token=WINDOWS, linux_token=TOKEN)
        self.replica = CatalogReplicaReader(catalog_token=CATALOG,
                                             windows_token=WINDOWS, linux_token=TOKEN)
        self.data = snapshot_bytes([], 1, "2026-01-01T00:00:00Z")
        self.digest = hashlib.sha256(self.data).hexdigest()
        self.latest = Mock(return_value=(self.data, {
            "revision": 1, "sha256": self.digest, "record_count": 0,
            "recovered_previous": False,
        }))
        self.app = self.build(True)

    def build(self, enabled=False):
        return build_test_app(identity=self.identity, replica=self.replica,
                              latest=self.latest, clock=lambda: NOW, enabled=enabled)

    async def request(self, *, path=HEALTH_PATH, method="POST", token=TOKEN,
                      raw=None, events=None, extra=(), scope=None, app=None, receive=None):
        headers = [(b"authorization", ("Bearer " + token).encode())] if token else []
        if method == "POST":
            headers += [(b"content-type", b"application/json")]
        headers += list(extra)
        raw = encode(report()) if raw is None and method == "POST" else raw or b""
        req = {"type": "http", "path": path, "raw_path": path.encode(),
               "method": method, "scheme": "https", "headers": headers, "query_string": b""}
        req.update(scope or {})
        source = iter(events if events is not None else [
            {"type": "http.request", "body": raw, "more_body": False}
        ])
        calls = []
        async def next_event():
            return next(source)
        async def send(event):
            calls.append(event)
        await (app or self.app)(req, receive or next_event, send)
        self.assertEqual(len(calls), 2)
        return calls[0]["status"], dict(calls[0]["headers"]), calls[1]["body"]

    async def test_disabled_default_never_reads_body_or_store(self):
        async def forbidden():
            self.fail("disabled app read body")
        status, _, body = await self.request(app=self.build(), receive=forbidden)
        self.assertEqual((status, body), (503, b""))
        self.latest.assert_not_called()

    async def test_health_success_and_windows_independence(self):
        self.identity.accept("windows", "Bearer " + WINDOWS, encode(report()), now=NOW)
        previous = self.identity.status("windows", now=NOW)
        status, headers, raw = await self.request()
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw), {"accepted": True, "received_at": NOW.isoformat()})
        self.assertEqual(headers[b"cache-control"], b"no-store")
        self.assertEqual(self.identity.status("windows", now=NOW), previous)
        self.assertEqual((await self.request())[0], 409)
        self.latest.assert_not_called()

    async def test_only_linux_token_and_approved_version(self):
        for token in (WINDOWS, CATALOG, "wrong", None):
            self.assertEqual((await self.request(token=token))[0], 401)
        self.assertEqual((await self.request(raw=encode(report(agent_version="0.3.0"))))[0], 400)
        self.assertEqual(self.identity.status("linux", now=NOW)["state"], "not_seen")

    async def test_replica_is_authenticated_read_only(self):
        for token in (WINDOWS, TOKEN, None):
            self.assertEqual((await self.request(path=CATALOG_PATH, method="GET", token=token))[0], 401)
        self.latest.assert_not_called()
        status, headers, data = await self.request(path=CATALOG_PATH, method="GET", token=CATALOG)
        self.assertEqual((status, data), (200, self.data))
        self.assertEqual(headers[b"x-catalog-sha256"], self.digest.encode())
        self.latest.assert_called_once_with()

    async def test_no_windows_status_docs_aliases_or_write_paths(self):
        for path in ("/agent/heartbeat", "/agent/status", "/docs", HEALTH_PATH + "/",
                     CATALOG_PATH + "/upload"):
            self.assertEqual((await self.request(path=path))[0], 404)
        self.assertEqual((await self.request(path=CATALOG_PATH))[0], 405)
        self.assertEqual((await self.request(method="GET"))[0], 405)
        self.latest.assert_not_called()

    async def test_no_query_raw_path_alias_or_plain_http(self):
        for scope in ({"query_string": b"target=private"}, {"raw_path": b"/agent/linux/%68eartbeat"},
                      {"scheme": "http"}):
            self.assertEqual((await self.request(scope=scope))[0], 400)

    async def test_streamed_body_limit_and_declared_length(self):
        events = [{"type": "http.request", "body": b"x" * MAX_BODY, "more_body": True},
                  {"type": "http.request", "body": b"x"}]
        self.assertEqual((await self.request(events=events))[0], 413)
        self.assertEqual((await self.request(extra=[(b"content-length", str(MAX_BODY+1).encode())]))[0], 413)
        for size in (b"0", b"-1", b"bad"):
            self.assertEqual((await self.request(extra=[(b"content-length", size)]))[0], 400)
        raw = encode(report())
        events = [{"type": "http.request", "body": raw[:10], "more_body": True},
                  {"type": "http.request", "body": raw[10:]}]
        self.assertEqual((await self.request(events=events, extra=[(b"content-length", str(len(raw)).encode())]))[0], 200)

    async def test_reject_duplicate_headers_and_content_encoding(self):
        for extra in ([(b"authorization", b"Bearer another")],
                      [(b"content-length", b"0"), (b"content-length", b"0")],
                      [(b"content-type", b"application/json")]):
            self.assertEqual((await self.request(extra=extra))[0], 400)
        self.assertEqual((await self.request(extra=[(b"content-encoding", b"gzip")]))[0], 415)
        self.assertEqual((await self.request(scope={"headers": []}))[0], 415)

    async def test_reject_get_body_and_abort(self):
        result = await self.request(path=CATALOG_PATH, method="GET", token=CATALOG, raw=b"x")
        self.assertEqual(result[0], 413)
        self.latest.assert_not_called()
        self.assertEqual((await self.request(events=[{"type": "http.disconnect"}]))[0], 400)
        events = [{"type": "http.request", "body": b"", "more_body": True}] * MAX_EVENTS
        self.assertEqual((await self.request(events=events))[0], 400)

    async def test_body_deadline_and_sanitized_failure(self):
        async def slow():
            await asyncio.sleep(10)
        with patch("addon_server.agent_http_contract.BODY_TIMEOUT", 0.01):
            self.assertEqual((await self.request(receive=slow))[0], 408)
        self.latest.side_effect = OSError("private credential")
        status, _, raw = await self.request(path=CATALOG_PATH, method="GET", token=CATALOG)
        self.assertEqual((status, raw), (503, b""))
        self.assertEqual(self.identity.status("linux", now=NOW)["state"], "not_seen")
