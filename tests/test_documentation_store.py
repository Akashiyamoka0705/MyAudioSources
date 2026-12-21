import io
import json
import unittest
import zipfile
from datetime import datetime, timezone

import httpx
from addon_server.documentation_store import (
    DocumentationStore, DocumentIntegrityError, DOCX_MIME, FOLDER_MIME, digest,
)
from addon_server.drive_store import DriveConfigurationError, GoogleDriveStore

ENV = {"GOOGLE_DRIVE_CLIENT_ID": "id", "GOOGLE_DRIVE_CLIENT_SECRET": "secret",
       "GOOGLE_DRIVE_REFRESH_TOKEN": "refresh", "GOOGLE_DRIVE_FOLDER_ID": "root"}
NAME = "Roadmap_v1.0.docx"


def document(text="test"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", text)
    return buf.getvalue()


class MockDrive:
    def __init__(self):
        self.folder = None
        self.files = {}
        self.requests = []
        self.bad_root = False
        self.corrupt = False

    def __call__(self, request):
        self.requests.append(request)
        path = request.url.path
        query = request.url.params
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "token"})
        assert request.headers["Authorization"] == "Bearer token"
        if path.endswith("/files/root"):
            return httpx.Response(200, json={"id": "root", "name": "MyAudioSources",
                "mimeType": FOLDER_MIME, "appProperties": {"managedBy": "wrong" if self.bad_root else "MyAudioSources"}})
        if path.endswith("/about"):
            return httpx.Response(200, json={"storageQuota": {"usage": "90", "limit": "100"}})
        if path.endswith("/files") and request.method == "GET":
            q = query["q"]
            if "documentationRoot" in q:
                return httpx.Response(200, json={"files": [self.folder] if self.folder else []})
            if "'root' in parents" in q:
                assert "managedBy" in q
                return httpx.Response(200, json={"files": []})
            assert "'docs' in parents" in q and "category" in q
            return httpx.Response(200, json={"files": [v[0] for v in self.files.values() if v[0]["name"] in q]})
        if path.endswith("/files") and request.method == "POST":
            if "/upload/" not in path:
                meta = json.loads(request.content)
                assert meta["parents"] == ["root"]
                assert "managedBy" not in meta["appProperties"]
                self.folder = dict(meta, id="docs")
                return httpx.Response(200, json={"id": "docs"})
            boundary = request.headers["content-type"].split("boundary=")[1].encode()
            parts = request.content.split(b"--" + boundary)
            metadata = json.loads(parts[1].split(b"\r\n\r\n", 1)[1].rstrip(b"\r\n"))
            data = parts[2].split(b"\r\n\r\n", 1)[1][:-2]
            assert metadata["parents"] == ["docs"]
            assert metadata["mimeType"] == DOCX_MIME
            item = dict(metadata, id="doc", size=str(len(data)))
            self.files["doc"] = (item, data)
            return httpx.Response(200, json=item)
        if path.endswith("/files/doc") and query.get("alt") == "media":
            data = self.files["doc"][1]
            return httpx.Response(200, content=data + b"bad" if self.corrupt else data)
        raise AssertionError(f"Unexpected request: {request.method} {path}")


class DocumentationTests(unittest.TestCase):
    def setUp(self):
        self.mock = MockDrive()
        self.client = httpx.Client(transport=httpx.MockTransport(self.mock))
        self.store = DocumentationStore(client=self.client, environ=ENV)
        self.addCleanup(self.client.close)

    def test_auth_and_root_read_only(self):
        self.store.check()
        self.assertIsNone(self.mock.folder)
        self.mock.bad_root = True
        with self.assertRaises(DriveConfigurationError):
            self.store.check()

    def test_round_trip_and_idempotent_version(self):
        data = document()
        receipt = self.store.save_docx(NAME, data)
        self.assertEqual(receipt, {"status": "uploaded_verified", "size": len(data), "sha256": digest(data)})
        self.assertEqual(self.store.read_docx(NAME), data)
        self.assertEqual(self.store.save_docx(NAME, data)["status"], "already_verified")
        self.assertEqual(sum("/upload/" in r.url.path for r in self.mock.requests), 1)

    def test_different_bytes_cannot_overwrite_version(self):
        self.store.save_docx(NAME, document())
        with self.assertRaises(DocumentIntegrityError):
            self.store.save_docx(NAME, document("changed"))

    def test_upload_readback_corruption_fails(self):
        self.mock.corrupt = True
        with self.assertRaises(DocumentIntegrityError):
            self.store.save_docx(NAME, document())

    def test_download_checksum_fails(self):
        self.store.save_docx(NAME, document())
        original, data = self.mock.files["doc"]
        self.mock.files["doc"] = (original, b"x" * len(data))
        with self.assertRaises(DocumentIntegrityError):
            self.store.read_docx(NAME)

    def test_absent_read_does_not_create_folder(self):
        with self.assertRaises(FileNotFoundError):
            self.store.read_docx(NAME)
        self.assertIsNone(self.mock.folder)

    def test_reject_invalid_names_and_packages_before_network(self):
        for name in ("../roadmap.docx", "a/b.docx", "a\\b.docx", "a.txt", "bad'.docx"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.store.save_docx(name, document())
        with self.assertRaises(ValueError):
            self.store.save_docx(NAME, b"invalid")
        self.assertEqual(self.mock.requests, [])

    def test_cleanup_cannot_see_document_tree_even_custom_policy(self):
        data = document()
        self.store.save_docx(NAME, data)
        cache = GoogleDriveStore(client=self.client, environ=ENV)
        result = cache.cleanup_if_needed(retentions={"documentation": 0}, dry_run=False)
        self.assertEqual(result["deleted"], [])
        self.assertEqual(self.store.read_docx(NAME), data)
        self.assertFalse(any(r.method == "DELETE" for r in self.mock.requests))

if __name__ == "__main__":
    unittest.main()
