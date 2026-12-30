import asyncio
import unittest
from unittest.mock import AsyncMock,patch
from types import SimpleNamespace

from fastapi import HTTPException
from audio_engine.core import Candidate,SearchRequest
from addon_server.unified import Unified,ORDER,Entry
from addon_server import discovery

def req(**kwargs):
    return SearchRequest("Track Artist",title="Track",artist="Artist",strict_identity=True,**kwargs)

def item():
    c=Candidate("audius","Audius","discovery","native","Track","Artist","",180)
    c.evidence.update(stream_probe="range_supported",integrity="verified_flac",sample_rate=96000,bit_depth=24)
    return c

def known_row(provider="serein",instance="primary",title="Track",**kwargs):
    return dict(id=f"{provider}.{instance}.native",title=title,artist="Artist",duration=180,**kwargs)

def context():
    return SimpleNamespace(client=SimpleNamespace(host="test-unified"))

def config():
    return [SimpleNamespace(provider=p,instance=i) for p,i in ORDER]

class UnifiedTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.known=AsyncMock()
        self.resolver=AsyncMock()
        self.verifier=AsyncMock(return_value={"status":"unverified","reason":"test"})
        self.service=Unified(self.known,self.resolver,config,media_verifier=self.verifier)
        self.rate=patch.object(discovery,"_enforce_search_rate_limit")
        self.rate.start()
        self.addCleanup(self.rate.stop)

    async def test_discovery_wins_without_spending_provider_searches(self):
        with patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[known_row(audioQuality="LOSSLESS")]})), \
             patch.object(discovery,"_get_cached_candidate",return_value=item()):
            result=await self.service.search(context(),req(),"lossless","")
        self.assertEqual(result["tracks"][0]["sourceTier"],"discovery")
        self.assertEqual(len(result["tracks"][0]["id"]),32)
        self.known.assert_not_awaited()

    async def test_slow_discovery_does_not_block_qualified_fallback(self):
        stopped=asyncio.Event()
        async def slow(*args,**kwargs):
            try:
                await asyncio.sleep(10)
            finally:
                stopped.set()
        async def fallback(**kwargs):
            self.assertTrue(stopped.is_set())
            return {"tracks":[known_row()]}
        self.known.side_effect=fallback
        self.known.return_value={"tracks":[known_row()]}
        with patch.object(discovery,"search_discovery",side_effect=slow), \
             patch("addon_server.unified.DISCOVERY_BUDGET",0.02):
            found=await asyncio.wait_for(self.service.search(context(),req(),"LOSSLESS",""),0.5)
        self.assertEqual(found["tracks"][0]["sourceTier"],"known_provider")
        self.known.assert_awaited_once()

    async def test_discovery_finishes_before_any_curated_search(self):
        async def slower(*args,**kwargs):
            await asyncio.sleep(0.03)
            return {"tracks":[known_row(audioQuality="LOSSLESS")]}
        self.known.return_value={"tracks":[known_row()]}
        with patch.object(discovery,"search_discovery",side_effect=slower), \
             patch.object(discovery,"_get_cached_candidate",return_value=item()), \
             patch("addon_server.unified.DISCOVERY_BUDGET",0.1):
            found=await self.service.search(context(),req(),"LOSSLESS","")
        self.assertEqual(found["tracks"][0]["sourceTier"],"discovery")
        self.known.assert_not_awaited()

    async def test_duplicate_inflight_searches_share_one_lookup(self):
        started=asyncio.Event()
        release=asyncio.Event()
        async def blocked(**kwargs):
            started.set()
            await release.wait()
            return {"tracks":[known_row()]}
        self.known.side_effect=blocked
        with patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[]})):
            first=asyncio.create_task(self.service.search(context(),req(),"",""))
            await started.wait()
            second=asyncio.create_task(self.service.search(context(),req(),"",""))
            await asyncio.sleep(0)
            first.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await first
            release.set()
            result=await second
        self.assertEqual(result["tracks"][0]["sourceTier"],"known_provider")
        self.known.assert_awaited_once()

    async def test_global_deadline_reports_unavailable_not_empty(self):
        async def slow(*args,**kwargs):
            await asyncio.sleep(10)
        self.known.side_effect=slow
        with patch.object(discovery,"search_discovery",side_effect=slow), \
             patch("addon_server.unified.SEARCH_BUDGET",0.05), \
             patch("addon_server.unified.DISCOVERY_BUDGET",0.01):
            with self.assertRaises(HTTPException) as exc:
                await asyncio.wait_for(self.service.search(context(),req(),"",""),0.5)
        self.assertEqual(exc.exception.status_code,503)
        self.known.side_effect=None
        self.known.return_value={"tracks":[known_row()]}
        with patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[]})):
            found=await self.service.search(context(),req(),"","")
        self.assertEqual(found["tracks"][0]["sourceTier"],"known_provider")

    async def test_lossy_discovery_does_not_block_lossless_fallback(self):
        self.known.return_value={"tracks":[known_row()]}
        with patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[known_row(audioQuality="LOSSY")]})), \
             patch.object(discovery,"_get_cached_candidate",return_value=item()):
            result=await self.service.search(context(),req(),"LOSSLESS","")
        self.assertEqual(result["tracks"][0]["sourceTier"],"known_provider")
        self.known.assert_awaited_once()
        self.assertEqual(self.known.await_args.kwargs["quality"],"LOSSLESS")

    async def test_provider_order_and_identity_mismatch(self):
        self.known.side_effect=[{"tracks":[known_row(title="Wrong track")]},
                                {"tracks":[known_row(instance="alternate",title="Track (Preview)")]},
                                {"tracks":[known_row("muzo")]}]
        with patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[]})):
            result=await self.service.search(context(),req(),"","")
        self.assertEqual(result["tracks"][0]["source"],"muzo.primary")
        self.assertEqual([(c.kwargs["provider"],c.kwargs["instance"]) for c in self.known.await_args_list],list(ORDER))

    async def test_atmos_does_not_query_discovery(self):
        self.known.return_value={"tracks":[known_row()]}
        with patch.object(discovery,"search_discovery",AsyncMock()) as d:
            await self.service.search(context(),req(),"","true")
        d.assert_not_awaited()
        self.assertEqual(self.known.await_args.kwargs["atmos"],"true")

    async def test_failed_discovery_resolves_exact_recording_via_known_only(self):
        self.known.return_value={"tracks":[known_row()]}
        self.resolver.return_value={"url":"https://cdn.example/audio","format":"flac","audioQuality":"LOSSLESS"}
        with patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[known_row(audioQuality="LOSSLESS")]})), \
             patch.object(discovery,"_get_cached_candidate",return_value=item()), \
             patch.object(discovery,"discovery_stream",AsyncMock(side_effect=HTTPException(502,"failed"))):
            result=await self.service.search(context(),req(),"","")
            payload=await self.service.stream(result["tracks"][0]["id"],"","")
        self.assertEqual(payload["sourceTier"],"known_provider")
        self.assertEqual(payload["qualityEvidence"],"provider_reported")
        self.assertEqual(self.known.await_args.kwargs["quality"],"LOSSLESS")

    async def test_known_stream_cannot_silently_downgrade(self):
        self.known.side_effect=[{"tracks":[known_row()]},{"tracks":[]},{"tracks":[]}]
        self.resolver.return_value={"url":"https://cdn.example/audio","format":"mp3","audioQuality":"LOSSY"}
        with patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[]})):
            found=await self.service.search(context(),req(),"LOSSLESS","")
            with self.assertRaises(HTTPException) as error:
                await self.service.stream(found["tracks"][0]["id"],"","")
        self.assertEqual(error.exception.status_code,502)

    async def test_unsupported_identity_cannot_bypass_filters(self):
        self.known.return_value={"tracks":[known_row()]}
        with patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[]})):
            rows=await self.service.search(context(),req(isrc="USAAA1234567"),"","")
        self.assertEqual(rows,{"tracks":[]})

    async def test_p2_n4_expired_token_requires_new_search(self):
        self.known.return_value={"tracks":[known_row()]}
        with patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[]})):
            found=await self.service.search(context(),req(),"LOSSLESS","")
        token=found["tracks"][0]["id"]
        entry,_=self.service.entries[token]
        self.service.entries[token]=(entry,0)
        self.known.reset_mock()
        with self.assertRaises(HTTPException) as error:
            await self.service.stream(token,"","")
        self.assertEqual(error.exception.status_code,404)
        self.known.assert_not_awaited()
        self.resolver.assert_not_awaited()

    async def test_p2_n4_failed_resolver_continues_in_provider_order(self):
        self.known.side_effect=[{"tracks":[known_row()]},
                                {"tracks":[known_row(instance="alternate")]},
                                {"tracks":[known_row("muzo")]}]
        self.resolver.side_effect=[HTTPException(404,"stale"),
                                   HTTPException(502,"unavailable"),
                                   {"url":"https://cdn.example/audio","format":"flac","audioQuality":"LOSSLESS"}]
        with patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[]})):
            found=await self.service.search(context(),req(),"LOSSLESS","")
            result=await self.service.stream(found["tracks"][0]["id"],"","")
        self.assertEqual(result["sourceTier"],"known_provider")
        self.assertEqual([c.args[0] for c in self.resolver.await_args_list],
                         ["serein.primary.native","serein.alternate.native","muzo.primary.native"])
        self.assertTrue(all(c.kwargs["quality"]=="LOSSLESS" for c in self.resolver.await_args_list))

    async def test_p2_n4_lost_range_rejects_discovery_and_wrong_identity(self):
        self.known.return_value={"tracks":[known_row(title="Different recording")]}
        with patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[known_row(audioQuality="LOSSLESS")]})), \
             patch.object(discovery,"_get_cached_candidate",return_value=item()), \
             patch.object(discovery,"discovery_stream",AsyncMock(return_value={
                 "audioQuality":"LOSSLESS","rangeSupport":"range_ignored"})):
            found=await self.service.search(context(),req(),"","")
            with self.assertRaises(HTTPException) as error:
                await self.service.stream(found["tracks"][0]["id"],"","")
        self.assertEqual(error.exception.status_code,502)
        self.resolver.assert_not_awaited()
        self.assertEqual(len(self.known.await_args_list),len(ORDER))

    async def test_guessed_token_rejected_without_provider(self):
        with self.assertRaises(HTTPException):
            await self.service.stream("0"*32,"","")
        self.resolver.assert_not_awaited()

    def test_routes_mounted_separately(self):
        from addon_server.app import app
        paths=set(app.openapi()["paths"])
        for path in ("/manifest.json","/search","/stream/{track_id}","/discovery/manifest.json",
                     "/unified/manifest.json","/unified/search","/unified/stream/{track_id}"):
            self.assertIn(path,paths)

    async def test_http_manifest_and_search_context(self):
        import httpx
        from addon_server.app import app,unified_service
        with patch.object(unified_service,"search",AsyncMock(return_value={"tracks":[]})) as search:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
                manifest=await client.get("/unified/manifest.json")
                response=await client.get("/unified/search",params={"q":"Track Artist","quality":"LOSSLESS"})
        self.assertEqual(manifest.json()["id"],"org.myaudiosources.unified")
        self.assertEqual(response.status_code,200)
        self.assertEqual(search.await_args.args[1].query,"Track Artist")


class AvailabilitySearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_skip_suspended_and_fail_closed(self):
        known = AsyncMock(return_value={"tracks":[known_row("muzo")]})
        service = Unified(known, AsyncMock(), config, availability=lambda: ("muzo.primary",))
        rows, unavailable = await service._known(req(), "", "")
        self.assertEqual(len(rows), 1)
        self.assertEqual(unavailable, 2)
        known.assert_awaited_once()
        self.assertEqual(known.call_args.kwargs["provider"], "muzo")
        known.reset_mock()
        def broken():
            raise RuntimeError("authority unavailable")
        service.availability = broken
        rows, unavailable = await service._known(req(), "", "")
        self.assertEqual((rows, unavailable), ([], 3))
        known.assert_not_awaited()

    async def test_refresh_before_each_provider(self):
        known = AsyncMock(return_value={"tracks":[]})
        accepted = [("serein.primary",)]
        async def search(**kwargs):
            accepted[0] = ("muzo.primary",)
            return {"tracks":[]}
        known.side_effect = search
        service = Unified(known, AsyncMock(), config, availability=lambda: accepted[0])
        await service._known(req(), "", "")
        self.assertEqual([c.kwargs["provider"] for c in known.await_args_list], ["serein", "muzo"])


class AvailabilityStreamTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.accepted = ("serein.primary", "serein.alternate", "muzo.primary")
        self.configured = config()
        self.known = AsyncMock(side_effect=lambda **kw: {"tracks":[known_row(kw["provider"],kw["instance"])]})
        self.resolver = AsyncMock(return_value={"url":"https://cdn.example/audio","format":"flac"})
        self.verifier = AsyncMock(return_value={"status":"header_verified","quality":"LOSSLESS",
                                                "sample_rate":96000,"bit_depth":24})
        self.service = Unified(self.known,self.resolver,lambda:self.configured,
                               self.verifier,availability=lambda:self.accepted)

    def token(self, position=("serein","primary"), ident="serein.primary.native"):
        return self.service._remember(Entry("known_provider",ident,".".join(position),position,
                                            req(duration_seconds=180),"LOSSLESS",""))

    async def test_old_token_skips_suspended_and_preserves_order_quality_identity(self):
        token = self.token()
        self.accepted = ("muzo.primary",)
        result = await self.service.stream(token,"","")
        self.assertEqual(result["audioQuality"],"LOSSLESS")
        self.resolver.assert_awaited_once_with("muzo.primary.native",quality="LOSSLESS",atmos="")
        self.assertEqual(self.known.await_args.kwargs["instance"],"primary")
        self.assertEqual(self.known.await_args.kwargs["provider"],"muzo")
        self.assertEqual(self.verifier.await_args.args[1],req(duration_seconds=180))

    async def test_invalid_authority_denies_all_curated_calls(self):
        for accepted in ([], ("unknown.primary",), ("serein.primary","serein.primary"), None):
            with self.subTest(accepted=accepted):
                self.accepted=accepted
                with self.assertRaises(HTTPException) as error:
                    await self.service.stream(self.token(),"","")
                self.assertEqual(error.exception.status_code,502)
        self.known.assert_not_awaited()
        self.resolver.assert_not_awaited()
        self.verifier.assert_not_awaited()

    async def test_config_removed_or_token_scope_mismatch_blocks_resolver(self):
        self.configured=[]
        with self.assertRaises(HTTPException):
            await self.service.stream(self.token(),"","")
        self.configured=config()
        with self.assertRaises(HTTPException):
            await self.service._resolve_known("muzo.primary.native","LOSSLESS","",
                req(duration_seconds=180),position=("serein","primary"))
        self.resolver.assert_not_awaited()
        self.verifier.assert_not_awaited()

    async def test_fallback_scope_rechecked_after_search_before_resolver(self):
        self.accepted=("serein.alternate",)
        async def found(*args,**kwargs):
            self.accepted=()
            row=known_row(instance="alternate")
            return [(row,item(),("serein","alternate"))],0
        with patch.object(self.service,"_known",AsyncMock()) as search:
            async def revoke_after_return(*args,**kwargs):
                if search.await_count==1:
                    return await found()
                return [],0
            search.side_effect=revoke_after_return
            with self.assertRaises(HTTPException):
                await self.service.stream(self.token(),"","")
        self.resolver.assert_not_awaited()
        self.verifier.assert_not_awaited()

    async def test_suspension_while_resolver_running_discards_url_before_verifier(self):
        started,release=asyncio.Event(),asyncio.Event()
        async def resolve(ident,**kwargs):
            if ident=="serein.primary.native":
                started.set()
                await release.wait()
            return {"url":"https://cdn.example/"+ident,"format":"flac"}
        self.resolver.side_effect=resolve
        task=asyncio.create_task(self.service.stream(self.token(),"",""))
        await asyncio.wait_for(started.wait(),1)
        self.accepted=("muzo.primary",)
        release.set()
        result=await asyncio.wait_for(task,1)
        self.assertTrue(result["url"].endswith("muzo.primary.native"))
        self.assertEqual([c.args[0] for c in self.resolver.await_args_list],
                         ["serein.primary.native","muzo.primary.native"])
        self.verifier.assert_awaited_once()
        self.assertTrue(self.verifier.await_args.args[0].endswith("muzo.primary.native"))

    async def test_suspension_during_verifier_cannot_return_payload(self):
        started,release=asyncio.Event(),asyncio.Event()
        async def verify(*args):
            started.set()
            await release.wait()
            return {"status":"header_verified","quality":"LOSSLESS"}
        self.verifier.side_effect=verify
        task=asyncio.create_task(self.service.stream(self.token(),"",""))
        await asyncio.wait_for(started.wait(),1)
        self.accepted=()
        release.set()
        with self.assertRaises(HTTPException) as error:
            await asyncio.wait_for(task,1)
        self.assertEqual(error.exception.status_code,502)
        self.known.assert_not_awaited()
        self.resolver.assert_awaited_once()

    async def test_fallback_still_rejects_wrong_identity_and_quality(self):
        self.accepted=("muzo.primary",)
        self.known.side_effect=None
        self.known.return_value={"tracks":[known_row("muzo",title="Different recording")]}
        with self.assertRaises(HTTPException):
            await self.service.stream(self.token(),"","")
        self.resolver.assert_not_awaited()
        self.known.return_value={"tracks":[known_row("muzo")]}
        self.verifier.return_value={"status":"header_verified","quality":"LOSSY"}
        with self.assertRaises(HTTPException):
            await self.service.stream(self.token(),"","")
        self.resolver.assert_awaited_once()


