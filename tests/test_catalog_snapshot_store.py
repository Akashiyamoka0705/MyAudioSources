import json
import unittest
from datetime import datetime, timezone
from email.parser import BytesParser
from email.policy import default

import httpx

from addon_server.audius_catalog import snapshot_bytes
from addon_server.catalog_snapshot_store import CatalogSnapshotStore, SnapshotError, FOLDER_MIME


class FakeDrive:
    def __init__(self):
        self.files = {"root": dict(id="root", name="MyAudioSources", mimeType=FOLDER_MIME,
                                   trashed=False, appProperties={"managedBy":"MyAudioSources"})}
        self.data = {}

    def request(self, req):
        url = req.url
        if url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token":"test"})
        path = url.path
        if path.endswith("/about"):
            return httpx.Response(200, json={"storageQuota":{"usage":"95","limit":"100"}})
        if req.method == "GET" and path.endswith("/files"):
            query = url.params["q"]
            parent = query.split("'")[1]
            matches = [v for v in self.files.values() if v.get("parents")==[parent]]
            if "catalogRoot" in query:
                matches = [v for v in matches if v["appProperties"].get("catalogRoot")]
            if "managedBy" in query:
                matches = [v for v in matches if v["appProperties"].get("managedBy")]
            return httpx.Response(200,json={"files":matches})
        if req.method == "GET":
            ident = path.rsplit("/",1)[1]
            if url.params.get("alt") == "media":
                return httpx.Response(200, content=self.data[ident])
            return httpx.Response(200, json=self.files[ident])
        if req.method == "POST":
            ident = "file" + str(len(self.files))
            if "uploadType" in url.params:
                msg = BytesParser(policy=default).parsebytes(
                    b"Content-Type: "+req.headers["Content-Type"].encode()+b"\r\nMIME-Version: 1.0\r\n\r\n"+req.content)
                meta, body = list(msg.iter_parts())
                value = json.loads(meta.get_payload(decode=True))
                self.data[ident] = body.get_payload(decode=True)
                value["size"] = str(len(self.data[ident]))
            else:
                value = json.loads(req.content)
            self.files[ident] = dict(value, id=ident, trashed=False,
                                     modifiedTime="2020-01-01T00:00:00Z")
            return httpx.Response(200,json={"id":ident})
        raise AssertionError("Unexpected operation")


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeDrive()
        self.client = httpx.Client(transport=httpx.MockTransport(self.fake.request))
        self.addCleanup(self.client.close)
        self.store = CatalogSnapshotStore(client=self.client, environ={
            "GOOGLE_DRIVE_CLIENT_ID":"fake","GOOGLE_DRIVE_CLIENT_SECRET":"fake",
            "GOOGLE_DRIVE_REFRESH_TOKEN":"fake","GOOGLE_DRIVE_FOLDER_ID":"root"})

    def test_bootstrap_idempotent_and_protected(self):
        self.assertIsNone(self.store.latest())
        data, receipt = self.store.bootstrap()
        self.assertEqual(receipt["revision"],1)
        self.assertEqual(self.store.bootstrap()[0],data)
        self.assertEqual(len(self.fake.data),1)
        self.assertEqual(self.store.cleanup_if_needed()["deleted"],[])

    def test_revisions_and_corrupt_recovery(self):
        original, _ = self.store.bootstrap()
        data = snapshot_bytes([],2)
        self.store.publish(data)
        self.assertEqual(self.store.latest()[0],data)
        self.assertEqual(self.store.publish(data)["revision"],2)
        with self.assertRaises(SnapshotError):
            self.store.publish(original)
        self.fake.data["file3"] = b"corrupt"
        recovered, receipt = self.store.latest()
        self.assertEqual(recovered,original)
        self.assertTrue(receipt["recovered_previous"])
        with self.assertRaises(SnapshotError):
            self.store.publish(snapshot_bytes([],3))

    def test_duplicate_and_wrong_root_fail_closed(self):
        self.store.bootstrap()
        self.fake.files["duplicate"] = dict(self.fake.files["file2"],id="duplicate")
        with self.assertRaises(SnapshotError):
            self.store.latest()
        self.fake.files["root"]["name"] = "Personal"
        with self.assertRaises(SnapshotError):
            self.store.latest()

    def test_unrelated_folder_not_adopted(self):
        self.fake.files["personal"] = dict(id="personal",name="AudiusCatalog",
            mimeType=FOLDER_MIME, parents=["root"], appProperties={},trashed=False)
        self.store.bootstrap()
        self.assertEqual(self.fake.files["personal"]["appProperties"],{})

    def test_runtime_cold_restore(self):
        from addon_server.catalog_runtime import CatalogRuntime
        self.store.bootstrap()
        runtime = CatalogRuntime()
        self.assertEqual(runtime.restore_once(self.store),
                         {"state":"ready","revision":1,"record_count":0})
        self.addCleanup(runtime._temp.cleanup)
        self.assertTrue((runtime.root / "audius-catalog.sqlite3").exists())


    def test_populated_catalog_cold_restore(self):
        from addon_server.catalog_runtime import CatalogRuntime
        from addon_server.audius_catalog import now_text
        stamp = now_text()
        row = dict(source_id="audius", native_id="synthetic1",
                   title="Example Recording", artist="Example Artist",
                   state="server_qualified", updated_at=stamp,
                   server_verified_at=stamp, permitted_access=True,
                   identity="metadata_matched", integrity="verified_flac",
                   codec="flac", sample_rate=44100, bit_depth=16, channels=2)
        self.store.bootstrap()
        self.store.publish(snapshot_bytes([row], 2, stamp))
        first = CatalogRuntime()
        first.restore_once(self.store)
        self.addCleanup(first._temp.cleanup)
        second = CatalogRuntime()
        status = second.restore_once(self.store)
        self.addCleanup(second._temp.cleanup)
        self.assertNotEqual(first.root, second.root)
        self.assertEqual(status["revision"], 2)
        self.assertEqual(status["record_count"], 1)
        self.assertEqual(second.lookup("Example Recording")[0]["native_id"],
                         "synthetic1")


    def test_active_index_survives_older_snapshot(self):
        from addon_server.catalog_runtime import CatalogRuntime
        from unittest.mock import Mock
        original, receipt = self.store.bootstrap()
        self.store.publish(snapshot_bytes([], 2))
        runtime = CatalogRuntime()
        runtime.restore_once(self.store)
        self.addCleanup(runtime._temp.cleanup)
        root = runtime.root
        status = dict(runtime.status)
        older = Mock()
        older.latest.return_value = (original, receipt)
        with self.assertRaises(RuntimeError):
            runtime.restore_once(older)
        self.assertEqual(runtime.root, root)
        self.assertEqual(runtime.status, status)
        self.assertEqual(runtime.lookup("Example"), [])

    def test_active_index_survives_remote_read_failure(self):
        from addon_server.catalog_runtime import CatalogRuntime
        from unittest.mock import Mock
        self.store.bootstrap()
        runtime = CatalogRuntime()
        runtime.restore_once(self.store)
        self.addCleanup(runtime._temp.cleanup)
        root = runtime.root
        status = dict(runtime.status)
        unavailable = Mock()
        unavailable.latest.side_effect = OSError("Synthetic remote outage")
        with self.assertRaises(OSError):
            runtime.restore_once(unavailable)
        self.assertEqual(runtime.root, root)
        self.assertEqual(runtime.status, status)
        self.assertEqual(runtime.lookup("Example"), [])
