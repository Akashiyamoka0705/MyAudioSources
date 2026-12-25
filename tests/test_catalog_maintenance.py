import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
from addon_server.audius_catalog import parse_snapshot, snapshot_bytes, AudiusCatalog
from addon_server.catalog_snapshot_store import CatalogSnapshotStore
from addon_server.catalog_runtime import CatalogRuntime
from addon_server.discovery_catalog import catalog_task, search_with_catalog
from audio_engine.core import SearchRequest
from scripts.catalog_maintain import maintain, SEEDS
from test_catalog_snapshot_store import FakeDrive

ID, FILE = next(iter(SEEDS.items()))
PROBE=dict(integrity="verified_flac",detected_codec="flac",sample_rate=96000,bit_depth=24,channels=2,total_samples=96000*180)

class Adapter:
    source_id="wikimedia-commons";source_name="Wikimedia Commons";tier="discovery"
    async def lookup_public_track(self,native_id):
        return dict(id=native_id,title="Test Aria",artist="Test Artist",file_title=FILE)
    async def resolve(self,candidate):
        return {"url":"https://example.org/test.flac","evidence":{"access_class":"cc0_recording"}}
    async def search(self,request):
        return []

class MaintenanceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fake=FakeDrive()
        self.client=httpx.Client(transport=httpx.MockTransport(self.fake.request))
        self.addCleanup(self.client.close)
        self.store=CatalogSnapshotStore(client=self.client,environ={
            "GOOGLE_DRIVE_CLIENT_ID":"fake","GOOGLE_DRIVE_CLIENT_SECRET":"fake",
            "GOOGLE_DRIVE_REFRESH_TOKEN":"fake","GOOGLE_DRIVE_FOLDER_ID":"root"})

    async def test_publish_and_cold_refresh_only_once(self):
        self.store.bootstrap()
        runtime=CatalogRuntime()
        runtime.restore_once(self.store)
        self.addCleanup(lambda: runtime._temp.cleanup())
        probe=AsyncMock(return_value=PROBE)
        seek=AsyncMock(return_value={"status":"range_supported"})
        result=await maintain(self.store,adapter=Adapter(),media_probe=probe,range_probe=seek)
        self.assertEqual(result["revision"],2)
        data,receipt=self.store.latest()
        row=parse_snapshot(data)["records"][0]
        self.assertEqual(row["state"],"server_qualified")
        self.assertEqual(row["playback_success_count"],0)
        self.assertIsNone(row["last_playback_at"])
        self.assertNotIn("https://",data.decode())
        self.assertEqual(row["duration_seconds"],180)
        self.assertEqual(runtime.restore_once(self.store)["revision"],2)
        self.assertEqual(runtime.lookup("Test Aria")[0]["native_id"],ID)
        result=await maintain(self.store,adapter=Adapter(),media_probe=probe,range_probe=seek)
        self.assertEqual(result["revision"],2)
        self.assertEqual(result["updated"],0)
        probe.assert_awaited_once()

    async def test_bounded_discovery_adds_only_revalidated_cc0_references(self):
        class Discover(Adapter):
            async def search(self, request):
                if request.query == "Goldberg Variations":
                    return [{"id": ident, "title":"Goldberg Variations", "artist":"Test Performer",
                             "duration":180} for ident in ("123", "124", "125")]
                return []
            async def lookup_public_track(self, ident):
                if ident == ID:
                    return await super().lookup_public_track(ident)
                # One candidate drifts; one is qualified. Third is beyond budget.
                return dict(id=ident, title="Different Song" if ident=="124" else "Goldberg Variations",
                            artist="Test Performer", duration=180,
                            file_title="File:Recording.flac")
        probe=AsyncMock(return_value=PROBE)
        seek=AsyncMock(return_value={"status":"range_supported"})
        result=await maintain(self.store,adapter=Discover(),media_probe=probe,range_probe=seek)
        self.assertEqual(result["record_count"],2)
        self.assertEqual(result["discovery_attempted"],2)
        self.assertEqual(result["discovery_added"],1)
        self.assertEqual(result["discovery_rejected"],1)
        self.assertEqual(result["discovery_rejection_reasons"],{"qualification_rejected":1})
        self.assertEqual(result["unqualified"],0)
        data,_=self.store.latest()
        rows=parse_snapshot(data)["records"]
        self.assertEqual({row["native_id"] for row in rows},{ID,"123"})
        self.assertTrue(all(row["state"]=="server_qualified" for row in rows))
        self.assertNotIn("https://",data.decode())
        self.assertEqual(probe.await_count,2)
        self.assertEqual(seek.await_count,2)

    async def test_discovery_does_not_write_unreviewed_provider_or_failed_media(self):
        class Discover(Adapter):
            async def search(self, request):
                return [{"id":"123","title":"Goldberg Variations","artist":"Test Performer","duration":180}]
            async def lookup_public_track(self,ident):
                if ident == ID:
                    return await super().lookup_public_track(ident)
                return dict(id=ident,title="Goldberg Variations",artist="Test Performer",
                            duration=180,file_title="File:Recording.flac")
        probe=AsyncMock(return_value=PROBE)
        seek=AsyncMock(side_effect=[{"status":"range_supported"},{"status":"range_ignored"}])
        result=await maintain(self.store,adapter=Discover(),media_probe=probe,range_probe=seek)
        self.assertEqual(result["record_count"],1)
        self.assertEqual(result["discovery_rejected"],1)
        private=Discover()
        private.source_id="han-hires"
        with self.assertRaisesRegex(RuntimeError,"Only Wikimedia Commons"):
            await maintain(self.store,adapter=private,media_probe=probe,range_probe=seek)
        self.assertEqual(parse_snapshot(self.store.latest()[0])["records"][0]["native_id"],ID)

    async def test_discovered_native_references_are_rechecked_when_stale(self):
        from datetime import datetime, timezone, timedelta
        from addon_server.audius_catalog import now_text
        old=(datetime.now(timezone.utc)-timedelta(days=4)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.store.bootstrap()
        self.store.publish(snapshot_bytes([dict(source_id="wikimedia-commons",native_id="123",
            title="Test Aria",artist="Test Artist",state="server_qualified",updated_at=old,
            server_verified_at=old,permitted_access=True,identity="metadata_matched",
            integrity="verified_flac",codec="flac",sample_rate=96000,bit_depth=24,channels=2,
            duration_seconds=180,range_support="range_supported")],2))
        result=await maintain(self.store,adapter=Adapter(),media_probe=AsyncMock(return_value=PROBE),
                              range_probe=AsyncMock(return_value={"status":"range_supported"}))
        records=parse_snapshot(self.store.latest()[0])["records"]
        row=next(row for row in records if row["native_id"]=="123")
        self.assertGreater(row["server_verified_at"],old)
        self.assertEqual(result["record_count"],2)
        self.assertEqual(row["playback_success_count"],0)

    async def test_private_writer_uses_index_once_and_primary_native_lookup(self):
        from test_wikimedia_adapter import fixture
        from audio_engine.wikimedia import WikimediaSourceAdapter
        class Discover(Adapter):
            async def search(self,request):
                raise AssertionError("direct Wikimedia search must not be called")
            async def _pages(self,params):
                page=fixture()
                page["pageid"]=123
                page["title"]="File:Goldberg Variations.flac"
                return [page]
            def _eligible(self,pages,request):
                # Accept only the requested fixed topic in this synthetic fixture.
                return [dict(id="123",title=request.query,artist="Test Artist",duration=180)]
            async def lookup_public_track(self,native_id):
                if native_id==ID:
                    return await super().lookup_public_track(native_id)
                return dict(id=native_id,title=self.topic,artist="Test Artist",
                    duration=180,file_title="File:Goldberg Variations.flac")
        source=Discover()
        class Catalog:
            async def commons_titles(self,topic):
                source.topic=topic
                return ["File:Goldberg Variations.flac"]
        catalog=Catalog()
        catalog.commons_titles=AsyncMock(side_effect=catalog.commons_titles)
        result=await maintain(self.store,adapter=source,lead_catalog=catalog,
                              media_probe=AsyncMock(return_value=PROBE),
                              range_probe=AsyncMock(return_value={"status":"range_supported"}))
        catalog.commons_titles.assert_awaited_once()
        self.assertEqual(result["discovery_source"],"openverse_index")
        self.assertEqual(result["discovery_added"],1)
        self.assertEqual(result["record_count"],2)
        self.assertNotIn("https://",self.store.latest()[0].decode())

    async def test_index_failure_does_not_trigger_direct_search_or_overwrite(self):
        from audio_engine.openverse import OpenverseError
        source=Adapter()
        source.search=AsyncMock(side_effect=AssertionError("must not search"))
        catalog=type("Catalog",(),{})()
        catalog.commons_titles=AsyncMock(side_effect=OpenverseError("openverse_http_429"))
        result=await maintain(self.store,adapter=source,lead_catalog=catalog,
                              media_probe=AsyncMock(return_value=PROBE),
                              range_probe=AsyncMock(return_value={"status":"range_supported"}))
        self.assertEqual(result["discovery_status"],"openverse_http_429")
        self.assertEqual(result["stop_reason"],"rate_limited")
        self.assertEqual(result["discovery_search_reasons"],{"rate_limited":1})
        self.assertEqual(result["record_count"],1)
        self.assertEqual(result["discovery_search_errors"],1)
        source.search.assert_not_awaited()
        catalog.commons_titles.assert_awaited_once()

    async def test_rejected_transport_and_license_do_not_publish(self):
        probe=AsyncMock(return_value=PROBE)
        seek=AsyncMock(return_value={"status":"range_ignored"})
        result=await maintain(self.store,adapter=Adapter(),media_probe=probe,range_probe=seek)
        self.assertEqual(result["revision"],1)
        self.assertEqual(result["unqualified"],1)
        adapter=Adapter()
        adapter.resolve=AsyncMock(return_value={"url":"https://example.org/test.flac","evidence":{"access_class":"preview"}})
        probe.reset_mock()
        result=await maintain(self.store,adapter=adapter,media_probe=probe,range_probe=seek)
        self.assertEqual(result["record_count"],0)
        probe.assert_not_awaited()

    async def test_cached_commons_ref_revalidated_and_identity_drift_rejected(self):
        from asyncio import create_task,sleep
        await maintain(self.store,adapter=Adapter(),media_probe=AsyncMock(return_value=PROBE),
                       range_probe=AsyncMock(return_value={"status":"range_supported"}))
        data,_=self.store.latest()
        rows=parse_snapshot(data)["records"]
        request=SearchRequest("Test Artist",browse=True,strict_identity=True)
        task=create_task(sleep(0,result=rows))
        token=catalog_task.set(task)
        try:
            result=await search_with_catalog(Adapter(),request)
            self.assertEqual(result[0]["id"],ID)
            changed=Adapter()
            changed.lookup_public_track=AsyncMock(return_value={"id":ID,"title":"Wrong track","artist":"Test Artist"})
            self.assertEqual(await search_with_catalog(changed,request),[])
        finally:
            catalog_task.reset(token)

    async def test_newer_active_index_not_rolled_back(self):
        original,_=self.store.bootstrap()
        runtime=CatalogRuntime()
        self.store.publish(snapshot_bytes([],2))
        runtime.restore_once(self.store)
        self.addCleanup(lambda: runtime._temp.cleanup())
        with self.assertRaises(RuntimeError):
            fake=type("Store",(),{"latest":lambda self:(original,{"revision":1,"sha256":"old","recovered_previous":True})})()
            runtime.restore_once(fake)
        self.assertEqual(runtime.status["revision"],2)


    async def test_native_throttle_preserves_snapshot_and_stops_requests(self):
        from datetime import datetime, timezone, timedelta
        old=(datetime.now(timezone.utc)-timedelta(days=4)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.store.bootstrap()
        self.store.publish(snapshot_bytes([dict(source_id="wikimedia-commons",native_id="123",
            title="Test Aria",artist="Test Artist",state="server_qualified",updated_at=old,
            server_verified_at=old,permitted_access=True,identity="metadata_matched",
            integrity="verified_flac",codec="flac",sample_rate=96000,bit_depth=24,channels=2,
            duration_seconds=180,range_support="range_supported")],2))
        before=self.store.latest()[0]
        source=Adapter()
        request=httpx.Request("GET","https://example.org/private-token")
        source.lookup_public_track=AsyncMock(side_effect=httpx.HTTPStatusError(
            "private-token",request=request,response=httpx.Response(429,request=request)))
        source.search=AsyncMock()
        result=await maintain(self.store,adapter=source)
        source.lookup_public_track.assert_awaited_once()
        source.search.assert_not_awaited()
        self.assertEqual(result["stop_reason"],"rate_limited")
        self.assertEqual(result["recheck_reasons"],{"rate_limited":1})
        self.assertEqual(self.store.latest()[0],before)
        self.assertNotIn("private-token",json.dumps(result))

    async def test_search_access_denial_stops_second_topic(self):
        source=Adapter()
        request=httpx.Request("GET","https://example.org/private-token")
        source.search=AsyncMock(side_effect=httpx.HTTPStatusError(
            "private-token",request=request,response=httpx.Response(403,request=request)))
        result=await maintain(self.store,adapter=source,media_probe=AsyncMock(return_value=PROBE),
                              range_probe=AsyncMock(return_value={"status":"range_supported"}))
        source.search.assert_awaited_once()
        self.assertEqual(result["stop_reason"],"access_denied")
        self.assertEqual(result["discovery_search_reasons"],{"access_denied":1})
        self.assertEqual(result["record_count"],1)
        self.assertNotIn("private-token",json.dumps(result))

    async def test_unexpected_recheck_error_is_sanitized(self):
        source=Adapter()
        source.lookup_public_track=AsyncMock(side_effect=RuntimeError("private-token"))
        result=await maintain(self.store,adapter=source)
        self.assertEqual(result["recheck_reasons"],{"internal_error":1})
        self.assertIsNone(result["stop_reason"])
        self.assertNotIn("private-token",json.dumps(result))
