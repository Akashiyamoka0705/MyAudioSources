"""Typed transport diagnostics and strict search response envelopes."""
import socket
import ssl
import unittest
from pathlib import Path

import httpx
import yaml

from audio_engine.audius import AudiusSourceAdapter
from audio_engine.core import SearchRequest
from audio_engine.internet_archive import InternetArchiveSourceAdapter, InternetArchiveError
from audio_engine.registry import SourceRegistry
from audio_engine.search_diagnostics import classify_search_error, public_source_search


class SearchTransportTests(unittest.IsolatedAsyncioTestCase):
    def test_fixed_categories_through_wrapped_causes(self):
        for exc, expected in (
            (httpx.ConnectError("private"), "connection_error"),
            (httpx.RemoteProtocolError("private"), "protocol_error"),
            (httpx.ReadError("private"), "read_error"),
            (httpx.WriteError("private"), "write_error"),
            (httpx.ProxyError("private"), "proxy_error"),
            (httpx.DecodingError("private"), "invalid_response"),
            (httpx.ReadTimeout("private"), "timeout"),
        ):
            with self.subTest(expected=expected):
                wrapped = InternetArchiveError("internet_archive_request_failed")
                wrapped.__cause__ = exc
                self.assertEqual(classify_search_error(wrapped), expected)
                self.assertEqual(public_source_search([{
                    "sourceId": "internet-archive", "status": "search_error",
                    "failureCode": expected, "url": "private",
                }])[0]["failureCode"], expected)

    def test_dns_and_tls_use_exception_types_not_text(self):
        for cause, expected in (
            (socket.gaierror(-2, "private-domain"), "dns_error"),
            (ssl.SSLCertVerificationError("private-cert"), "tls_error"),
        ):
            err = httpx.ConnectError("private")
            err.__cause__ = cause
            self.assertEqual(classify_search_error(err), expected)
        self.assertEqual(classify_search_error(httpx.ConnectError("DNS TLS certificate")), "connection_error")

    async def test_archive_protocol_failure_is_not_empty_and_no_retry(self):
        requests = []
        def handler(request):
            requests.append(request)
            raise httpx.RemoteProtocolError("https://private.invalid/secret")
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            registry = SourceRegistry()
            registry.register(InternetArchiveSourceAdapter(client))
            report = (await registry.find_best_audio(SearchRequest("private query")))["discoveryReport"]
        self.assertEqual(len(requests), 1)
        self.assertEqual(report["pipelineStatus"], "failed")
        self.assertEqual(report["sourceSearch"], [{
            "sourceId": "internet-archive", "status": "search_error", "failureCode": "protocol_error",
        }])
        self.assertNotIn("private", str(report))

    async def test_empty_envelope_is_distinct_from_malformed_response(self):
        for adapter, valid in (
            (AudiusSourceAdapter, {"data": []}),
            (InternetArchiveSourceAdapter, {"response": {"docs": []}}),
        ):
            for payload, state, code in (
                (valid, "completed_without_qualified_sources", None),
                ({}, "failed", "invalid_response"),
                ({"error": "private"}, "failed", "invalid_response"),
            ):
                async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, json=payload))) as client:
                    registry = SourceRegistry()
                    registry.register(adapter(client))
                    report = (await registry.find_best_audio(SearchRequest("song")))["discoveryReport"]
                self.assertEqual(report["pipelineStatus"], state)
                self.assertEqual(report["sourceSearch"][0].get("failureCode"), code)
                self.assertNotIn("private", str(report))

    def test_no_branch_push_production_probe(self):
        root = Path(__file__).resolve().parents[1] / ".github" / "workflows"
        gateway = yaml.load((root / "gateway-smoke.yml").read_text(), Loader=yaml.BaseLoader)
        endpoint = yaml.load((root / "discovery-rechord-endpoint-smoke.yml").read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(gateway["on"]["push"]["branches"], ["main"])
        self.assertEqual(endpoint["on"]["workflow_run"]["branches"], ["main"])
        self.assertEqual(endpoint["on"]["schedule"][0]["cron"], "23 */6 * * *")
