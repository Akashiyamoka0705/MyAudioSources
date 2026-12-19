"""Optional Google Drive persistence for temporary MyAudioSources JSON records."""
from __future__ import annotations
import json, os
from datetime import datetime, timedelta, timezone
from typing import Any
import httpx

TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE_API = "https://www.googleapis.com/drive/v3"
UPLOAD_API = "https://www.googleapis.com/upload/drive/v3"
APP_MARKER_KEY = "managedBy"
APP_MARKER_VALUE = "MyAudioSources"
PROTECTED_NAMES = {"providers.json", "last_known_good.json"}

class DriveConfigurationError(RuntimeError):
    pass

class GoogleDriveStore:
    def __init__(self, *, client: httpx.Client | None = None, environ: dict[str, str] | None = None):
        env = os.environ if environ is None else environ
        self.client_id = env.get("GOOGLE_DRIVE_CLIENT_ID", "")
        self.client_secret = env.get("GOOGLE_DRIVE_CLIENT_SECRET", "")
        self.refresh_token = env.get("GOOGLE_DRIVE_REFRESH_TOKEN", "")
        self.folder_id = env.get("GOOGLE_DRIVE_FOLDER_ID", "")
        self.client = client or httpx.Client(timeout=15.0, follow_redirects=False)
        self._access_token: str | None = None

    def _require_config(self):
        if not all((self.client_id, self.client_secret, self.refresh_token, self.folder_id)):
            raise DriveConfigurationError("Google Drive OAuth credentials and folder ID are required")

    def _token(self) -> str:
        self._require_config()
        response = self.client.post(TOKEN_URL, data={"client_id": self.client_id, "client_secret": self.client_secret, "refresh_token": self.refresh_token, "grant_type": "refresh_token"})
        response.raise_for_status()
        token = response.json().get("access_token")
        if not isinstance(token, str) or not token:
            raise DriveConfigurationError("Google OAuth response did not contain an access token")
        self._access_token = token
        return token

    def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        headers = dict(kwargs.pop("headers", {}))
        headers["Authorization"] = f"Bearer {self._access_token or self._token()}"
        response = self.client.request(method, url, headers=headers, **kwargs)
        if response.status_code == 401:
            headers["Authorization"] = f"Bearer {self._token()}"
            response = self.client.request(method, url, headers=headers, **kwargs)
        response.raise_for_status()
        return response

    def quota(self) -> dict[str, int | None]:
        data = self._request("GET", f"{DRIVE_API}/about", params={"fields":"storageQuota"}).json().get("storageQuota", {})
        def number(key): return int(data[key]) if data.get(key) is not None else None
        return {"usage":number("usage"),"limit":number("limit"),"usageInDrive":number("usageInDrive"),"usageInDriveTrash":number("usageInDriveTrash")}

    def ensure_folder(self, name: str = "MyAudioSources") -> str:
        # Never adopt an arbitrary same-named folder: only reuse one carrying our marker.
        safe = name.replace("\\", "").replace("'", "\\'")
        query = (f"name='{safe}' and mimeType='application/vnd.google-apps.folder' "
                 f"and trashed=false and appProperties has {{ key='{APP_MARKER_KEY}' and value='{APP_MARKER_VALUE}' }}")
        found = self._request("GET", f"{DRIVE_API}/files", params={
            "q": query, "pageSize": 100, "fields": "files(id,name,appProperties)"
        }).json().get("files", [])
        if found:
            return found[0]["id"]
        created = self._request("POST", f"{DRIVE_API}/files", json={
            "name": name, "mimeType": "application/vnd.google-apps.folder",
            "appProperties": {APP_MARKER_KEY: APP_MARKER_VALUE}
        }, params={"fields": "id"})
        return created.json()["id"]

    def list_managed_files(self) -> list[dict[str, Any]]:
        query = (f"'{self.folder_id}' in parents and trashed=false and "
                 f"appProperties has {{ key='{APP_MARKER_KEY}' and value='{APP_MARKER_VALUE}' }}")
        files: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            params = {
                "q": query, "pageSize": 1000, "orderBy": "modifiedTime",
                "fields": "files(id,name,mimeType,size,modifiedTime,appProperties),nextPageToken"
            }
            if page_token:
                params["pageToken"] = page_token
            payload = self._request("GET", f"{DRIVE_API}/files", params=params).json()
            page = payload.get("files", [])
            if not isinstance(page, list):
                raise ValueError("Google Drive returned an invalid files collection")
            files.extend(item for item in page if isinstance(item, dict))
            page_token = payload.get("nextPageToken")
            if not page_token:
                return files

    def save_json(self, name: str, value: dict[str, Any], *, category: str) -> str:
        if not name.endswith(".json") or "/" in name or "\\" in name: raise ValueError("Only simple JSON filenames are accepted")
        if category not in {"database","discovery","report","backup","candidate","metrics","failure"}: raise ValueError("Unsupported storage category")
        body = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
        existing = next((f for f in self.list_managed_files() if f.get("name")==name and f.get("appProperties",{}).get("category")==category), None)
        if existing:
            file_id = existing["id"]
        else:
            meta = {"name":name,"mimeType":"application/json","parents":[self.folder_id],"appProperties":{APP_MARKER_KEY:APP_MARKER_VALUE,"category":category}}
            file_id = self._request("POST",f"{DRIVE_API}/files",json=meta,params={"fields":"id"}).json()["id"]
        self._request("PATCH",f"{UPLOAD_API}/files/{file_id}",params={"uploadType":"media"},content=body,headers={"Content-Type":"application/json; charset=utf-8"})
        return file_id

    def read_json(self, name: str, *, category: str) -> dict[str, Any] | None:
        item = next((f for f in self.list_managed_files() if f.get("name")==name and f.get("appProperties",{}).get("category")==category), None)
        if not item: return None
        value = self._request("GET",f"{DRIVE_API}/files/{item['id']}",params={"alt":"media"}).json()
        if not isinstance(value, dict): raise ValueError("Stored JSON root must be an object")
        return value

    def cleanup_if_needed(self, *, retentions: dict[str,int] | None = None, dry_run: bool = True) -> dict[str,Any]:
        quota = self.quota()
        used, limit = quota["usage"], quota["limit"]
        if used is None or limit is None or limit <= 0 or used / limit <= .80:
            return {"triggered":False,"dryRun":dry_run,"deleted":[],"quota":quota,"reason":"quota_below_threshold_or_unknown"}
        policy = retentions or {"candidate":7,"discovery":14,"report":14,"failure":14,"metrics":60}
        now = datetime.now(timezone.utc)
        eligible=[]
        for item in self.list_managed_files():
            name=item.get("name",""); category=item.get("appProperties",{}).get("category","")
            if name in PROTECTED_NAMES or category not in policy or not item.get("modifiedTime"): continue
            age=now-datetime.fromisoformat(item["modifiedTime"].replace("Z","+00:00"))
            if age > timedelta(days=policy[category]): eligible.append(item)
        eligible.sort(key=lambda x:x.get("modifiedTime",""))
        deleted=[]
        for item in eligible:
            if not dry_run: self._request("DELETE",f"{DRIVE_API}/files/{item['id']}")
            deleted.append(item.get("name",item["id"]))
            if not dry_run:
                q=self.quota(); u,l=q["usage"],q["limit"]
                if u is not None and l and u/l <= .70: break
        return {"triggered":True,"dryRun":dry_run,"deleted":deleted,"quota":quota,"target":.70,"remainingEligible":max(0,len(eligible)-len(deleted))}
