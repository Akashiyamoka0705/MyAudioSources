import unittest
from addon_server.provider_lifecycle import Incident as I, ProviderState as S
from scripts.watchdog_provider_incidents import recommend, repair_decision, incident_key, escalation_disposition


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


    def test_incident_identity_separates_generation_episode_and_provider(self):
        key = incident_key("muzo.primary", 1, 2, I.UPSTREAM_FAILURE)
        self.assertEqual(key, incident_key("muzo.primary", 1, 2, I.UPSTREAM_FAILURE))
        for other in (
            incident_key("muzo.primary", 2, 2, I.UPSTREAM_FAILURE),
            incident_key("muzo.primary", 1, 3, I.UPSTREAM_FAILURE),
            incident_key("serein.primary", 1, 2, I.UPSTREAM_FAILURE),
            incident_key("muzo.primary", 1, 2, I.ACCESS_DENIED),
        ):
            self.assertNotEqual(key, other)
        self.assertIsNone(incident_key("muzo.primary", True, 2, I.UPSTREAM_FAILURE))
        self.assertIsNone(incident_key("muzo.primary", 1, 2, I.UNKNOWN))

    def test_dedup_requires_verified_scope_and_receipts(self):
        key = incident_key("muzo.primary", 1, 2, I.UPSTREAM_FAILURE)
        self.assertEqual(escalation_disposition(key, {key}, scope_verified=True),
                         "existing_incident")
        self.assertEqual(escalation_disposition(key, set(), scope_verified=True),
                         "new_incident_review")
        self.assertEqual(escalation_disposition(key, None, scope_verified=True),
                         "evidence_review")
        self.assertEqual(escalation_disposition(key, {key}), "evidence_review")

    def test_dedup_rejects_noncanonical_keys(self):
        for key in (
            "provider-incident-v1:",
            "provider-incident-v1:muzo.primary:01:2:upstream_failure",
            "provider-incident-v1:muzo.primary:-1:2:upstream_failure",
            "provider-incident-v1:muzo.primary:1:2:healthy",
            "provider-incident-v1:unknown.primary:1:2:upstream_failure",
            "provider-incident-v1:muzo.primary:1:2:private-url",
            "provider-incident-v1:muzo.primary:9223372036854775808:2:upstream_failure",
            "provider-incident-v1:muzo.primary:1:2:upstream_failure\n",
        ):
            with self.subTest(key=key):
                self.assertEqual(escalation_disposition(key, {key}, scope_verified=True),
                                 "evidence_review")
        edge = incident_key("muzo.primary", 2**63 - 1, 0, I.UPSTREAM_FAILURE)
        self.assertEqual(escalation_disposition(edge, {edge}, scope_verified=True),
                         "existing_incident")
