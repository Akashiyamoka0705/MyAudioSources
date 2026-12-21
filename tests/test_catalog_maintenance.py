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
