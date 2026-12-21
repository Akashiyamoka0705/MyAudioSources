"""Classify free-text searches using metadata-only recording evidence."""
from dataclasses import dataclass
from typing import Sequence

from .core import _browse_norm
from .metadata import MetadataRecord


@dataclass(frozen=True)
class QueryIntent:
    kind: str
    records: tuple[MetadataRecord, ...] = ()


def classify_query(query: str, records: Sequence[MetadataRecord]) -> QueryIntent:
    """Exact Unicode-normalized matches only; never infer playback availability.

    Multiple recording IDs remain ambiguous, even when their titles agree.
    Artist/title collisions are surfaced rather than silently selecting one.
    """
    q = _browse_norm(query)
    if not q:
        return QueryIntent("unknown")
    groups = {"recording": [], "artist": [], "title": [], "album": []}
    for record in records[:20]:
        title, artist = _browse_norm(record.title), _browse_norm(record.artist)
        if not title or not artist or not record.record_id:
            continue
        if q in (f"{title} {artist}", f"{artist} {title}", f"{title} by {artist}"):
            groups["recording"].append(record)
        if q == artist:
            groups["artist"].append(record)
        if q == title:
            groups["title"].append(record)
        if q == _browse_norm(record.album) or any(
            q == _browse_norm(release.title) for release in record.releases
        ):
            groups["album"].append(record)
    if groups["recording"]:
        matches = tuple(groups["recording"])
        return QueryIntent("recording" if len({r.record_id for r in matches}) == 1
                           else "ambiguous", matches)
    active = [kind for kind in ("artist", "title", "album") if groups[kind]]
    if not active:
        return QueryIntent("unknown")
    if len(active) > 1:
        return QueryIntent("ambiguous", tuple(r for r in records[:20]
                           if any(r in groups[k] for k in active)))
    kind = active[0]
    matches = tuple(groups[kind])
    if kind == "title" and len({r.record_id for r in matches}) > 1:
        kind = "ambiguous"
    return QueryIntent(kind, matches)


async def resolve_request_intent(request, metadata_enricher):
    """Refine unambiguous recording or exact-title queries; fail open."""
    import asyncio
    from dataclasses import replace

    if (metadata_enricher is None or not request.browse or
            any((request.title and _browse_norm(request.title) != _browse_norm(request.query),
                 request.artist, request.album,
                 request.duration_seconds is not None, request.isrc))):
        return request
    try:
        records = await asyncio.wait_for(
            metadata_enricher.search(request.query, limit=10), timeout=4.0)
        intent = classify_query(request.query, records)
    except Exception:
        return request
    if intent.kind not in {"recording", "title"}:
        return request
    record = intent.records[0]
    return replace(request, title=record.title, artist=record.artist,
                   browse=False, strict_identity=True)