class AvailabilityRaceTests(unittest.IsolatedAsyncioTestCase):
    async def test_suspended_search_result_discarded_for_shared_waiters(self):
        accepted=[("serein.primary",)]
        started,release=asyncio.Event(),asyncio.Event()
        async def search(**kwargs):
            started.set()
            await release.wait()
            return {"tracks":[known_row()]}
        known=AsyncMock(side_effect=search)
        service=Unified(known,AsyncMock(),config,availability=lambda:accepted[0])
        with patch.object(discovery,"_enforce_search_rate_limit"), \
             patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[]})):
            one=asyncio.create_task(service.search(context(),req(),"",""))
            await asyncio.wait_for(started.wait(),1)
            two=asyncio.create_task(service.search(context(),req(),"",""))
            await asyncio.sleep(0)
            accepted[0]=()
            release.set()
            results=await asyncio.wait_for(asyncio.gather(one,two,return_exceptions=True),1)
        self.assertTrue(all(isinstance(r,HTTPException) and r.status_code==503 for r in results))
        known.assert_awaited_once()
        self.assertFalse(service.entries)

    async def test_sparse_browse_suspension_discards_initial_and_extra_rows(self):
        accepted=[("serein.primary",)]
        known=AsyncMock()
        async def search(**kwargs):
            if known.await_count==2:
                accepted[0]=()
            return {"tracks":[known_row()]}
        known.side_effect=search
        service=Unified(known,AsyncMock(),config,availability=lambda:accepted[0])
        request=SearchRequest("Artist",browse=True,browse_kind="artist",
                              browse_leads=("Other song Artist",),intent_checked=True)
        rows,unavailable=await service._known(request,"","")
        self.assertEqual((rows,unavailable),([],3))
        self.assertEqual(known.await_count,2)

    async def test_shared_waiter_rechecks_completed_result(self):
        service=Unified(AsyncMock(),AsyncMock(),config,availability=lambda:())
        async def completed(*args):
            return {"tracks":[{"sourceTier":"known_provider","source":"serein.primary"}]}
        with patch.object(discovery,"_enforce_search_rate_limit"), \
             patch.object(service,"_search_bounded",side_effect=completed):
            with self.assertRaises(HTTPException) as error:
                await service.search(context(),req(),"","")
        self.assertEqual(error.exception.status_code,503)

    async def test_discovery_independent_when_authority_throws(self):
        def broken():
            raise RuntimeError("unavailable")
        known=AsyncMock()
        service=Unified(known,AsyncMock(),config,availability=broken)
        with patch.object(discovery,"_enforce_search_rate_limit"), \
             patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[known_row(audioQuality="LOSSLESS")]})), \
             patch.object(discovery,"_get_cached_candidate",return_value=item()):
            result=await service.search(context(),req(),"LOSSLESS","")
        self.assertEqual(result["tracks"][0]["sourceTier"],"discovery")
        known.assert_not_awaited()
