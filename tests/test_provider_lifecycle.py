import unittest

from addon_server.provider_lifecycle import Incident, Observation, classify


class ProviderClassificationTests(unittest.TestCase):
    def test_stage_specific_not_found(self):
        for status in (404, 410):
            self.assertEqual(classify(Observation("stream", status)), Incident.TRACK_UNAVAILABLE)
            for stage in ("manifest", "search"):
                self.assertEqual(classify(Observation(stage, status)), Incident.ENDPOINT_UNAVAILABLE)

    def test_access_and_rate_limit_distinct(self):
        for status in (401, 403):
            self.assertEqual(classify(Observation("manifest", status)), Incident.ACCESS_DENIED)
        self.assertEqual(classify(Observation("search", 429)), Incident.RATE_LIMITED)

    def test_transport_and_server_failure(self):
        for status in (500, 502, 503, 504, 599):
            self.assertEqual(classify(Observation("stream", status)), Incident.UPSTREAM_FAILURE)
        self.assertEqual(classify(Observation("manifest", transport_failure=True)), Incident.UPSTREAM_FAILURE)

    def test_success_requires_validation(self):
        self.assertEqual(classify(Observation("search", 200, validated=True)), Incident.HEALTHY)
        self.assertEqual(classify(Observation("search", 200)), Incident.UNKNOWN)

    def test_unknown_or_conflicting_evidence(self):
        for observation in (Observation("other", 503), Observation("search", 400),
                            Observation("search", 200, transport_failure=True),
                            Observation("search"), Observation("stream", True)):
            self.assertEqual(classify(observation), Incident.UNKNOWN)


class ProviderTransitionTests(unittest.TestCase):
    def test_suspension_and_recovery(self):
        from addon_server.provider_lifecycle import ProviderState as S, transition, normal_routing_allowed
        state = transition(S.AVAILABLE, "degraded_evidence")
        self.assertEqual(state, S.DEGRADED)
        state = transition(state, "confirmed_incident")
        self.assertEqual(state, S.SUSPENDED)
        self.assertFalse(normal_routing_allowed(state))
        self.assertEqual(transition(state, "qualified_success"), S.SUSPENDED)
        state = transition(state, "authorized_recovery_due")
        self.assertEqual(state, S.RECOVERING)
        self.assertFalse(normal_routing_allowed(state))
        self.assertEqual(transition(state, "recovery_failed"), S.SUSPENDED)
        self.assertEqual(transition(state, "qualified_success"), S.AVAILABLE)

    def test_operator_disable_is_sticky(self):
        from addon_server.provider_lifecycle import ProviderState as S, transition, normal_routing_allowed
        for state in S:
            self.assertEqual(transition(state, "operator_disable"), S.DISABLED)
        for event in ("qualified_success", "authorized_recovery_due", "confirmed_incident", "unknown"):
            self.assertEqual(transition(S.DISABLED, event), S.DISABLED)
        self.assertFalse(normal_routing_allowed(S.DISABLED))
        self.assertEqual(transition(S.DISABLED, "operator_enable"), S.SUSPENDED)

    def test_degraded_and_unknown(self):
        from addon_server.provider_lifecycle import ProviderState as S, transition, normal_routing_allowed
        self.assertTrue(normal_routing_allowed(S.AVAILABLE))
        self.assertTrue(normal_routing_allowed(S.DEGRADED))
        self.assertEqual(transition(S.DEGRADED, "qualified_success"), S.AVAILABLE)
        for state in S:
            self.assertEqual(transition(state, "unknown"), state)
