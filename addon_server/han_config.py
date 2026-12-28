"""Offline Han Hi-Res configuration validation; not a runtime provider."""
import os
import re
from urllib.parse import urlsplit

HOST = "hanhires.my.id"
ENV = "HAN_HIRES_ADDON_URL"


def validate_manifest_url(raw: str) -> str:
    """Return validated private URL; callers must never log the return value."""
    try:
        if not isinstance(raw, str) or len(raw) > 2048 or any(ord(c) < 33 or ord(c) > 126 for c in raw):
            raise ValueError
        parsed = urlsplit(raw)
        if (parsed.scheme != "https" or parsed.netloc.lower() not in {HOST, HOST + ":443"}
                or parsed.query or parsed.fragment or "?" in raw or "#" in raw
                or not re.fullmatch(r"/p/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+/manifest\.json", parsed.path)):
            raise ValueError
    except ValueError:
        raise ValueError("han_manifest_url_rejected") from None
    return raw


def configured_manifest_url() -> str | None:
    raw = os.environ.get(ENV, "")
    return validate_manifest_url(raw) if raw else None
