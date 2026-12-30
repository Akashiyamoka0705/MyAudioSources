import unittest
from addon_server.provider_lifecycle import Incident as I, ProviderState as S
from scripts.watchdog_provider_incidents import recommend


class WatchdogIncidentTests(unittest.TestCase):
    def test_external_incidents_do_not_request_internal_repair(self):
        for state in S:
            for incident, expected in (
                (I.UPSTREAM_FAILURE, "external_wait"),
                (I.TRACK_UNAVAILABLE, "track_evidence_review"),
                (I.ACCESS_DENIED, "configuration_review"),
                (I.ENDPOINT_UNAVAILABLE, "configuration_review"),
                (I.RATE_LIMITED, "rate_limit_wait"),
            ):
                self.assertEqual(recommend("muzo.primary", state, incident), expected)

    def test_internal_fault_requires_consistent_evidence(self):
        self.assertEqual(recommend("muzo.primary", S.SUSPENDED, I.UNKNOWN,
                                   verified_internal_fault=True), "internal_repair_review")
        self.assertEqual(recommend("muzo.primary", S.SUSPENDED, I.UPSTREAM_FAILURE,
                                   verified_internal_fault=True), "evidence_review")

    def test_healthy_does_not_reactivate(self):
        for state in (S.SUSPENDED, S.RECOVERING):
            self.assertEqual(recommend("muzo.primary", state, I.HEALTHY), "qualification_review")

    def test_invalid_inputs(self):
        self.assertEqual(recommend("unknown", S.AVAILABLE, I.HEALTHY), "evidence_review")
        self.assertEqual(recommend("muzo.primary", "available", I.HEALTHY), "evidence_review")
        self.assertEqual(recommend("muzo.primary", S.AVAILABLE, I.UNKNOWN,
                                   verified_internal_fault=1), "evidence_review")
