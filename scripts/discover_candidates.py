#!/usr/bin/env python3
"""Discover public GitHub repositories as unverified provider candidates.

Only GitHub repository search is queried. Results are metadata, never executable
instructions. This script never clones or runs third-party code and never promotes
a candidate into catalog/providers.json.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "discovery" / "queries.json"
OUTPUT_PATH = ROOT / "catalog" / "candidates.json"
API_ROOT = "https://api.github.com/search/repositories"
USER_AGENT = "MyAudioSources-Discovery/1.0"
TIMEOUT_SECONDS = 15
MAX_RESPONSE_BYTES = 2 * 1024 * 1024

def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)

def github_search(query, token):
    params = urllib.parse.urlencode({"q": query, "sort": "updated", "order": "desc", "per_page": 30})
    request = urllib.request.Request(
        f"{API_ROOT}?{params}",
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        if response.status != 200:
            raise RuntimeError(f"GitHub API returned HTTP {response.status}")
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise RuntimeError("GitHub API response exceeded the size limit")
    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise RuntimeError("GitHub API returned an unexpected response")
    return payload["items"]

def clean_text(value, limit=500):
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]

def select_candidates(records, independent_queries, max_candidates, reserve):
    """Reserve capacity for independent leads without changing approval policy."""
    ranked = sorted(records, key=lambda item: (
        item.get("stars", 0), item.get("pushedAt") or ""
    ), reverse=True)
    independent = set(independent_queries)
    leads = [item for item in ranked
             if independent.intersection(item.get("matchedQueries", []))]
    selected = leads[:min(reserve, max_candidates)]
    keys = {item["fullName"].lower() for item in selected}
    for item in ranked:
        if len(selected) >= max_candidates:
            break
        key = item["fullName"].lower()
        if key not in keys:
            selected.append(item)
            keys.add(key)
    return selected


def main():
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        fail(f"cannot read discovery config: {exc}")

    queries = config.get("queries")
    if config.get("schemaVersion") != 1 or not isinstance(queries, list) or not queries:
        fail("discovery config must contain schemaVersion 1 and non-empty queries")
    if any(not isinstance(q, str) or not q.strip() or len(q) > 200 for q in queries):
        fail("each discovery query must be a non-empty string of at most 200 characters")

    independent_queries = config.get("independentQueries", [])
    if (not isinstance(independent_queries, list) or len(independent_queries) > 5
            or any(not isinstance(q, str) or not q.strip() or len(q) > 200
                   for q in independent_queries)):
        fail("invalid independent discovery queries")
    reserve = config.get("independentCandidateReserve", 0)
    if type(reserve) is not int or not 0 <= reserve <= 40:
        fail("invalid independent candidate reserve")
    queries = list(dict.fromkeys(queries + independent_queries))
    if len(queries) > 9:
        fail("discovery query budget exceeded")

    per_query = min(max(int(config.get("maxResultsPerQuery", 30)), 1), 30)
    max_candidates = min(max(int(config.get("maxCandidates", 100)), 1), 200)
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    previous = {}
    if OUTPUT_PATH.exists():
        try:
            old = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
            for item in old.get("candidates", []):
                if isinstance(item, dict) and isinstance(item.get("fullName"), str):
                    previous[item["fullName"].lower()] = item
        except Exception as exc:
            fail(f"existing candidate catalog is invalid: {exc}")

    found = {}
    for query in queries:
        try:
            items = github_search(query, token)
        except (urllib.error.URLError, TimeoutError, RuntimeError, json.JSONDecodeError) as exc:
            fail(f"discovery query failed ({query!r}): {type(exc).__name__}: {exc}")
        for item in items[:per_query]:
            full_name = clean_text(item.get("full_name"), 200)
            html_url = clean_text(item.get("html_url"), 500)
            if not full_name or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", full_name):
                continue
            if not html_url.startswith("https://github.com/"):
                continue
            if item.get("archived") or item.get("fork"):
                continue
            key = full_name.lower()
            license_info = item.get("license") or {}
            record = found.setdefault(key, {
                "fullName": full_name,
                "repositoryUrl": html_url,
                "description": clean_text(item.get("description")),
                "licenseSpdxId": clean_text(license_info.get("spdx_id"), 80) or None,
                "defaultBranch": clean_text(item.get("default_branch"), 120) or None,
                "stars": int(item.get("stargazers_count") or 0),
                "pushedAt": clean_text(item.get("pushed_at"), 40) or None,
                "matchedQueries": [],
                "status": "unreviewed",
                "reviewNotes": "Unverified discovery result. Compatibility, manifest, rights, and audio quality have not been tested.",
            })
            if query not in record["matchedQueries"]:
                record["matchedQueries"].append(query)

    # Preserve historical candidates even when they fall outside today's search results.
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    merged = dict(previous)
    for key, item in found.items():
        old = previous.get(key, {})
        item["firstDiscoveredAt"] = old.get("firstDiscoveredAt", now)
        item["lastDiscoveredAt"] = now
        merged[key] = {**old, **item}

    candidates = select_candidates(merged.values(), independent_queries, max_candidates, reserve)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps({"schemaVersion": 1, "candidates": candidates}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Discovered {len(candidates)} unreviewed candidate repository/repositories.")
    print("No provider was activated and no third-party code was downloaded or executed.")

if __name__ == "__main__":
    main()
