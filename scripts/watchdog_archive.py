"""Verified, immutable watchdog archives using the existing Drive OAuth connection.

No deletion, public sharing, credential changes or cache cleanup operations.
The caller must establish that every unresolved finding has a durable issue.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid

from addon_server.drive_store import DRIVE_API, UPLOAD_API, GoogleDriveStore
from scripts.watchdog_report import MAX_BYTES, report_bytes

FOLDER = "WatchdogReports"
FOLDER_MIME = "application/vnd.google-apps.folder"
MARKER = {"watchdogArchive": "MyAudioSources"}
FIELDS = "id,name,mimeType,parents,trashed,appProperties,size"


class ArchiveError(RuntimeError):
    pass


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", value):
        raise ArchiveError("Invalid archive reference")
    return value


def archive_eligible(report):
    # A partial audit cannot be treated as completed merely because its
    # known findings have issue references.
    report_bytes(report)
    return report["completeness"] == "complete" and all(
        item["state"] in ("passed", "recovered") or bool(item["issueNumbers"])
        for item in report["findings"]
    )


class WatchdogArchiveStore(GoogleDriveStore):
    def _list(self, query):
        results, seen, token = [], set(), None
        for _ in range(20):
            params = {"q": query, "pageSize": 100,
                      "fields": "nextPageToken,files(" + FIELDS + ")"}
            if token:
                params["pageToken"] = token
            data = self._request("GET", f"{DRIVE_API}/files", params=params).json()
            if not isinstance(data.get("files"), list):
                raise ArchiveError("Invalid archive listing")
            results.extend(data["files"])
            token = data.get("nextPageToken")
            if not token:
                return results
            if token in seen:
                break
            seen.add(token)
        raise ArchiveError("Archive pagination incomplete")

    def _folder(self, *, create=True):
        self._require_config()
        root = safe_id(self.folder_id)
        info = self._request("GET", f"{DRIVE_API}/files/{root}",
                             params={"fields": FIELDS}).json()
        if (info.get("id") != root or info.get("name") != "MyAudioSources"
                or info.get("mimeType") != FOLDER_MIME or info.get("trashed") is not False
                or info.get("appProperties", {}).get("managedBy") != "MyAudioSources"):
            raise ArchiveError("Configured Drive root not verified")
        # List by name, not marker, so an existing unowned folder fails closed.
        query = f"'{root}' in parents and trashed=false and name='{FOLDER}'"
        matches = self._list(query)
        if not matches and create:
            self._request("POST", f"{DRIVE_API}/files", params={"fields": "id"},
                          json={"name": FOLDER, "mimeType": FOLDER_MIME,
                                "parents": [root], "appProperties": MARKER})
            matches = self._list(query)
        if len(matches) != 1:
            raise ArchiveError("Archive folder not uniquely verified")
        item = matches[0]
        if (item.get("parents") != [root] or item.get("name") != FOLDER
                or item.get("mimeType") != FOLDER_MIME or item.get("trashed") is not False
                or item.get("appProperties") != MARKER):
            raise ArchiveError("Archive folder metadata mismatch")
        return safe_id(item["id"])

    def _matching(self, folder, audit_id):
        return self._list(f"'{folder}' in parents and trashed=false and name contains '{audit_id}'")

    def _verify(self, folder, item, metadata, data):
        for key in ("name", "mimeType", "parents", "appProperties"):
            if item.get(key) != metadata[key]:
                raise ArchiveError("Archive metadata mismatch")
        if item.get("trashed") is not False or item.get("size") != str(len(data)):
            raise ArchiveError("Archive size or state mismatch")
        file_id = safe_id(item.get("id"))
        actual = self._request("GET", f"{DRIVE_API}/files/{file_id}",
                               params={"alt": "media"}).content
        if actual != data:
            raise ArchiveError("Archive readback mismatch")
        return {"auditId": metadata["appProperties"]["auditId"],
                "sha256": hashlib.sha256(actual).hexdigest(),
                "bytes": len(actual), "verified": True}

    def archive(self, report, *, verified_open_issues=()):
        if not archive_eligible(report):
            raise ArchiveError("Audit is incomplete or unresolved")
        for item in report["findings"]:
            if item["state"] not in ("passed", "recovered"):
                if not set(item["issueNumbers"]).intersection(verified_open_issues):
                    raise ArchiveError("Unresolved finding has no verified open issue")
        return self._archive_payload(report["auditId"], report_bytes(report))

    def _metadata(self, folder, audit_id, data):
        if not re.fullmatch(r"(?:[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}|probe-v1)", audit_id):
            raise ArchiveError("Invalid archive payload ID")
        if not isinstance(data, bytes) or not 0 < len(data) <= 65536:
            raise ArchiveError("Invalid archive payload size")
        sha = hashlib.sha256(data).hexdigest()
        return {"name": f"{audit_id}-{sha}.json", "mimeType": "application/json",
                    "parents": [folder], "appProperties": {**MARKER, "auditId": audit_id,
                                                           "sha256": sha}}

    def _archive_payload(self, audit_id, data):
        folder = self._folder()
        metadata = self._metadata(folder, audit_id, data)
        matches = self._matching(folder, audit_id)
        if not matches:
            boundary = "watchdog-" + uuid.uuid4().hex
            body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode()
                    + json.dumps(metadata).encode()
                    + f"\r\n--{boundary}\r\nContent-Type: application/json\r\n\r\n".encode()
                    + data + f"\r\n--{boundary}--\r\n".encode())
            self._request("POST", f"{UPLOAD_API}/files",
                          params={"uploadType": "multipart", "fields": "id"},
                          content=body, headers={"Content-Type": f"multipart/related; boundary={boundary}"})
            matches = self._matching(folder, audit_id)
        if len(matches) != 1:
            raise ArchiveError("Archive not uniquely verified")
        return self._verify(folder, matches[0], metadata, data)

    def _verify_payload(self, audit_id, data):
        # Independent read, never create or upload when verifying retrieval.
        folder = self._folder(create=False)
        metadata = self._metadata(folder, audit_id, data)
        matches = self._matching(folder, audit_id)
        if len(matches) != 1:
            raise ArchiveError("Archive retrieval not uniquely verified")
        return self._verify(folder, matches[0], metadata, data)

    def retrieve(self, receipt):
        """Read a real archived audit using only its durable, sanitized receipt."""
        fields = {"auditId", "sha256", "bytes", "verified", "revision", "issueNumbers"}
        if not isinstance(receipt, dict) or set(receipt) != fields:
            raise ArchiveError("Invalid archive receipt")
        audit_id, sha, size = receipt["auditId"], receipt["sha256"], receipt["bytes"]
        if (not isinstance(audit_id, str) or not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}", audit_id)
                or not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{64}", sha)
                or type(size) is not int or not 0 < size <= MAX_BYTES
                or receipt["verified"] is not True
                or not isinstance(receipt["revision"], str)
                or not re.fullmatch(r"[a-f0-9]{40}", receipt["revision"])
                or not isinstance(receipt["issueNumbers"], list)
                or len(receipt["issueNumbers"]) > 10000
                or not all(type(n) is int and 0 < n < 10**16 for n in receipt["issueNumbers"])):
            raise ArchiveError("Invalid archive receipt")
        folder = self._folder(create=False)
        matches = self._matching(folder, audit_id)
        if len(matches) != 1:
            raise ArchiveError("Archive retrieval not uniquely verified")
        item = matches[0]
        metadata = {"name": f"{audit_id}-{sha}.json", "mimeType": "application/json",
                    "parents": [folder], "appProperties": {**MARKER, "auditId": audit_id,
                                                           "sha256": sha}}
        if (any(item.get(k) != v for k, v in metadata.items())
                or item.get("trashed") is not False or item.get("size") != str(size)):
            raise ArchiveError("Archive metadata mismatch")
        data = self._request("GET", f"{DRIVE_API}/files/{safe_id(item.get('id'))}",
                             params={"alt": "media"}).content
        if len(data) != size or hashlib.sha256(data).hexdigest() != sha:
            raise ArchiveError("Archive content mismatch")
        report = json.loads(data)
        if (report_bytes(report) != data or report["auditId"] != audit_id
                or report["revision"] != receipt["revision"]
                or sorted({n for i in report["findings"] for n in i["issueNumbers"]})
                != receipt["issueNumbers"] or not archive_eligible(report)):
            raise ArchiveError("Archive report mismatch")
        return data
