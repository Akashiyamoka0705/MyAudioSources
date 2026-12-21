import unittest

import httpx

from scripts.catalog_connectivity_probe import probe, COMMONS_API, COMMONS_PARAMS, SEARCH_URL, ARCHIVE_PARAMS


class CatalogConnectivityProbeTests(unittest.IsolatedAsyncioTestCase):
    async def test_commons_api_error_sanitized(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json={"error": {
                    "code": "search-error", "info": "https://example.invalid/secret"}}))) as client:
            result = await probe(client, "wikimedia-commons", COMMONS_API, COMMONS_PARAMS)
        self.assertEqual(result, {"source": "wikimedia-commons", "http_status": 200,
                                  "status": "api_error", "error_code": "search-error"})

    async def test_rate_limit_is_not_retried(self):
        requests = []
        def handler(req):
            requests.append(req)
            return httpx.Response(429, headers={"Retry-After": "3600"})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await probe(client, "internet-archive", SEARCH_URL, ARCHIVE_PARAMS)
        self.assertEqual(len(requests), 1)
        self.assertEqual(result["http_status"], 429)
        self.assertTrue(result["retry_after_present"])

    async def test_valid_empty_and_invalid_are_distinct(self):
        for payload, expected in (({"response": {"docs": []}}, "ok"), ({}, "invalid_response")):
            async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, json=payload))) as client:
                result = await probe(client, "internet-archive", SEARCH_URL, ARCHIVE_PARAMS)
            self.assertEqual(result["status"], expected)

    async def test_redirect_not_followed_and_no_url_in_result(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda req: httpx.Response(302, headers={"Location": "https://example.invalid/private"}))) as client:
            result = await probe(client, "internet-archive", SEARCH_URL, ARCHIVE_PARAMS)
        self.assertEqual(result["http_status"], 302)
        self.assertNotIn("private", str(result))

    async def test_simple_search_response_and_unknown_error_codes(self):
        for payload, expected in (
                ({"query": {"search": [{"pageid": 1}]}}, "ok"),
                ({"error": {"code": "https://example.invalid/private"}}, "api_error")):
            async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, json=payload))) as client:
                result = await probe(client, "wikimedia-commons", COMMONS_API, {"list": "search"})
            self.assertEqual(result["status"], expected)
            self.assertNotIn("private", str(result))
