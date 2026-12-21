"""Immutable catalog snapshots isolated from Drive cache cleanup."""
from __future__ import annotations

import json
import re
import uuid

from .audius_catalog import CatalogError, MAX_SNAPSHOT_BYTES, checksum, parse_snapshot, snapshot_bytes
from .drive_store import DRIVE_API, UPLOAD_API, GoogleDriveStore

FOLDER = "AudiusCatalog"
FOLDER_MIME = "application/vnd.google-apps.folder"
MARKER = {"catalogRoot": "MyAudioSources"}
FIELDS = "id,name,size,mimeType,parents,trashed,appProperties"
NAME = re.compile(r"snapshot-([0-9]{9})-([a-f0-9]{64})\.json\Z")


class SnapshotError(CatalogError):
    pass


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", value):
        raise SnapshotError("Invalid Drive reference")
    return value


class CatalogSnapshotStore(GoogleDriveStore):
    def _list(self, query):
        result = []
        token = None
        seen = set()
        for _ in range(20):
            params = {"q": query, "pageSize": 100, "fields": "nextPageToken,files(" + FIELDS + ")"}
            if token:
                params["pageToken"] = token
            page = self._request("GET", f"{DRIVE_API}/files", params=params).json()
            if not isinstance(page.get("files"), list):
                raise SnapshotError("Invalid Drive list")
            result.extend(page["files"])
            token = page.get("nextPageToken")
            if not token:
                return result
            if token in seen:
                break
            seen.add(token)
        raise SnapshotError("Drive pagination limit exceeded")

    def _folder(self, create=False):
        self._require_config()
        root = safe_id(self.folder_id)
        info = self._request("GET", f"{DRIVE_API}/files/{root}", params={"fields": FIELDS}).json()
        if (info.get("id") != root or info.get("name") != "MyAudioSources"
                or info.get("mimeType") != FOLDER_MIME or info.get("trashed") is not False
                or info.get("appProperties", {}).get("managedBy") != "MyAudioSources"):
            raise SnapshotError("Configured Drive root not verified")
        query = (f"'{root}' in parents and trashed=false and name='{FOLDER}' and mimeType='{FOLDER_MIME}' "
                 "and appProperties has { key='catalogRoot' and value='MyAudioSources' }")
        matches = self._list(query)
        if len(matches) > 1:
            raise SnapshotError("Ambiguous catalog folder")
        if not matches and create:
            self._request("POST", f"{DRIVE_API}/files", params={"fields": "id"},
                          json={"name": FOLDER, "mimeType": FOLDER_MIME, "parents": [root],
                                "appProperties": MARKER})
            matches = self._list(query)
            if len(matches) != 1:
                raise SnapshotError("Catalog folder creation not uniquely verified")
        if not matches:
            return None
        item = matches[0]
        if (item.get("parents") != [root] or item.get("name") != FOLDER
                or item.get("mimeType") != FOLDER_MIME or item.get("trashed") is not False
                or item.get("appProperties") != MARKER):
            raise SnapshotError("Catalog folder metadata mismatch")
        return safe_id(item["id"])

    def _items(self, folder):
        if folder is None:
            return []
        items = self._list(f"'{folder}' in parents and trashed=false")
        versions = {}
        for item in items:
            props = item.get("appProperties", {})
            match = NAME.fullmatch(item.get("name", ""))
            if (not match or props.get("managedBy") != "MyAudioSources"
                    or props.get("category") != "catalog-snapshot"
                    or item.get("parents") != [folder] or item.get("trashed") is not False
                    or item.get("mimeType") != "application/json"):
                raise SnapshotError("Unexpected object in dedicated catalog folder")
            revision = int(match[1])
            if revision < 1 or revision in versions:
                raise SnapshotError("Ambiguous snapshot revision")
            safe_id(item["id"])
            versions[revision] = item
        return sorted(versions.items(), reverse=True)

    def _read(self, revision, item):
        match = NAME.fullmatch(item["name"])
        props = item["appProperties"]
        sha = match[2]
        try:
            size = int(item["size"])
        except (ValueError, KeyError, TypeError) as exc:
            raise SnapshotError("Invalid snapshot size metadata") from exc
        if not 0 < size <= MAX_SNAPSHOT_BYTES or props.get("sha256") != sha or props.get("revision") != str(revision):
            raise SnapshotError("Snapshot metadata mismatch")
        data = self._request("GET", f"{DRIVE_API}/files/{safe_id(item['id'])}", params={"alt": "media"}).content
        if len(data) != size or checksum(data) != sha:
            raise SnapshotError("Snapshot checksum or length mismatch")
        snapshot = parse_snapshot(data)
        if snapshot["revision"] != revision:
            raise SnapshotError("Snapshot revision mismatch")
        return data, {"revision": revision, "sha256": sha, "record_count": len(snapshot["records"])}

    def latest(self):
        items = self._items(self._folder())
        if not items:
            return None
        for revision, item in items[:5]:
            try:
                data, receipt = self._read(revision, item)
            except CatalogError:
                continue
            return data, {**receipt, "recovered_previous": revision != items[0][0]}
        raise SnapshotError("No valid snapshot found")

    def publish(self, data):
        snapshot = parse_snapshot(data)
        revision = snapshot["revision"]
        folder = self._folder(create=True)
        items = self._items(folder)
        if items:
            newest, item = items[0]
            original, receipt = self._read(newest, item)
            if revision == newest and original == data:
                return receipt
            if revision != newest + 1:
                raise SnapshotError("Publication must advance the latest verified revision")
        elif revision != 1:
            raise SnapshotError("First snapshot must use revision one")
        sha = checksum(data)
        metadata = {"name": f"snapshot-{revision:09d}-{sha}.json", "mimeType": "application/json",
                    "parents": [folder], "appProperties": {"managedBy": "MyAudioSources",
                    "category": "catalog-snapshot", "sha256": sha, "revision": str(revision)}}
        boundary = "myaudio-catalog-" + uuid.uuid4().hex
        body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode()
                + json.dumps(metadata).encode()
                + f"\r\n--{boundary}\r\nContent-Type: application/json\r\n\r\n".encode()
                + data + f"\r\n--{boundary}--\r\n".encode())
        self._request("POST", f"{UPLOAD_API}/files", params={"uploadType": "multipart", "fields": "id"},
                      content=body, headers={"Content-Type": f"multipart/related; boundary={boundary}"})
        items = self._items(folder)
        if not items or items[0][0] != revision:
            raise SnapshotError("Publication revision not verified")
        actual, receipt = self._read(*items[0])
        if actual != data:
            raise SnapshotError("Published bytes differ")
        return receipt

    def bootstrap(self):
        existing = self.latest()
        if existing:
            return existing
        data = snapshot_bytes([], 1)
        self.publish(data)
        return self.latest()
