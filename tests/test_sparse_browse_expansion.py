import asyncio
from dataclasses import replace
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from addon_server.unified import Unified
from audio_engine.core import SearchRequest


def row(n, artist="Example Band"):
    return {"id": f"serein.primary.{n}", "title": f"Track {n}", "artist": artist}


class SparseBrowseExpansionTests(unittest.IsolatedAsyncioTestCase):
    def gateway(self, search):
        return Unified(search, AsyncMock(), lambda: [
            SimpleNamespace(provider="serein", instance="primary")])

    def request(self):
        return SearchRequest("Example Band", browse=True, browse_kind="artist",
                             browse_leads=("Track 2 Example Band",), strict_identity=True)

    async def test_expands_and_filters(self):
        search = AsyncMock(side_effect=[
            {"tracks": [row(1)]},
            {"tracks": [row(1), row(2), row(3, "Unrelated")]}])
        rows, failures = await self.gateway(search)._known(self.request(), "", "")
        self.assertEqual([r[0]["id"] for r in rows], ["serein.primary.2", "serein.primary.1"])
        self.assertEqual(failures, 0)
        self.assertEqual(search.await_count, 2)

    async def test_timeout_preserves_initial(self):
        async def search(**kwargs):
            if kwargs["q"] == "Example Band":
                return {"tracks": [row(1)]}
            await asyncio.sleep(2)
        rows, failures = await self.gateway(search)._known(self.request(), "", "")
        self.assertEqual(len(rows), 1)
        self.assertEqual(failures, 0)

    async def test_exact_recording_does_not_expand(self):
        search = AsyncMock(return_value={"tracks": [row(1)]})
        req = SearchRequest("Track 1", title="Track 1", artist="Example Band",
                            strict_identity=True)
        rows, _ = await self.gateway(search)._known(req, "", "")
        self.assertEqual(len(rows), 1)
        self.assertEqual(search.await_count, 1)

    async def test_sufficient_results_do_not_expand(self):
        search = AsyncMock(return_value={"tracks": [row(i) for i in range(20)]})
        rows, _ = await self.gateway(search)._known(self.request(), "", "")
        self.assertEqual(len(rows), 20)
        self.assertEqual(search.await_count, 1)

    async def test_near_deadline_skips_optional_expansion(self):
        search = AsyncMock(return_value={"tracks": [row(1)]})
        deadline = asyncio.get_running_loop().time() + 0.5
        rows, failures = await self.gateway(search)._known(
            self.request(), "", "", deadline=deadline)
        self.assertEqual(len(rows), 1)
        self.assertEqual(failures, 0)
        self.assertEqual(search.await_count, 1)

    async def test_browse_inspects_candidates_beyond_legacy_cap(self):
        search = AsyncMock(return_value={"tracks":
            [row(i, "Unrelated") for i in range(30)] +
            [row(i) for i in range(30, 60)] + [row(60)]})
        rows, _ = await self.gateway(search)._known(self.request(), "", "")
        self.assertEqual(len(rows), 30)
        self.assertEqual(rows[0][0]["id"], "serein.primary.30")
        self.assertEqual(search.await_count, 1)
        self.assertEqual(search.await_args.kwargs["candidate_limit"], 60)

    async def test_ten_results_expand_using_missing_lead(self):
        search = AsyncMock(side_effect=[
            {"tracks": [row(i) for i in range(10)]},
            {"tracks": [row(11)]}])
        req = replace(self.request(), browse_leads=(
            "Example Band", "TRACK 2 example band", "Track 11 Example Band"))
        rows, _ = await self.gateway(search)._known(req, "", "")
        self.assertEqual(len(rows), 11)
        self.assertEqual(search.await_count, 2)
        self.assertEqual(search.await_args.kwargs["q"], "Track 11 Example Band")

    async def test_no_missing_lead_skips_lookup(self):
        search = AsyncMock(return_value={"tracks": [row(2)]})
        rows, _ = await self.gateway(search)._known(self.request(), "", "")
        self.assertEqual(len(rows), 1)
        self.assertEqual(search.await_count, 1)

    async def test_catalog_corroboration_breaks_relevance_ties(self):
        search = AsyncMock(return_value={"tracks": [row(1), row(2), row(3)]})
        rows, _ = await self.gateway(search)._known(self.request(), "", "")
        self.assertEqual([r[0]["id"] for r in rows],
                         ["serein.primary.2", "serein.primary.1", "serein.primary.3"])
        self.assertEqual(search.await_count, 1)

    async def test_no_catalog_leads_preserves_provider_order(self):
        search = AsyncMock(return_value={"tracks": [row(3), row(1), row(2)]})
        req = replace(self.request(), browse_leads=())
        rows, _ = await self.gateway(search)._known(req, "", "")
        self.assertEqual([r[0]["id"] for r in rows],
                         ["serein.primary.3", "serein.primary.1", "serein.primary.2"])

    async def test_single_response_preserves_browse_cap_and_order(self):
        search = AsyncMock(return_value={"tracks": [row(i) for i in range(35)]})
        gateway = self.gateway(search)
        req = replace(self.request(), browse_leads=())
        rows, failures = await gateway._known(req, "", "")
        result = gateway._known_rows(rows, req, "", "")
        self.assertEqual(failures, 0)
        self.assertEqual(set(result), {"tracks"})
        self.assertEqual(len(result["tracks"]), 30)
        self.assertEqual([r["title"] for r in result["tracks"]],
                         [f"Track {i}" for i in range(30)])
        self.assertEqual(search.await_count, 1)

    async def test_unverified_popularity_cannot_override_browse_order(self):
        payload = {"tracks": [
            dict(row(1), popularity=0, playcount=0),
            dict(row(2), popularity=1, playcount=1),
            dict(row(3), popularity=999999, playcount=999999),
            dict(row(4, "Unrelated"), popularity=9999999, playcount=9999999),
        ]}
        search = AsyncMock(return_value=payload)
        gateway = self.gateway(search)
        for _ in range(2):
            rows, failures = await gateway._known(self.request(), "", "")
            self.assertEqual(failures, 0)
            self.assertEqual([r[0]["id"] for r in rows],
                             ["serein.primary.2", "serein.primary.1", "serein.primary.3"])
        self.assertEqual(search.await_count, 2)
