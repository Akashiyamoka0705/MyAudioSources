"""Request-scoped lookup of prior verified references. Never use cached media URLs."""
from __future__ import annotations

import asyncio
from contextvars import ContextVar

from .audius_catalog import AudiusCatalog
from audio_engine.core import Candidate, SearchRequest, match_score

catalog_task = ContextVar("discovery_catalog_task", default=None)


def _lookup(root, request):
    with AudiusCatalog(root) as db:
        return db.search(request.query, limit=25)


async def lookup_catalog(runtime, request):
    if runtime is None or runtime.status.get("state") not in ("ready", "restored_previous") or runtime.root is None:
        return []
    try:
        read = getattr(runtime, "lookup", None)
        if callable(read):
            return await asyncio.wait_for(asyncio.to_thread(read, request.query), 2)
        return await asyncio.wait_for(asyncio.to_thread(_lookup, runtime.root, request), 2)
    except Exception:
        return []


async def search_with_catalog(adapter, request):
    """Search fresh and the local index concurrently; re-fetch native public rows.

    Archive item identifiers are not recording-specific, so cached Archive
    references stay inactive until a file-level identity schema exists.
    """
    task = catalog_task.get()
    error = None
    try:
        fresh = await asyncio.wait_for(adapter.search(request), 8)
    except Exception as exc:
        fresh, error = [], exc
    fresh = fresh if isinstance(fresh, list) else []
    rows = [row for row in fresh if isinstance(row, dict)]
    seen = {str(row.get("id")) for row in rows}
    if task is not None and adapter.source_id in {"audius", "wikimedia-commons"}:
        cached = await task
        lookup = getattr(adapter, "lookup_public_track", None)
        if callable(lookup):
            saved = [row for row in cached if row["source_id"] == adapter.source_id
                     and row["native_id"] not in seen][:3]
            async def refresh(row):
                try:
                    current = await asyncio.wait_for(lookup(row["native_id"]), 3)
                    item = Candidate.from_mapping(current, adapter.source_id, adapter.source_name, adapter.tier)
                    # A cached native identifier must still describe the same
                    # recording. A different recording matching this broad query
                    # may not reuse an earlier verified reference.
                    previous = SearchRequest(row["title"], title=row["title"], artist=row["artist"],
                                             album=row["album"], isrc=row["isrc"], strict_identity=True)
                    if (item.track_id == row["native_id"]
                            and match_score(previous,item)[0] >= 0.78
                            and match_score(request, item)[0] >= 0.78):
                        return current
                except Exception:
                    return None
            for row in await asyncio.gather(*(refresh(row) for row in saved)):
                if row is not None and row["id"] not in seen:
                    rows.append(row)
                    seen.add(row["id"])
    if not rows and error is not None:
        raise error
    rows.sort(key=lambda row: -match_score(request, Candidate.from_mapping(
        row, adapter.source_id, adapter.source_name, adapter.tier))[0])
    return rows

