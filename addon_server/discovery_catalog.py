"""Request-scoped lookup of prior verified references. Never use cached media URLs."""
from __future__ import annotations

import asyncio
import re
import unicodedata
from contextvars import ContextVar

from .audius_catalog import AudiusCatalog
from audio_engine.core import Candidate, SearchRequest, match_score

catalog_task = ContextVar("discovery_catalog_task", default=None)


def _movement_lead(request):
    """A narrow local-index hint, never a recording identity or network query."""
    if (not request.browse or not request.strict_identity or request.browse_kind
            or any((request.artist, request.album, request.duration_seconds, request.isrc))):
        return None
    query = " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", request.query).casefold()))
    match = re.fullmatch(r".+\b(?:bwv|hwv|rv|kv) \d+ (?:0[1-9] )?([^\W\d_][\w ]{0,79})", query)
    return match.group(1) if match else None


def _lookup_queries(read, request):
    rows = read(request.query)
    movement = _movement_lead(request)
    if not movement:
        return rows
    # Catalog titles may be simply "Aria" while the native CC0 file label
    # includes a work number and movement ordinal. Revalidate the FULL query
    # against the current native file label before accepting any hit.
    rows = list(rows)
    seen = {(row["source_id"], row["native_id"]) for row in rows}
    for row in read(movement):
        key = (row["source_id"], row["native_id"])
        if key[0] == "wikimedia-commons" and key not in seen:
            rows.append(row)
            seen.add(key)
    return rows[:50]


def _lookup(root, request):
    with AudiusCatalog(root) as db:
        return _lookup_queries(db.search, request)


async def lookup_catalog(runtime, request):
    if runtime is None or runtime.status.get("state") not in ("ready", "restored_previous") or runtime.root is None:
        return []
    try:
        read = getattr(runtime, "lookup", None)
        if callable(read):
            return await asyncio.wait_for(asyncio.to_thread(_lookup_queries, read, request), 2)
        return await asyncio.wait_for(asyncio.to_thread(_lookup, runtime.root, request), 2)
    except Exception:
        return []


async def _refresh_references(adapter, request, cached, seen, attempted):
    lookup = getattr(adapter, "lookup_public_track", None)
    if not callable(lookup):
        return []
    saved = [row for row in cached if row["source_id"] == adapter.source_id
             and row["native_id"] not in seen and row["native_id"] not in attempted][:max(0, 3 - len(attempted))]
    attempted.update(row["native_id"] for row in saved)

    async def refresh(row):
        try:
            current = await asyncio.wait_for(lookup(row["native_id"]), 3)
            item = Candidate.from_mapping(current, adapter.source_id, adapter.source_name, adapter.tier)
            previous = SearchRequest(row["title"], title=row["title"], artist=row["artist"],
                                     album=row["album"], isrc=row["isrc"], strict_identity=True)
            if (item.track_id == row["native_id"]
                    and match_score(previous, item)[0] >= 0.78
                    and match_score(request, item)[0] >= 0.78):
                return current
        except Exception:
            return None
        return None

    return [row for row in await asyncio.gather(*(refresh(row) for row in saved)) if row is not None]


async def search_with_catalog(adapter, request):
    """Search fresh or revalidate a trusted reference, with bounded work.

    Archive item identifiers are not recording-specific, so cached Archive
    references stay inactive until a file-level identity schema exists.
    """
    task = catalog_task.get()
    attempted = set()
    cached = None

    # Give an exact work/movement query a native Commons metadata lookup
    # before potentially slow full-text search. This does not resolve media
    # or bypass the adapter's native rights check. All returned candidates
    # still go through the normal resolver, identity and media gates.
    if task is not None and adapter.source_id == "wikimedia-commons" and _movement_lead(request):
        cached = await asyncio.shield(task)
        eligible = [row for row in cached if row.get("permitted_access") is True
                    and row.get("integrity") == "verified_flac"]
        refreshed = await _refresh_references(adapter, request, eligible, set(), attempted)
        if refreshed:
            return refreshed

    error = None
    try:
        fresh = await asyncio.wait_for(adapter.search(request), 8)
    except Exception as exc:
        fresh, error = [], exc
    fresh = fresh if isinstance(fresh, list) else []
    rows = [row for row in fresh if isinstance(row, dict)]
    seen = {str(row.get("id")) for row in rows}
    if task is not None and adapter.source_id in {"audius", "wikimedia-commons"}:
        if cached is None:
            cached = await asyncio.shield(task)
        for row in await _refresh_references(adapter, request, cached, seen, attempted):
            if row["id"] not in seen:
                rows.append(row)
                seen.add(row["id"])
    if not rows and error is not None:
        raise error
    rows.sort(key=lambda row: -match_score(request, Candidate.from_mapping(
        row, adapter.source_id, adapter.source_name, adapter.tier))[0])
    return rows
