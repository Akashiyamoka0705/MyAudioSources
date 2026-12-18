#!/usr/bin/env python3
"""Loopback-only media transport probes; never contacts public media hosts."""
import argparse
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

PAYLOAD = b"MYAUDIOSOURCES-FIXTURE-BYTES-0123456789"


class TransportError(ValueError):
    pass


def classify_response(status, headers, body, requested_start=0, requested_end=15):
    result = {"status": status, "bytes_received": len(body), "range_requested": f"bytes={requested_start}-{requested_end}"}
    if status == 206:
        value = headers.get("Content-Range", "")
        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", value.strip())
        if not match:
            raise TransportError("206 response has missing or malformed Content-Range")
        start, end = int(match.group(1)), int(match.group(2))
        if start != requested_start or end > requested_end or end < start:
            raise TransportError("206 Content-Range does not match the requested byte interval")
        expected = end - start + 1
        if len(body) != expected:
            raise TransportError("206 body length does not match Content-Range")
        length = headers.get("Content-Length")
        if length is not None and int(length) != len(body):
            raise TransportError("206 Content-Length does not match received bytes")
        result.update({"classification": "partial_content", "content_range": value, "range_supported": True})
    elif status == 200:
        result.update({"classification": "range_ignored_full_response", "range_supported": False})
    elif status == 416:
        result.update({"classification": "range_not_satisfiable", "range_supported": None})
    elif status in (401, 403):
        result.update({"classification": "expired_or_access_denied", "range_supported": None})
    elif status == 404 or status == 410:
        result.update({"classification": "media_unavailable", "range_supported": None})
    else:
        result.update({"classification": "unexpected_http_status", "range_supported": None})
    return result


class _LoopbackRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlparse(newurl)
        if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost"):
            raise TransportError("fixture redirect must remain on loopback HTTP")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def probe_range(url, start=0, end=15):
    parsed = urlparse(url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost"):
        raise TransportError("probe accepts loopback HTTP URLs only")
    if start < 0 or end < start or end - start > 1024 * 1024:
        raise TransportError("invalid or excessive requested byte range")
    request = Request(url, headers={"Range": f"bytes={start}-{end}", "Accept": "*/*"})
    opener = build_opener(_LoopbackRedirectHandler)
    try:
        response = opener.open(request, timeout=3)
    except HTTPError as exc:
        response = exc
    except URLError as exc:
        raise TransportError(f"local fixture request failed: {exc}") from exc
    with response:
        body = response.read(1024 * 1024 + 1)
        if len(body) > 1024 * 1024:
            raise TransportError("fixture response exceeded safety read limit")
        result = classify_response(response.status, response.headers, body, start, end)
        result["final_url"] = response.geturl()
        return result


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/range":
            value = self.headers.get("Range", "")
            match = re.fullmatch(r"bytes=(\d+)-(\d+)", value)
            if not match:
                self.send_error(400)
                return
            start, end = map(int, match.groups())
            if start >= len(PAYLOAD) or end < start:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{len(PAYLOAD)}")
                self.end_headers()
                return
            end = min(end, len(PAYLOAD) - 1)
            body = PAYLOAD[start:end + 1]
            self.send_response(206)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(PAYLOAD)}")
            self.send_header("Content-Length", str(len(body)))
        elif self.path == "/ignore-range":
            body = PAYLOAD
            self.send_response(200)
            self.send_header("Accept-Ranges", "none")
            self.send_header("Content-Length", str(len(body)))
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/range")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        elif self.path == "/expired":
            body = b'{"error":"expired"}'
            self.send_response(403)
            self.send_header("Content-Length", str(len(body)))
        elif self.path == "/unauthorized":
            body = b'{"error":"unauthorized"}'
            self.send_response(401)
            self.send_header("Content-Length", str(len(body)))
        elif self.path == "/missing":
            body = b"not found"
            self.send_response(404)
            self.send_header("Content-Length", str(len(body)))
        else:
            self.send_error(404)
            return
        self.end_headers()
        if body:
            self.wfile.write(body)

    def log_message(self, *_args):
        pass


def run_transport_smoke():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        paths = ("/range", "/ignore-range", "/redirect", "/expired", "/unauthorized", "/missing")
        results = {path: probe_range(base + path) for path in paths}
        invalid = probe_range(base + "/range", len(PAYLOAD) + 10, len(PAYLOAD) + 20)
        results["/invalid-range"] = invalid
        if results["/range"]["classification"] != "partial_content":
            raise TransportError("range fixture did not produce valid partial content")
        if results["/ignore-range"]["classification"] != "range_ignored_full_response":
            raise TransportError("ignore-range fixture was not detected")
        if results["/redirect"]["classification"] != "partial_content":
            raise TransportError("same-origin loopback redirect did not resolve")
        if results["/expired"]["classification"] != "expired_or_access_denied":
            raise TransportError("403 fixture was not classified")
        if results["/unauthorized"]["classification"] != "expired_or_access_denied":
            raise TransportError("401 fixture was not classified")
        if results["/missing"]["classification"] != "media_unavailable":
            raise TransportError("404 fixture was not classified")
        if results["/invalid-range"]["classification"] != "range_not_satisfiable":
            raise TransportError("416 fixture was not classified")
        return results
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--loopback-smoke", action="store_true", help="run controlled local HTTP transport fixtures")
    args = parser.parse_args()
    if not args.loopback_smoke:
        parser.error("select --loopback-smoke")
    try:
        print(json.dumps(run_transport_smoke(), indent=2, sort_keys=True))
        print("NOTE: HTTP range support is not proof of player seeking, codec truth, lossless fidelity, or provider reliability.")
    except (TransportError, OSError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
