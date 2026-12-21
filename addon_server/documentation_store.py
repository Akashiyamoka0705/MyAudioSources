"""Versioned, application-scoped DOCX storage, isolated from the JSON cache."""
from __future__ import annotations

import hashlib
import io
import json
import re
import uuid
import zipfile

from .drive_store import APP_MARKER_KEY, APP_MARKER_VALUE, DRIVE_API, UPLOAD_API, DriveConfigurationError, GoogleDriveStore

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
FOLDER_MIME = "application/vnd.google-apps.folder"
DOC_FOLDER = "Documentation"
# Deliberately distinct from managedBy: root-level cache cleanup never selects this folder.
FOLDER_MARKER = {"documentationRoot": APP_MARKER_VALUE}
MAX_BYTES = 10 * 1024 * 1024
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.docx\Z")


class DocumentIntegrityError(RuntimeError):
    pass


def validate_name(name: str) -> None:
    if not NAME.fullmatch(name) or ".." in name:
        raise ValueError("Expected a simple versioned .docx filename")


def validate_docx(data: bytes) -> None:
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("DOCX size must be between 1 byte and 10 MiB")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if not {"[Content_Types].xml", "word/document.xml"}.issubset(archive.namelist()):
                raise ValueError("Not a Word document package")
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid DOCX package") from exc


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class DocumentationStore(GoogleDriveStore):
    """Uses the existing OAuth transport; does not expose arbitrary file IDs."""

    def _root(self) -> None:
        self._require_config()
        root = self._request("GET", f"{DRIVE_API}/files/{self.folder_id}",
                             params={"fields": "id,name,mimeType,trashed,appProperties"}).json()
        if (root.get("id") != self.folder_id or root.get("mimeType") != FOLDER_MIME
                or root.get("trashed") or root.get("name") != "MyAudioSources"
                or root.get("appProperties", {}).get(APP_MARKER_KEY) != APP_MARKER_VALUE):
            raise DriveConfigurationError("Configured Drive folder is not the managed MyAudioSources root")

    def _list(self, query: str) -> list[dict]:
        results = []
        page_token = None
        while True:
            params = {"q": query, "pageSize": 100,
                      "fields": "nextPageToken,files(id,name,size,mimeType,appProperties)"}
            if page_token:
                params["pageToken"] = page_token
            page = self._request("GET", f"{DRIVE_API}/files", params=params).json()
            results.extend(page.get("files", []))
            page_token = page.get("nextPageToken")
            if not page_token:
                return results

    def _folder(self, *, create: bool) -> str | None:
        self._root()
        files = self._list(
            f"'{self.folder_id}' in parents and trashed=false and name='{DOC_FOLDER}' "
            f"and mimeType='{FOLDER_MIME}' and appProperties has "
            "{ key='documentationRoot' and value='MyAudioSources' }")
        if len(files) > 1:
            raise DriveConfigurationError("Ambiguous managed documentation folder")
        if files:
            return files[0]["id"]
        if not create:
            return None
        return self._request("POST", f"{DRIVE_API}/files", params={"fields": "id"},
                             json={"name": DOC_FOLDER, "mimeType": FOLDER_MIME,
                                   "parents": [self.folder_id], "appProperties": FOLDER_MARKER}).json()["id"]

    def check(self) -> None:
        """Live read-only OAuth and configured-root check."""
        self._root()

    def _find(self, folder: str, name: str) -> dict | None:
        files = self._list(
            f"'{folder}' in parents and trashed=false and name='{name}' "
            f"and mimeType='{DOCX_MIME}' and appProperties has "
            "{ key='managedBy' and value='MyAudioSources' } and appProperties has "
            "{ key='category' and value='documentation' }")
        if len(files) > 1:
            raise DocumentIntegrityError("Ambiguous document name")
        return files[0] if files else None

    def _read(self, item: dict) -> bytes:
        props = item.get("appProperties", {})
        checksum = props.get("sha256", "")
        try:
            size = int(item["size"])
        except (KeyError, TypeError, ValueError) as exc:
            raise DocumentIntegrityError("Missing or invalid Drive size") from exc
        if not 0 < size <= MAX_BYTES or not re.fullmatch(r"[a-f0-9]{64}", checksum):
            raise DocumentIntegrityError("Invalid document verification metadata")
        data = self._request("GET", f"{DRIVE_API}/files/{item['id']}",
                             params={"alt": "media"}).content
        if len(data) != size or digest(data) != checksum:
            raise DocumentIntegrityError("Document checksum or size mismatch")
        validate_docx(data)
        return data

    def read_docx(self, name: str) -> bytes:
        validate_name(name)
        folder = self._folder(create=False)
        item = self._find(folder, name) if folder else None
        if not item:
            raise FileNotFoundError("Managed document not found")
        return self._read(item)

    def save_docx(self, name: str, data: bytes) -> dict:
        validate_name(name)
        validate_docx(data)
        sha = digest(data)
        folder = self._folder(create=True)
        existing = self._find(folder, name)
        if existing:
            if self._read(existing) != data:
                raise DocumentIntegrityError("Version already exists with different bytes; use a new filename")
            return {"status": "already_verified", "size": len(data), "sha256": sha}
        meta = {"name": name, "mimeType": DOCX_MIME, "parents": [folder],
                "appProperties": {APP_MARKER_KEY: APP_MARKER_VALUE,
                                  "category": "documentation", "sha256": sha}}
        boundary = "myaudio-" + uuid.uuid4().hex
        prefix = ("--" + boundary + "\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n").encode()
        middle = ("\r\n--" + boundary + "\r\nContent-Type: " + DOCX_MIME + "\r\n\r\n").encode()
        body = prefix + json.dumps(meta).encode() + middle + data + ("\r\n--" + boundary + "--\r\n").encode()
        # Single multipart creation avoids a visible empty file before media upload.
        created = self._request("POST", f"{UPLOAD_API}/files",
                                params={"uploadType": "multipart", "fields": "id,name,size,mimeType,appProperties"},
                                headers={"Content-Type": f"multipart/related; boundary={boundary}"},
                                content=body).json()
        if self._read(created) != data:
            raise DocumentIntegrityError("Uploaded document differs from original")
        return {"status": "uploaded_verified", "size": len(data), "sha256": sha}
