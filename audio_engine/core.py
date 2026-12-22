"""Provider-neutral audio source orchestration and candidate ranking."""
from __future__ import annotations
import re, unicodedata, asyncio, math
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Mapping, Protocol, Sequence

from .search_diagnostics import classify_search_error

SEARCH_TIMEOUT_SECONDS = 12
RESOLVE_TIMEOUT_SECONDS = 8
PROBE_TIMEOUT_SECONDS = 8
MAX_RESULTS_PER_SOURCE = 20

@dataclass(frozen=True)
class SearchRequest:
    query: str
    title: str = ""
    artist: str = ""
    album: str = ""
    duration_seconds: float | None = None
    isrc: str = ""
    browse: bool = False
    strict_identity: bool = False
    browse_kind: str = ""
    browse_leads: tuple[str, ...] = ()
    browse_pairs: tuple[tuple[str, str], ...] = ()
    intent_checked: bool = False

@dataclass
class Candidate:
    source_id: str
    source_name: str
    tier: str
    track_id: str
    title: str
    artist: str = ""
    album: str = ""
    duration_seconds: float | None = None
    isrc: str = ""
    stream_url: str = ""
    declared_codec: str = ""
    declared_quality: str = ""
    declared_sample_rate: int | None = None
    declared_bit_depth: int | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    source_file_title: str = ""

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any], source_id: str, source_name: str, tier: str):
        def number(value):
            return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        return cls(source_id, source_name, tier,
            str(row.get("id", row.get("track_id", "")))[:500],
            str(row.get("title", ""))[:300], str(row.get("artist", ""))[:300],
            str(row.get("album", ""))[:300], number(row.get("duration")),
            str(row.get("isrc", "")).strip().upper()[:20],
            str(row.get("stream_url", row.get("url", "")))[:4096],
            str(row.get("codec", row.get("format", ""))).lower()[:40],
            str(row.get("quality", row.get("audioQuality", "")))[:80],
            number(row.get("sampleRate")), number(row.get("bitDepth")),
            source_file_title=(row["file_title"] if source_id == "wikimedia-commons"
                               and isinstance(row.get("file_title"), str)
                               and len(row["file_title"]) <= 300 else ""))

class SourceAdapter(Protocol):
    source_id: str
    source_name: str
    tier: str
    async def search(self, request: SearchRequest) -> Sequence[Mapping[str, Any]]: ...
    async def resolve(self, candidate: Candidate) -> Mapping[str, Any]: ...

