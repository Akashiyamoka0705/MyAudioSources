#!/usr/bin/env python3
"""Conservative GET-only health check for active provider manifests."""
import argparse
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", default="catalog/providers.json")
    parser.add_argument("--timeout", type=int, default=8)
    args = parser.parse_args()
    path = Path(args.catalog)
    data = json.loads(path.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc).isoformat()
    changed = False

    for provider in data["providers"]:
        if provider.get("status") not in {"active", "degraded"}:
            continue
        url = provider["manifestUrl"]
        # Only HTTPS URLs are eligible; no redirects to non-HTTPS destinations.
        request = urllib.request.Request(url, headers={"User-Agent": "MyAudioSources-healthcheck/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=args.timeout) as response:
                final_url = response.geturl()
                if not final_url.startswith("https://"):
                    raise ValueError("redirected to a non-HTTPS URL")
                if response.status != 200:
                    raise ValueError(f"HTTP {response.status}")
                payload = json.loads(response.read(1024 * 1024).decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("manifest root is not a JSON object")
            provider["status"] = "active"
            provider["notes"] = "Manifest responded with JSON; playback not verified."
        except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError, OSError) as exc:
            provider["status"] = "degraded"
            provider["notes"] = f"Manifest check failed: {type(exc).__name__}"
        provider["lastChecked"] = now
        changed = True

    if changed:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Health check complete. Manifest availability is not playback certification.")

if __name__ == "__main__":
    main()
