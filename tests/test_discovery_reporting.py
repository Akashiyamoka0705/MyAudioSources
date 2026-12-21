import unittest
from datetime import datetime, timezone

from audio_engine.core import Candidate
from audio_engine.reporting import build_discovery_run_report


class DiscoveryRunReportTests(unittest.TestCase):
    def test_report_maps_runtime_diagnostics_without_private_track_data(self):
        selected = Candidate("source-a", "Source A", "discovery", "track-secret",
                              "Private Track Title", "Private Artist",
                              stream_url="https://media.example/private-token")
        selected.evidence.update({"stream_probe": "range_supported", "integrity": "verified_flac"})
        result = {
            "status": "match_found",
            "selected": selected,
            "alternatives": [],
            "sourceDiagnostics": [{
                "sourceId": "source-a", "sourceName": "Source A", "tier": "discovery",
                "status": "matched", "searchCount": 8, "candidateCount": 3,
                "resolvedCount": 2, "probeCount": 2, "probeFailures": 0,
                "resolveFailures": 1, "eligibleCount": 1, "rejectedCount": 2,
                "rejectedReasons": {"identity_below_threshold": 1, "media_unverified": 1},
                "identityQualifiedCount": 2, "identityRejectedCount": 1,
                "qualityEvidenceCount": 2, "qualityQualifiedCount": 1, "qualityRejectedCount": 1,
                "rangeSupportedCount": 1, "rangeIgnoredCount": 0, "rangeUnverifiedCount": 1,
            }],
        }
        report = build_discovery_run_report(
            result, run_id="test-run-1", trigger="manual",
            generated_at=datetime(2026, 12, 20, tzinfo=timezone.utc),
        )
        self.assertEqual(report["pipelineStatus"], "completed_with_qualified_sources")
        self.assertEqual(report["sourceTiers"]["discovery"]["qualifiedSources"], 1)
        self.assertEqual(report["stages"]["catalog_search"]["status"], "passed")
        self.assertEqual(report["stages"]["transport_verification"]["passedCount"], 1)
        serialized = str(report)
        for private in ("Private Track Title", "Private Artist", "private-token", "track-secret"):
            self.assertNotIn(private, serialized)

    def test_empty_search_is_not_reported_as_provider_failure(self):
        result = {
            "status": "no_verified_match", "selected": None, "alternatives": [],
            "sourceDiagnostics": [{
                "sourceId": "source-empty", "tier": "discovery", "status": "no_candidates",
                "candidateCount": 0, "resolvedCount": 0, "probeCount": 0,
                "eligibleCount": 0, "rejectedReasons": {},
                "identityQualifiedCount": 0, "identityRejectedCount": 0,
                "qualityEvidenceCount": 0, "qualityQualifiedCount": 0, "qualityRejectedCount": 0,
                "rangeSupportedCount": 0, "rangeIgnoredCount": 0, "rangeUnverifiedCount": 0,
            }],
        }
        report = build_discovery_run_report(
            result, run_id="empty-run",
            configured_sources={"discovery": ["source-empty"], "curated": ["curated-source"], "last_resort": []},
        )
        self.assertEqual(report["pipelineStatus"], "completed_without_qualified_sources")
        self.assertEqual(report["sourceTiers"]["curated"]["configuredSources"], 1)
        self.assertEqual(report["sourceTiers"]["curated"]["attemptedSources"], 0)
        self.assertEqual(report["stages"]["catalog_search"]["status"], "passed")
        self.assertEqual(report["stages"]["recording_identity"]["status"], "no_candidates")
        self.assertEqual(report["providerHealth"]["status"], "not_checked")

    def test_total_search_outage_is_failed_not_empty_catalog(self):
        result = {
            "status": "no_verified_match", "sourceDiagnostics": [
                {"sourceId": "a", "tier": "discovery", "status": "search_error"},
                {"sourceId": "b", "tier": "last_resort", "status": "search_error"},
            ],
        }
        report = build_discovery_run_report(result, run_id="outage-run")
        self.assertEqual(report["pipelineStatus"], "failed")
        self.assertEqual(report["stages"]["catalog_search"]["status"], "failed")

    def test_partial_source_outage_is_not_reported_as_complete(self):
        result = {
            "status": "no_verified_match", "sourceDiagnostics": [
                {"sourceId": "a", "tier": "discovery", "status": "no_candidates"},
                {"sourceId": "b", "tier": "last_resort", "status": "search_error"},
            ],
        }
        report = build_discovery_run_report(result, run_id="partial-run")
        self.assertEqual(report["pipelineStatus"], "partial")
        self.assertEqual(report["stages"]["catalog_search"]["status"], "partial")

    def test_stream_resolution_failure_makes_run_partial(self):
        result = {
            "status": "no_verified_match", "sourceDiagnostics": [{
                "sourceId": "a", "tier": "discovery", "status": "no_eligible_match",
                "candidateCount": 2, "resolvedCount": 1, "resolveFailures": 1,
                "probeCount": 1, "probeFailures": 0, "eligibleCount": 0,
                "rejectedReasons": {"identity_below_threshold": 1},
            }],
        }
        report = build_discovery_run_report(result, run_id="resolver-partial-run")
        self.assertEqual(report["pipelineStatus"], "partial")

    def test_no_configured_sources_is_blocked(self):
        report = build_discovery_run_report(
            {"status": "no_verified_match", "sourceDiagnostics": []}, run_id="blocked-run",
            configured_sources={"discovery": [], "curated": [], "last_resort": []},
        )
        self.assertEqual(report["pipelineStatus"], "blocked")

    def test_unexecuted_gates_are_explicitly_not_tested(self):
        report = build_discovery_run_report(
            {"status": "no_verified_match", "sourceDiagnostics": []}, run_id="not-run"
        )
        for key in ("candidate_discovery", "policy_screening", "static_adapter_review",
                    "connector_qualification", "rechord_compatibility"):
            self.assertEqual(report["stages"][key]["status"], "not_tested")

    def test_invalid_trigger_and_run_id_are_rejected(self):
        with self.assertRaises(ValueError):
            build_discovery_run_report({}, run_id="x", trigger="unknown")
        with self.assertRaises(ValueError):
            build_discovery_run_report({}, run_id="")