def _norm(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()

_VERSION_TERMS = (
    "radio edit", "sped up", "re recorded", "re-recorded", "a cappella",
    "acapella", "extended", "instrumental", "orchestral", "acoustic",
    "karaoke", "remaster", "remix", "slowed", "explicit", "clean",
    "demo", "live", "mono", "stereo",
)

def _version_markers(value: str) -> tuple[str, ...]:
    normalized = _norm(value)
    return tuple(sorted(term for term in _VERSION_TERMS
                        if re.search(r"\b" + re.escape(term) + r"\b", normalized)))

def _browse_norm(value):
    text = unicodedata.normalize("NFKC", value or "").casefold()
    return " ".join(re.findall(r"[^\W_]+", text, flags=re.UNICODE))

def _commons_browse_titles(candidate):
    """Native file labels are browse leads, not structured recording identities."""
    filename = candidate.source_file_title
    if (candidate.source_id != "wikimedia-commons" or not filename.startswith("File:")
            or not filename.lower().endswith(".flac")):
        return set()
    original = filename[5:-5]
    # Do not introduce a preview or a different explicit version as an alias.
    if (_preview_title(original) or _version_markers(original) != _version_markers(candidate.title)):
        return set()
    normalized = _browse_norm(original)
    if not normalized:
        return set()
    # Classical catalog filenames sometimes include a zero-padded movement
    # ordinal after a work identifier. Only that narrow formatting pattern
    # may be omitted; catalog numbers and all other words stay mandatory.
    shorter = re.sub(r"\b((?:bwv|hwv|rv|kv) \d+) 0[1-9] (?=[^\W\d_])",
                     r"\1 ", normalized, count=1)
    return {normalized, shorter}


def browse_match(request, candidate):
    query = _browse_norm(request.query)
    title = _browse_norm(candidate.title)
    artist = _browse_norm(candidate.artist)
    if not query or not title or not artist:
        return 0.0, {"identity": "browse_no_match", "reasons": ["browse_no_match"]}
    # Exact normalized phrases only; never turn a related title into a match.
    combined = {f"{title} {artist}", f"{artist} {title}", f"{title} by {artist}"}
    if request.browse_kind == "metadata_ambiguous":
        exact_query = query in combined or query in (title, artist, _browse_norm(candidate.album))
        score, kind = (0.86, "browse_catalog_choice") if exact_query and (title, artist) in request.browse_pairs else (0.0, "browse_no_match")
    elif request.browse_kind == "soundtrack":
        release_match = f" {query} " in f" {_browse_norm(candidate.album)} "
        supported = (title, artist) in request.browse_pairs
        # A catalog association alone does not establish the candidate release.
        score, kind = ((0.90, "browse_soundtrack_release") if release_match and supported else
                       (0.0, "browse_no_match"))
    elif request.browse_kind == "artist":
        # Only explicit featured-credit separators; never split band names on '&'.
        credits = {_browse_norm(part) for part in re.split(
            r"\s+(?:feat\.?|ft\.?|featuring)\s+", candidate.artist, flags=re.IGNORECASE)}
        score, kind = ((0.90, "browse_artist") if query == artist else
                       (0.82, "browse_featured_artist") if query in credits else
                       (0.0, "browse_no_match"))
    elif request.browse_kind == "album":
        score, kind = (0.90, "browse_album") if query == _browse_norm(candidate.album) else (0.0, "browse_no_match")
    elif query in combined:
        score, kind = 0.99, "browse_title_artist"
    elif query == artist:
        score, kind = 0.90, "browse_artist"
    elif query == title:
        score, kind = 0.86, "browse_title"
    elif query in _commons_browse_titles(candidate):
        score, kind = 0.84, "browse_source_file_title"
    else:
        score, kind = 0.0, "browse_no_match"
    return score, {"identity": kind, "reasons": [kind]}

def _positive_seconds(value):
    return (float(value) if isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and 0 < value <= 86400 else None)


def _valid_isrc(value):
    return bool(re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", str(value or "").upper()))


def _preview_title(value):
    # Do not mistake ordinary song names containing "sample" or "preview" for
    # snippets. Reject explicit suffix qualifiers; bare preview names remain ambiguous.
    return bool(re.search(r"(?i)(?:[\[(]\s*|\s[-–—:]\s*)(?:\d+\s*(?:s|sec|second)s?\s+)?(?:preview|snippet|teaser|sample|clip)(?:\s*[\])])?\s*$", value or ""))


def strict_recording_rejection(request, candidate):
    """Conservative recording/release checks for structured discovery requests."""
    if _preview_title(candidate.title) or candidate.evidence.get("preview_only") is True:
        return "explicit_preview"
    if request.browse and not any((request.artist, request.album, request.duration_seconds, request.isrc)):
        return None
    if request.isrc:
        if not _valid_isrc(request.isrc):
            return "invalid_requested_isrc"
        if not _valid_isrc(candidate.isrc):
            return "isrc_unconfirmed"
        if request.isrc.upper() != candidate.isrc.upper():
            return "isrc_mismatch"
    if not _browse_norm(request.title or request.query) or _browse_norm(request.title or request.query) != _browse_norm(candidate.title):
        return "strict_title_mismatch"
    if request.artist and (not _browse_norm(request.artist) or _browse_norm(request.artist) != _browse_norm(candidate.artist)):
        return "strict_artist_mismatch"
    if request.album and (not _browse_norm(request.album) or _browse_norm(request.album) != _browse_norm(candidate.album)):
        return "strict_release_unconfirmed"
    if request.duration_seconds is not None:
        expected, actual = _positive_seconds(request.duration_seconds), _positive_seconds(candidate.duration_seconds)
        if expected is None or actual is None:
            return "duration_unconfirmed"
        if abs(expected - actual) > max(3, min(8, expected * .02)):
            return "strict_duration_mismatch"
    return None


def media_qualification(candidate: Candidate, probe: Mapping[str, Any], resolver=None):
    """Check explicit preview evidence and header-derived recording length; unknown is not verified."""
    evidence = resolver if isinstance(resolver, Mapping) else {}
    access = str(evidence.get("access_class", "")).casefold()
    if (_preview_title(candidate.title) or candidate.evidence.get("preview_only") is True or access in {"preview", "preview_only", "sample", "snippet"}
            or evidence.get("preview_only") is True or evidence.get("is_preview") is True):
        return {"status": "rejected", "reason": "explicit_preview"}
    if probe.get("integrity") == "verified_lossy" and probe.get("detected_codec") == "mp3":
        if probe.get("mp3_duration_tag_conflict") is True:
            return {"status":"rejected","reason":"conflicting_mp3_duration_tags"}
        if probe.get("duration_evidence") not in {"mp3_xing_frame_count","mp3_info_frame_count","mp3_vbri_frame_count"}:
            return {"status":"duration_unverified","reason":"mp3_duration_tag_missing"}
        measured = _positive_seconds(probe.get("header_duration_seconds"))
        expected = _positive_seconds(candidate.duration_seconds)
        tagged_size, object_size = probe.get("mp3_tag_bytes"), probe.get("object_length")
        if (type(tagged_size) is int and type(object_size) is int and 0 < object_size < tagged_size):
            return {"status":"rejected","reason":"mp3_tag_exceeds_object_length"}
        if measured is None:
            return {"status":"duration_unverified","reason":"invalid_mp3_duration_tag"}
        result = {"measuredDurationSeconds":round(measured,3), "durationEvidence":probe["duration_evidence"]}
        if expected is None:
            return {**result,"status":"duration_unverified","reason":"catalog_duration_missing"}
        if abs(measured-expected) > max(3,min(8,expected*.02)):
            return {**result,"status":"rejected","reason":"media_duration_mismatch"}
        return {**result,"status":"duration_matched","reason":"mp3_frame_count_duration"}
    if probe.get("integrity") != "verified_flac":
        return {"status": "duration_unverified", "reason": "no_measured_duration"}
    rate, samples = probe.get("sample_rate"), probe.get("total_samples")
    depth, channels = probe.get("bit_depth"), probe.get("channels")
    if (type(rate) is not int or not 1 <= rate <= 655350
            or type(depth) is not int or not 4 <= depth <= 32
            or type(channels) is not int or not 1 <= channels <= 8
            or type(samples) is not int or not 0 <= samples < 2**36):
        return {"status": "rejected", "reason": "invalid_flac_streaminfo"}
    if not samples:
        return {"status": "duration_unverified", "reason": "unknown_flac_length"}
    measured = samples / rate
    expected = _positive_seconds(candidate.duration_seconds)
    if not _positive_seconds(measured):
        return {"status":"rejected", "reason":"invalid_media_duration"}
    result = {"measuredDurationSeconds": round(measured, 3)}
    if expected is None:
        return {**result, "status":"duration_unverified", "reason":"catalog_duration_missing"}
    if abs(measured - expected) > max(3, min(8, expected * .02)):
        return {**result, "status":"rejected", "reason":"media_duration_mismatch"}
    return {**result, "status":"duration_matched", "reason":"flac_streaminfo_duration"}


def match_score(request: SearchRequest, candidate: Candidate):
    if request.strict_identity:
        rejection = strict_recording_rejection(request, candidate)
        if rejection:
            return 0.0, {"identity": rejection, "reasons": [rejection]}
        if not request.browse or any((request.artist, request.album, request.duration_seconds, request.isrc)):
            # All supplied identity fields passed exact normalized comparison.
            # Missing artist is permitted for title-only search, not an asserted match.
            score = 1.0 if request.isrc else (0.99 if request.artist else 0.86)
            kind = "isrc_exact" if request.isrc else "strict_metadata_match"
            return score, {"identity": kind, "reasons": [kind],
                           "albumScore": 1.0 if request.album else 0.0}
    if request.browse and not any((request.artist, request.album, request.duration_seconds, request.isrc)):
        return browse_match(request, candidate)
    reasons = []
    wanted_title, got_title = _norm(request.title or request.query), _norm(candidate.title)
    wanted_artist, got_artist = _norm(request.artist), _norm(candidate.artist)
    wanted_versions = _version_markers(request.title or request.query)
    candidate_versions = _version_markers(candidate.title)
    if wanted_versions != candidate_versions:
        return 0.0, {"identity": "version_mismatch", "requestedVersions": list(wanted_versions),
                     "candidateVersions": list(candidate_versions), "reasons": ["version_mismatch"]}
    valid_isrc = lambda value: bool(re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", str(value or "").upper()))
    if valid_isrc(request.isrc) and valid_isrc(candidate.isrc) and request.isrc.upper() != candidate.isrc.upper():
        return 0.0, {"identity": "isrc_mismatch", "reasons": ["isrc_mismatch"]}
    album_score = (SequenceMatcher(None, _norm(request.album), _norm(candidate.album)).ratio()
                   if request.album and candidate.album else 0.0)
    if request.isrc and candidate.isrc and request.isrc.upper() == candidate.isrc.upper() and (not request.strict_identity or valid_isrc(request.isrc)):
        title_score = SequenceMatcher(None, wanted_title, got_title).ratio() if wanted_title and got_title else 1.0
        artist_score = SequenceMatcher(None, wanted_artist, got_artist).ratio() if wanted_artist and got_artist else 1.0
        duration_delta = abs(request.duration_seconds - candidate.duration_seconds) if request.duration_seconds and candidate.duration_seconds else 0
        if title_score < 0.55 or artist_score < 0.45 or duration_delta > 30:
            return 0.0, {"identity": "isrc_metadata_conflict", "titleScore": round(title_score, 3),
                         "artistScore": round(artist_score, 3), "durationDelta": round(duration_delta, 3),
                         "reasons": ["isrc_metadata_conflict"]}
        return 1.0, {"identity": "isrc_exact", "titleScore": round(title_score, 3),
                     "artistScore": round(artist_score, 3), "albumScore": round(album_score, 3),
                     "reasons": ["isrc_exact"]}
    title_score = SequenceMatcher(None, wanted_title, got_title).ratio() if wanted_title and got_title else 0.0
    artist_score = SequenceMatcher(None, wanted_artist, got_artist).ratio() if wanted_artist and got_artist else (0.5 if not wanted_artist else 0.0)
    if request.strict_identity and (title_score < 0.90 or (wanted_artist and artist_score < 0.90)
            or (request.duration_seconds and candidate.duration_seconds
                and abs(request.duration_seconds - candidate.duration_seconds) > 12)):
        return 0.0, {"identity": "strict_metadata_mismatch", "reasons": ["strict_metadata_mismatch"]}
    score = title_score * 0.72 + artist_score * 0.28
    if title_score >= 0.92: reasons.append("title_close")
    if artist_score >= 0.90: reasons.append("artist_close")
    if request.duration_seconds and candidate.duration_seconds:
        delta = abs(request.duration_seconds - candidate.duration_seconds)
        if delta <= 2: score += 0.08; reasons.append("duration_within_2s")
        elif delta <= 5: score += 0.03; reasons.append("duration_within_5s")
        elif delta > 12: score -= 0.20; reasons.append("duration_mismatch")
    if album_score >= 0.95: reasons.append("album_close")
    return max(0.0, min(score, 0.99)), {"identity": "fuzzy", "titleScore": round(title_score, 3),
        "artistScore": round(artist_score, 3), "albumScore": round(album_score, 3), "reasons": reasons}

def evidence_quality(candidate: Candidate):
    evidence = candidate.evidence
    integrity = evidence.get("integrity")
    if isinstance(evidence.get("mediaQualification"), Mapping) and evidence["mediaQualification"].get("status") == "rejected":
        return -1, "media_qualification_rejected"
    if integrity == "verified_flac": return 5, "flac_streaminfo_verified"
    if integrity == "verified_lossy":
        return 3, ("aac_adts_frame_headers_verified" if evidence.get("detected_codec") == "aac"
                   else "mp3_frame_headers_verified")
    if integrity == "valid_media_container":
        codec = str(evidence.get("detected_codec") or "")
        if codec:
            return 2, "codec_signature_detected_unverified"
        return 2, "container_verified_codec_unknown"
    if evidence.get("stream_probe") == "range_supported": return 1, "stream_reachable_range_supported_codec_unknown"
    if candidate.stream_url: return 0, "stream_url_unverified"
    return -1, "no_stream"

def rank_candidates(request: SearchRequest, candidates: Sequence[Candidate], minimum_match: float = 0.78):
    eligible = []
    for item in candidates:
        score, match = match_score(request, item)
        quality_rank, quality_label = evidence_quality(item)
        metadata = item.evidence.get("metadata_enrichment", {})
        metadata_status = metadata.get("metadata_status") if isinstance(metadata, Mapping) else ""
        metadata_conflict = metadata_status == "conflict"
        metadata_ambiguous = metadata_status == "ambiguous"
        range_state = item.evidence.get("stream_probe")
        transport_rank = 2 if range_state == "range_supported" else 1 if range_state == "range_ignored" else 0
        item.evidence.update({"match": match, "matchScore": round(score, 3), "qualityRank": quality_rank,
                              "qualityEvidence": quality_label, "transportRank": transport_rank,
                              "transportEvidence": ("range_supported" if transport_rank == 2 else
                                                    "range_ignored" if transport_rank == 1 else "transport_unverified"),
                              "metadataConflict": bool(metadata_conflict),
                              "metadataAmbiguous": bool(metadata_ambiguous),
                              "eligible": bool(item.stream_url and score >= minimum_match and quality_rank >= 1
                                               and not metadata_conflict and not metadata_ambiguous
                                               and (not request.strict_identity or quality_rank >= 2))})
        if item.evidence["eligible"]: eligible.append(item)
    # Browse lists are ordered by relevance before quality: an exact artist
    # match should precede an unrelated same-name track. Structured recording
    # substitutions retain the quality-first ranking after the identity gate.
    browse_only = request.browse and not any((request.artist, request.album, request.duration_seconds, request.isrc))
    return sorted(eligible, key=lambda x: (-float(x.evidence["matchScore"]) if browse_only else 0,
                                          -int(x.evidence["qualityRank"]), -int(x.evidence["transportRank"]),
                                          -float(x.evidence["matchScore"]),
                                          -float(x.evidence.get("match", {}).get("albumScore", 0.0)),
                                          -int(x.duration_seconds is not None), x.source_id, x.track_id))

async def _search_tier(adapters, request, probe_candidate, minimum_match, metadata_enricher=None,
                      source_diagnostics=None, deadline=None, early_accept=None):
    async def one(adapter):
        diagnostic = {
            "sourceId": adapter.source_id, "sourceName": adapter.source_name, "tier": adapter.tier,
            "status": "searching", "searchCount": 0, "candidateCount": 0, "resolvedCount": 0,
            "probeCount": 0, "probeFailures": 0, "resolveFailures": 0,
            "eligibleCount": 0, "rejectedCount": 0, "rejectedReasons": {},
            "identityQualifiedCount": 0, "identityRejectedCount": 0,
            "qualityEvidenceCount": 0, "qualityQualifiedCount": 0, "qualityRejectedCount": 0,
            "rangeSupportedCount": 0, "rangeIgnoredCount": 0, "rangeUnverifiedCount": 0,
        }
        try:
            rows = await asyncio.wait_for(adapter.search(request), timeout=SEARCH_TIMEOUT_SECONDS)
            rows = rows if isinstance(rows, Sequence) else []
            diagnostic["searchCount"] = len(rows)
            output = []
            for index, row in enumerate(rows):
                if index >= MAX_RESULTS_PER_SOURCE:
                    break
                if not isinstance(row, Mapping):
                    continue
                candidate = Candidate.from_mapping(row, adapter.source_id, adapter.source_name, adapter.tier)
                if not candidate.track_id or not candidate.title:
                    continue
                diagnostic["candidateCount"] += 1
                if request.strict_identity:
                    candidate.stream_url = ""
                    if row.get("preview_only") is True or row.get("is_preview") is True:
                        candidate.evidence["preview_only"] = True
                if request.strict_identity and match_score(request, candidate)[0] < minimum_match:
                    candidate.stream_url = ""
                    output.append(candidate)
                    continue
                try:
                    resolved = await asyncio.wait_for(adapter.resolve(candidate), timeout=RESOLVE_TIMEOUT_SECONDS)
                    if isinstance(resolved, Mapping):
                        candidate.stream_url = str(resolved.get("url", candidate.stream_url))[:4096]
                        candidate.declared_codec = str(resolved.get("codec", candidate.declared_codec))[:40].lower()
                        candidate.declared_quality = str(resolved.get("quality", candidate.declared_quality))[:80]
                        candidate.declared_sample_rate = resolved.get("sampleRate", candidate.declared_sample_rate)
                        candidate.declared_bit_depth = resolved.get("bitDepth", candidate.declared_bit_depth)
                        extra = resolved.get("evidence")
                        if isinstance(extra, Mapping):
                            candidate.evidence["resolverEvidence"] = dict(extra)
                    if candidate.stream_url:
                        diagnostic["resolvedCount"] += 1
                except Exception as exc:
                    diagnostic["resolveFailures"] += 1
                    candidate.evidence["resolutionError"] = type(exc).__name__
                if candidate.stream_url and probe_candidate:
                    diagnostic["probeCount"] += 1
                    try:
                        probe = await asyncio.wait_for(probe_candidate(candidate), timeout=PROBE_TIMEOUT_SECONDS)
                        if isinstance(probe, Mapping):
                            candidate.evidence.update(dict(probe))
                    except Exception as exc:
                        diagnostic["probeFailures"] += 1
                        candidate.evidence["probeError"] = type(exc).__name__
                output.append(candidate)
            if metadata_enricher:
                # Rank first so the metadata budget is spent on the strongest
                # identity/probe candidates, not arbitrary provider result order.
                metadata_shortlist = rank_candidates(request, output, minimum_match)[:5]
                # Metadata never supplies or changes media URLs.
                deadline = asyncio.get_running_loop().time() + 4.0
                for candidate in metadata_shortlist:
                    remaining = deadline - asyncio.get_running_loop().time()
                    if remaining <= 0:
                        break
                    try:
                        from .metadata import enrich_candidate_metadata
                        if candidate.isrc and hasattr(metadata_enricher, "lookup_isrc"):
                            records = await asyncio.wait_for(
                                metadata_enricher.lookup_isrc(candidate.isrc, limit=10),
                                timeout=remaining,
                            )
                        else:
                            title = candidate.title.replace("\\", "\\\\").replace('"', '\\"')
                            artist = candidate.artist.replace("\\", "\\\\").replace('"', '\\"')
                            query = 'recording:"' + title + '"'
                            if artist:
                                query += ' AND artist:"' + artist + '"'
                            records = await asyncio.wait_for(
                                metadata_enricher.search(query, limit=10),
                                timeout=remaining,
                            )
                        enrich_candidate_metadata(candidate, records)
                    except Exception as exc:
                        candidate.evidence["metadata_enrichment"] = {
                            "metadata_source": getattr(metadata_enricher, "source_id", "metadata"),
                            "metadata_status": "unavailable",
                            "metadata_error": type(exc).__name__,
                        }
            ranked = rank_candidates(request, output, minimum_match)
            diagnostic["eligibleCount"] = len(ranked)
            diagnostic["rejectedCount"] = max(0, len(output) - len(ranked))
            for candidate in output:
                identity_ok = (
                    float(candidate.evidence.get("matchScore", 0)) >= minimum_match
                    and not candidate.evidence.get("metadataConflict")
                    and not candidate.evidence.get("metadataAmbiguous")
                )
                diagnostic["identityQualifiedCount"] += int(identity_ok)
                diagnostic["identityRejectedCount"] += int(not identity_ok)
                if candidate.stream_url:
                    diagnostic["qualityEvidenceCount"] += 1
                    quality_ok = int(candidate.evidence.get("qualityRank", -1)) >= (2 if request.strict_identity else 1)
                    diagnostic["qualityQualifiedCount"] += int(quality_ok)
                    diagnostic["qualityRejectedCount"] += int(not quality_ok)
                if candidate.stream_url:
                    range_state = candidate.evidence.get("stream_probe")
                    if range_state == "range_supported":
                        diagnostic["rangeSupportedCount"] += 1
                    elif range_state == "range_ignored":
                        diagnostic["rangeIgnoredCount"] += 1
                    else:
                        diagnostic["rangeUnverifiedCount"] += 1
            for candidate in output:
                if candidate.evidence.get("eligible"):
                    continue
                reasons = []
                if not candidate.stream_url:
                    reasons.append("no_stream_url")
                elif int(candidate.evidence.get("qualityRank", -1)) < (2 if request.strict_identity else 1):
                    qualification = candidate.evidence.get("mediaQualification", {})
                    reasons.append("media_qualification_rejected" if isinstance(qualification, Mapping) and qualification.get("status") == "rejected" else "media_unverified")
                if float(candidate.evidence.get("matchScore", 0)) < minimum_match:
                    reasons.append("identity_below_threshold")
                if candidate.evidence.get("metadataConflict"):
                    reasons.append("metadata_conflict")
                if candidate.evidence.get("metadataAmbiguous"):
                    reasons.append("metadata_ambiguous")
                if not reasons:
                    reasons.append("candidate_ineligible")
                for reason in reasons:
                    diagnostic["rejectedReasons"][reason] = diagnostic["rejectedReasons"].get(reason, 0) + 1
            diagnostic["status"] = "matched" if ranked else ("no_eligible_match" if output else "no_candidates")
            return ranked
        except asyncio.CancelledError:
            diagnostic["status"] = "search_error"
            diagnostic["failureCode"] = "timeout"
            diagnostic["failureType"] = "TimeoutError"
            raise
        except Exception as exc:
            diagnostic["status"] = "search_error"
            diagnostic["failureType"] = type(exc).__name__
            diagnostic["failureCode"] = classify_search_error(exc)
            return []
        finally:
            if source_diagnostics is not None:
                source_diagnostics.append(diagnostic)
    if deadline is None:
        batches = await asyncio.gather(*(one(adapter) for adapter in adapters))
    else:
        tasks = [asyncio.create_task(one(adapter)) for adapter in adapters]
        try:
            loop=asyncio.get_running_loop()
            pending=set(tasks)
            completed=set()
            stop=deadline
            qualified=False
            while pending:
                done,pending=await asyncio.wait(pending,timeout=max(0,stop-loop.time()),
                                                return_when=asyncio.FIRST_COMPLETED)
                if not done:
                    break
                completed.update(done)
                # Only a fully qualified, request-quality candidate may shorten
                # the wait; preserve a brief window for competing sources.
                if early_accept and not qualified and any(
                        early_accept(item) for task in done if not task.cancelled()
                        for item in task.result()):
                    qualified=True
                    stop=min(stop,loop.time()+0.20)
            batches=[task.result() for task in tasks if task in completed and not task.cancelled()]
        finally:
            for task in tasks:
                if not task.done(): task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    return rank_candidates(request, [item for batch in batches for item in batch], minimum_match)

async def find_best_audio(request: SearchRequest, discovery_adapters: Sequence[SourceAdapter],
                          curated_adapters: Sequence[SourceAdapter], last_resort_adapters: Sequence[SourceAdapter],
                          probe_candidate=None, minimum_match: float = 0.78,
                          metadata_enricher=None, deadline=None, early_accept=None):
    from .query_intent import resolve_request_intent
    if not request.intent_checked:
        request = await resolve_request_intent(request, metadata_enricher)
    stages = (("discovery", discovery_adapters), ("curated", curated_adapters), ("last_resort", last_resort_adapters))
    searched = []
    source_diagnostics = []
    for stage_name, adapters in stages:
        if not adapters:
            continue
        searched.extend(a.source_id for a in adapters)
        ranked = await _search_tier(adapters, request, probe_candidate, minimum_match, metadata_enricher,
                                    source_diagnostics=source_diagnostics, deadline=deadline, early_accept=early_accept)
        if ranked:
            return {"status": "match_found", "stage": stage_name, "selected": ranked[0],
                    "alternatives": ranked[1:5], "searchedSources": searched,
                    "sourceDiagnostics": source_diagnostics}
    return {"status": "no_verified_match", "stage": "complete", "selected": None,
            "alternatives": [], "searchedSources": searched, "sourceDiagnostics": source_diagnostics}

