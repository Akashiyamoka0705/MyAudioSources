#!/usr/bin/env python3
"""Monitor Lossless Bridge availability without publishing or validating it as a provider."""
import json
import os
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from scripts.provider_validator import ValidationError, fetch_json, resolve_target_base, validate_target
    from scripts.protocol_harness import ContractError, validate_manifest, validate_search
else:
    from provider_validator import ValidationError, fetch_json, resolve_target_base, validate_target
    from protocol_harness import ContractError, validate_manifest, validate_search

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "catalog" / "lossless_bridge_status.json"
TARGET = {
    "candidate": "Lossless Bridge availability monitor",
    "client": "bitchord",
    "manifestUrlEnv": "LOSSLESS_BRIDGE_ADDON_URL",
    "allowedHost": "losslessbridge.velixir.run",
}


def classify_error(error):
    message = str(error)
    if message == "http_401" or message == "http_403":
        return "auth_required"
    if message.startswith("http_5"):
        return "server_error"
    if message in ("dns_resolution_failed", "dns_no_addresses", "network_or_timeout"):
        return "unreachable"
    return "check_failed"


def monitor(fetcher=fetch_json, environ=None):
    environ = os.environ if environ is None else environ
    result = {
        "checkedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "service": "Lossless Bridge",
        "host": TARGET["allowedHost"],
        "status": "unknown",
        "checks": {},
        "notice": "Availability probe only; does not certify playback, rights, reliability, or lossless/Hi-Res quality."
    }
    try:
        validate_target(TARGET)
        # Resolve the private manifest URL from the environment without ever recording it.
        manifest_url = environ.get("LOSSLESS_BRIDGE_ADDON_URL", "").strip()
        if not manifest_url:
            result["status"] = "not_configured"
            result["checks"]["manifest"] = "secret_missing"
            return result
        # Reuse the strict exact-host/path policy from the provider validator.
        import os as _os
        old = _os.environ.get("LOSSLESS_BRIDGE_ADDON_URL")
        _os.environ["LOSSLESS_BRIDGE_ADDON_URL"] = manifest_url
        try:
            base, host = resolve_target_base(TARGET)
        finally:
            if old is None:
                _os.environ.pop("LOSSLESS_BRIDGE_ADDON_URL", None)
            else:
                _os.environ["LOSSLESS_BRIDGE_ADDON_URL"] = old
        result["host"] = host
        manifest = fetcher(base + "/manifest.json")
        validate_manifest("bitchord", manifest)
        result["checks"]["manifest"] = "passed"
    except (ValidationError, ContractError, OSError, ValueError) as exc:
        result["checks"]["manifest"] = classify_error(exc)
        result["error"] = classify_error(exc)
        result["status"] = "down" if result["checks"]["manifest"] in ("unreachable", "server_error") else "degraded"
        return result

    try:
        search_url = base + "/search?" + urllib.parse.urlencode({"q": "MyAudioSources availability probe"})
        search = fetcher(search_url)
        validate_search(search)
        result["checks"]["search"] = "passed"
        result["searchTrackCount"] = len(search.get("tracks", []))
        result["status"] = "up"
    except (ValidationError, ContractError, OSError, ValueError) as exc:
        state = classify_error(exc)
        result["checks"]["search"] = state
        result["error"] = state
        result["status"] = "down" if state in ("unreachable", "server_error") else "degraded"
    return result


def main():
    result = monitor()
    OUTPUT.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    print(f"Lossless Bridge status: {result['status']}")
    for name, state in result["checks"].items():
        print(f"- {name}: {state}")
    if result.get("error"):
        print(f"- reason: {result['error']}")
    print("No private URL path or response body is written to the report.")
    # An outage is an observation, not a CI failure.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
