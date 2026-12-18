#!/usr/bin/env python3
"""One-time local OAuth bootstrap for MyAudioSources Google Drive storage.

Run on your own computer. The refresh token is printed only to this terminal.
Do not paste it into chat, commit it, or put it in a public issue.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import secrets
import threading
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
SCOPE = "https://www.googleapis.com/auth/drive.file"
MARKER = {"managedBy": "MyAudioSources"}


def post_form(url: str, values: dict[str, str]) -> dict:
    data = urllib.parse.urlencode(values).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read())


def api_json(url: str, token: str, *, method: str = "GET", body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Authorization": f"Bearer {token}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read()) if response.status != 204 else {}


def main() -> None:
    parser = argparse.ArgumentParser(description="Authorize MyAudioSources Drive storage")
    parser.add_argument("credentials", help="Path to the downloaded OAuth Desktop client JSON")
    args = parser.parse_args()

    credentials = json.loads(Path(args.credentials).read_text(encoding="utf-8"))
    client = credentials.get("installed") or credentials.get("web")
    if not client or not client.get("client_id"):
        raise SystemExit("Credential JSON must contain an installed or web OAuth client.")
    client_id = client["client_id"]
    client_secret = client.get("client_secret", "")

    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(24)
    result: dict[str, str] = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if query.get("state", [""])[0] != state:
                self.send_error(400, "OAuth state mismatch")
                return
            if "error" in query:
                result["error"] = query["error"][0]
            else:
                result["code"] = query.get("code", [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<h2>Google authorization received.</h2><p>You can close this tab and return to the terminal.</p>")
            threading.Thread(target=self.server.shutdown, daemon=True).start()

        def log_message(self, *_):
            return

    server = HTTPServer(("127.0.0.1", 0), Callback)
    redirect_uri = f"http://127.0.0.1:{server.server_port}/"
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    auth_uri = AUTH_URL + "?" + urllib.parse.urlencode(params)
    print("Opening Google authorization in your browser...")
    print("Sign in with the Google account you want MyAudioSources to use.")
    if not webbrowser.open(auth_uri):
        print("Open this URL manually:\n" + auth_uri)
    server.serve_forever()
    server.server_close()

    if result.get("error"):
        raise SystemExit("Google authorization failed: " + result["error"])
    if not result.get("code"):
        raise SystemExit("No authorization code was received.")

    token_values = {
        "client_id": client_id,
        "code": result["code"],
        "code_verifier": verifier,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }
    if client_secret:
        token_values["client_secret"] = client_secret
    tokens = post_form(TOKEN_URL, token_values)
    refresh_token = tokens.get("refresh_token")
    access_token = tokens.get("access_token")
    if not refresh_token or not access_token:
        raise SystemExit("Google did not return a refresh token. Revoke prior app access and rerun with consent if needed.")

    folder_query = urllib.parse.urlencode({
        "q": "name='MyAudioSources' and mimeType='application/vnd.google-apps.folder' and trashed=false",
        "pageSize": "100",
        "fields": "files(id,name,appProperties)",
    })
    found = api_json(DRIVE_FILES_URL + "?" + folder_query, access_token).get("files", [])
    folder = next((f for f in found if f.get("appProperties", {}).get("managedBy") == "MyAudioSources"), None)
    if folder is None:
        folder = api_json(
            DRIVE_FILES_URL + "?fields=id,name",
            access_token,
            method="POST",
            body={"name": "MyAudioSources", "mimeType": "application/vnd.google-apps.folder", "appProperties": MARKER},
        )

    print("\nAuthorization successful. Add these as private Render environment variables:")
    print("GOOGLE_DRIVE_CLIENT_ID=" + client_id)
    if client_secret:
        print("GOOGLE_DRIVE_CLIENT_SECRET=" + client_secret)
    print("GOOGLE_DRIVE_REFRESH_TOKEN=" + refresh_token)
    print("GOOGLE_DRIVE_FOLDER_ID=" + folder["id"])
    print("\nKeep this terminal output private. Do not commit it or send it in chat.")
    print("The helper requested only the drive.file scope and created/found the dedicated app folder.")


if __name__ == "__main__":
    main()
