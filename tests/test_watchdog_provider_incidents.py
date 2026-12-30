import unittest
from addon_server.provider_lifecycle import Incident as I, ProviderState as S
from scripts.watchdog_provider_incidents import recommend, repair_decision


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

    def test_suspended_external_failure_remains_visible(self):
        for incident in (I.UPSTREAM_FAILURE, I.ACCESS_DENIED, I.RATE_LIMITED,
                         I.TRACK_UNAVAILABLE, I.ENDPOINT_UNAVAILABLE):
            result = repair_decision("muzo.primary", S.SUSPENDED, incident,
                                     scope_verified=True)
            self.assertTrue(result["expected_suspended_failure"])
            self.assertTrue(result["report_visible"])
            self.assertFalse(result["internal_repair_review"])
            self.assertFalse(result["automatic_retry"])

    def test_scope_and_internal_fault_are_not_suppressed(self):
        for verified in (False, 1, None):
            result = repair_decision("muzo.primary", S.SUSPENDED,
                                     I.UPSTREAM_FAILURE, scope_verified=verified)
            self.assertEqual(result["action"], "evidence_review")
            self.assertFalse(result["expected_suspended_failure"])
        result = repair_decision("muzo.primary", S.SUSPENDED, I.UNKNOWN,
                                 scope_verified=True, verified_internal_fault=True)
        self.assertTrue(result["internal_repair_review"])
        self.assertFalse(result["expected_suspended_failure"])
        self.assertTrue(result["report_visible"])
        for state in (S.AVAILABLE, S.DEGRADED, S.RECOVERING, S.DISABLED):
            self.assertFalse(repair_decision("muzo.primary", state, I.UPSTREAM_FAILURE,
                                            scope_verified=True)["expected_suspended_failure"])
