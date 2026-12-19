"""Provider-neutral MyAudioSources audio discovery engine."""
from .core import Candidate, SearchRequest, find_best_audio, match_score, rank_candidates
from .media_probe import MediaProbeError, inspect_media_prefix, probe_media_url, probe_media_url_async
from .registry import RegistryError, SourceRegistry
from .http_json_adapter import HTTPJSONAdapterConfig, HTTPJSONAdapterError, HTTPJSONSourceAdapter
from .audius import AudiusAdapterError, AudiusSourceAdapter
from .internet_archive import InternetArchiveError, InternetArchiveSourceAdapter
from .metadata import (CachedMetadataEnricher, MetadataAdapterError, MetadataRecord, MetadataRelease, MusicBrainzMetadataAdapter, enrich_candidate_metadata)

__all__ = [
    "Candidate", "SearchRequest", "find_best_audio", "match_score", "rank_candidates",
    "MediaProbeError", "inspect_media_prefix", "probe_media_url", "probe_media_url_async",
    "RegistryError", "SourceRegistry",
    "HTTPJSONAdapterConfig", "HTTPJSONAdapterError", "HTTPJSONSourceAdapter",
    "AudiusAdapterError", "AudiusSourceAdapter",
    "InternetArchiveError", "InternetArchiveSourceAdapter",
    "MetadataAdapterError", "MetadataRecord", "MetadataRelease", "MusicBrainzMetadataAdapter",
    "CachedMetadataEnricher", "enrich_candidate_metadata",
]
