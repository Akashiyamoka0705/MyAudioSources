"""Classify free-text searches using metadata-only recording evidence."""
from dataclasses import dataclass
from typing import Sequence

from .core import _browse_norm, _preview_title, _version_markers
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
    for record in records[:40]:
        title, artist = _browse_norm(record.title), _browse_norm(record.artist)
        if not title or not artist or not record.record_id or _preview_title(record.title):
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
    # Explicit soundtrack queries may match release names with extra qualifiers.
    # Require the subject prefix and an explicit soundtrack marker in the release.
    if q.endswith(" soundtrack") and not groups["recording"] and not groups["title"] and not groups["artist"]:
        def soundtrack_release(record):
            subject = q.removesuffix(" soundtrack")
            for name in (record.album, *(release.title for release in record.releases)):
                normalized = _browse_norm(name)
                if (normalized.startswith(subject + " ") and
                        "soundtrack" in normalized.split()):
                    return True
            return False
        matches = tuple(r for r in records[:40] if r.record_id and _browse_norm(r.title)
                        and _browse_norm(r.artist) and not _preview_title(r.title) and soundtrack_release(r))
        if matches:
            return QueryIntent("soundtrack", matches)
    if groups["recording"]:
        matches = tuple(groups["recording"])
        return QueryIntent("recording" if len({(r.source_id, r.record_id) for r in matches}) == 1
                           else "ambiguous", matches)
    active = [kind for kind in ("artist", "title", "album") if groups[kind]]
    if not active:
        return QueryIntent("unknown")
    # A known artist commonly has a self-titled album; multiple distinct
    # exact-artist tracks are stronger browse evidence than a title collision.
    if len({_browse_norm(r.title) for r in groups["artist"]}) >= 2:
        return QueryIntent("artist", tuple(groups["artist"]))
    # A single exact title/artist pair can also be the name of its single
    # or album. Prefer the exact song-title interpretation in that case.
    title_pairs = {(_browse_norm(r.title), _browse_norm(r.artist)) for r in groups["title"]}
    if len(title_pairs) == 1 and not groups["artist"] and groups["album"]:
        if len({(r.source_id, r.record_id) for r in groups["title"]}) == 1:
            return QueryIntent("title", tuple(groups["title"]))
        return QueryIntent("ambiguous", tuple(groups["title"]))
    if len(active) > 1:
        return QueryIntent("ambiguous", tuple(r for r in records[:40]
                           if any(r in groups[k] for k in active)))
    kind = active[0]
    matches = tuple(groups[kind])
    if kind == "title" and len({(r.source_id, r.record_id) for r in matches}) > 1:
        kind = "ambiguous"
    return QueryIntent(kind, matches)


async def resolve_request_intent(request, metadata_enricher, *, constrain_ambiguous=False, timeout=4.0):
    """Refine unambiguous recording or exact-title queries; fail open."""
    import asyncio
    from dataclasses import replace

    if (metadata_enricher is None or request.intent_checked or not request.browse or
            any((request.title and _browse_norm(request.title) != _browse_norm(request.query),
                 request.artist, request.album,
                 request.duration_seconds is not None, request.isrc))):
        return request
    try:
        records = await asyncio.wait_for(
            metadata_enricher.search(request.query, limit=20), timeout=timeout)
        intent = classify_query(request.query, records)
    except Exception:
        return request
    if intent.kind == "soundtrack":
        pairs = tuple(dict.fromkeys((_browse_norm(r.title), _browse_norm(r.artist)) for r in intent.records))
        leads = tuple(dict.fromkeys((r.title + " " + r.artist)[:300] for r in intent.records))[:20]
        return replace(request, browse_kind="soundtrack", browse_pairs=pairs, browse_leads=leads, strict_identity=True)
    if intent.kind in {"artist", "album"}:
        leads = tuple(dict.fromkeys((r.title + " " + r.artist)[:300] for r in intent.records))[:20]
        return replace(request, browse_kind=intent.kind, browse_leads=leads, strict_identity=True)
    if intent.kind == "ambiguous" and constrain_ambiguous:
        # Browse choices may be genuine different recordings, but do not
        # return a same-name row absent from the catalog evidence.
        pairs = tuple(dict.fromkeys((_browse_norm(r.title), _browse_norm(r.artist))
                                     for r in intent.records))
        return replace(request, browse_kind="metadata_ambiguous", browse_pairs=pairs, strict_identity=True)
    if intent.kind not in {"recording", "title"}:
        return request
    record = intent.records[0]
    # A disambiguation-only version marker must not be silently discarded.
    if set(_version_markers(record.disambiguation)) - set(_version_markers(record.title)):
        return request
    return replace(request, title=record.title, artist=record.artist,
                   browse=False, strict_identity=True)
