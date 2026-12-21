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

    async def test_maintenance_stops_after_upstream_throttle_preserving_snapshot(self):
        from audio_engine.wikimedia import WikimediaError
        await maintain(self.store,adapter=Adapter(),media_probe=AsyncMock(return_value=PROBE),
                       range_probe=AsyncMock(return_value={"status":"range_supported"}))
        previous,receipt=self.store.latest()
        blocked=Adapter()
        blocked.search=AsyncMock(side_effect=WikimediaError("commons_http_429"))
        result=await maintain(self.store,adapter=blocked)
        blocked.search.assert_awaited_once()
        self.assertEqual(result["stop_reason"],"commons_http_429")
        self.assertEqual(result["discovery_search_reasons"],{"commons_http_429":1})
        self.assertEqual(self.store.latest()[0],previous)
        self.assertEqual(result["revision"],receipt["revision"])

    async def test_maintenance_reports_sanitized_unexpected_error(self):
        blocked=Adapter()
        blocked.search=AsyncMock(side_effect=RuntimeError("private diagnostic text"))
        result=await maintain(self.store,adapter=blocked,media_probe=AsyncMock(return_value=PROBE),
                       range_probe=AsyncMock(return_value={"status":"range_supported"}))
        self.assertEqual(result["discovery_search_reasons"],{"commons_unexpected_error":2})
        self.assertNotIn("private diagnostic text",str(result))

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
