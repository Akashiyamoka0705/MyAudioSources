"""Regression tests for confirmed CirrusSearch overload."""
import unittest
from pathlib import Path
import httpx
import yaml

from audio_engine.core import SearchRequest
from audio_engine.search_diagnostics import classify_search_error
from audio_engine.wikimedia import WikimediaSourceAdapter, WikimediaError, _SearchCooldown, _retry_after


class Gate:
    def __init__(self):
        self.seconds = None
    async def enter(self):
        pass
    def cooldown(self, seconds=60):
        self.seconds = seconds


class CommonsOverloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_busy_blocks_search_but_not_native_metadata_and_never_retries(self):
        calls = []
        def handler(req):
            calls.append(req.url.params)
            if "generator" in req.url.params:
                return httpx.Response(200, headers={"Retry-After":"900"},
                    json={"error":{"code":"cirrussearch-too-busy-error","info":"private"}})
            return httpx.Response(200,json={"query":{"pages":[]}})
        cooldown = _SearchCooldown()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = WikimediaSourceAdapter(client, Gate(), search_cooldown=cooldown)
            with self.assertRaisesRegex(WikimediaError, "commons_search_busy") as caught:
                await adapter.search(SearchRequest("Goldberg Variations",browse=True))
            self.assertEqual(classify_search_error(caught.exception),"upstream_unavailable")
            with self.assertRaisesRegex(WikimediaError,"commons_search_cooldown") as blocked:
                await adapter.search(SearchRequest("Goldberg Variations",browse=True))
            self.assertEqual(classify_search_error(blocked.exception),"local_budget")
            self.assertEqual(await adapter._pages({"pageids":"123"}),[])
        self.assertEqual(len(calls),2)

    async def test_whole_api_retry_after(self):
        gate = Gate()
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda req: httpx.Response(429,headers={"Retry-After":"600"}))) as client:
            adapter = WikimediaSourceAdapter(client, gate, search_cooldown=_SearchCooldown())
            with self.assertRaises(WikimediaError):
                await adapter.search(SearchRequest("song",browse=True))
        self.assertEqual(gate.seconds,600)

    async def test_maxlag_is_classified_without_leaking_payload(self):
        gate = Gate()
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda req: httpx.Response(200,json={"error":{"code":"maxlag","info":"secret"}}))) as client:
            adapter = WikimediaSourceAdapter(client, gate, search_cooldown=_SearchCooldown())
            with self.assertRaisesRegex(WikimediaError,"commons_api_maxlag") as caught:
                await adapter.search(SearchRequest("song",browse=True))
        self.assertEqual(classify_search_error(caught.exception),"upstream_unavailable")
        self.assertEqual(gate.seconds,60)

    def test_retry_after_and_manual_live_qualification(self):
        self.assertEqual(_retry_after("900",300),900)
        self.assertEqual(_retry_after("invalid",300),300)
        path=Path(__file__).resolve().parents[1]/".github"/"workflows"/"wikimedia-flac-smoke.yml"
        self.assertEqual(set(yaml.load(path.read_text(), Loader=yaml.BaseLoader)["on"]),{"workflow_dispatch"})
