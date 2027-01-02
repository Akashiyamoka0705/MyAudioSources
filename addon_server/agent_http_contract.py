"""Dormant ASGI contract for synthetic Linux agent and read-only replica tests.

No global app, listener, environment lookup, route registration or network client.
A trusted caller injects the identity/replica/store/clock; native TLS, egress,
durable replay and production authorization are independent gates.
"""
import asyncio
import json

from .agent_identity import AgentIdentityError, MAX_BODY
from .agent_relay import APPROVED_VERSION

HEALTH_PATH = "/agent/linux/heartbeat"
CATALOG_PATH = "/agent/catalog/snapshot"
BODY_TIMEOUT = 5
MAX_EVENTS = 256


class RequestError(ValueError):
    def __init__(self, status):
        self.status = status


def _headers(scope):
    selected = {}
    allowed = {b"authorization", b"content-type", b"content-length", b"content-encoding"}
    for name, value in scope.get("headers", []):
        name = name.lower()
        if name not in allowed:
            continue
        if name in selected or len(value) > 1024:
            raise RequestError(400)
        try:
            selected[name] = value.decode("ascii")
        except UnicodeError:
            raise RequestError(400) from None
    return selected


async def _body(receive, headers, limit):
    length = headers.get(b"content-length")
    if length is not None:
        if not length.isascii() or not length.isdecimal() or len(length) > 10:
            raise RequestError(400)
        length = int(length)
        if length > limit:
            raise RequestError(413)
    result = bytearray()
    for _ in range(MAX_EVENTS):
        event = await receive()
        if event.get("type") != "http.request":
            raise RequestError(400)
        chunk = event.get("body", b"")
        if type(chunk) is not bytes:
            raise RequestError(400)
        if len(chunk) > limit - len(result):
            raise RequestError(413)
        result.extend(chunk)
        if not event.get("more_body", False):
            if length is not None and len(result) != length:
                raise RequestError(400)
            return bytes(result)
    raise RequestError(400)


def _response(status, body=b"", headers=None):
    return status, headers or {"Cache-Control": "no-store"}, body


def _health(identity, auth, body, now):
    try:
        receipt = identity.accept("linux", auth, body, now=now,
                                  required_version=APPROVED_VERSION)
    except AgentIdentityError as exc:
        status = {"reporting_disabled": 503, "unauthorized": 401,
                  "replayed_or_out_of_order": 409}.get(str(exc), 400)
        return _response(status)
    raw = json.dumps(receipt, separators=(",", ":"), allow_nan=False).encode()
    return _response(200, raw, {"Content-Type": "application/json",
                                "Cache-Control": "no-store"})


def build_test_app(*, identity, replica, latest, clock, enabled=False):
    """Explicitly instantiate only in isolated tests; disabled by default."""
    async def app(scope, receive, send):
        if scope.get("type") != "http":
            raise RuntimeError("unsupported_scope")
        path = scope.get("path")
        method = scope.get("method")
        try:
            if enabled is not True:
                result = _response(503)
            elif path not in (HEALTH_PATH, CATALOG_PATH):
                result = _response(404)
            elif scope.get("query_string", b"") or (
                scope.get("raw_path", path.encode()) != path.encode()
            ):
                result = _response(400)
            elif scope.get("scheme") != "https":
                result = _response(400)
            elif method != ("POST" if path == HEALTH_PATH else "GET"):
                result = _response(405)
            else:
                headers = _headers(scope)
                if headers.get(b"content-encoding", "identity").lower() != "identity":
                    raise RequestError(415)
                if path == HEALTH_PATH and headers.get(b"content-type", "").lower() != "application/json":
                    raise RequestError(415)
                raw = await asyncio.wait_for(
                    _body(receive, headers, MAX_BODY if path == HEALTH_PATH else 0),
                    timeout=BODY_TIMEOUT,
                )
                auth = headers.get(b"authorization")
                if path == HEALTH_PATH:
                    result = _health(identity, auth, raw, clock())
                else:
                    result = replica.read(auth, latest=latest)
        except RequestError as exc:
            result = _response(exc.status)
        except TimeoutError:
            result = _response(408)
        except Exception:
            result = _response(503)
        status, headers, body = result
        # Never reflect request headers or exception details.
        await send({"type": "http.response.start", "status": status,
                    "headers": [(key.lower().encode("ascii"), value.encode("ascii"))
                                for key, value in headers.items()]})
        await send({"type": "http.response.body", "body": body})
    return app
