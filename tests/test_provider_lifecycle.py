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


class SuspensionThresholdTests(unittest.TestCase):
    def test_repeated_fresh_track_failures(self):
        from addon_server.provider_lifecycle import ProbeEvidence as E, suspension_event
        self.assertEqual(suspension_event(tuple(E(i, Incident.TRACK_UNAVAILABLE, 1) for i in range(3))), "unknown")
        self.assertEqual(suspension_event(tuple(E(i, Incident.TRACK_UNAVAILABLE, 2) for i in range(2))), "degraded_evidence")
        self.assertEqual(suspension_event(tuple(E(i, Incident.TRACK_UNAVAILABLE, 2) for i in range(3))), "confirmed_incident")

    def test_server_and_endpoint_failures(self):
        from addon_server.provider_lifecycle import ProbeEvidence as E, suspension_event
        for incident in (Incident.UPSTREAM_FAILURE, Incident.ENDPOINT_UNAVAILABLE):
            self.assertEqual(suspension_event((E(1, incident),)), "degraded_evidence")
            self.assertEqual(suspension_event(tuple(E(i, incident) for i in range(3))), "confirmed_incident")

    def test_success_rate_limit_and_unknown_break_streak(self):
        from addon_server.provider_lifecycle import ProbeEvidence as E, suspension_event
        for incident in (Incident.HEALTHY, Incident.RATE_LIMITED, Incident.UNKNOWN):
            self.assertEqual(suspension_event((E(1, Incident.UPSTREAM_FAILURE), E(2, incident), E(3, Incident.UPSTREAM_FAILURE))), "degraded_evidence")
            self.assertEqual(suspension_event((E(1, incident),)), "unknown")

    def test_access_denial_and_duplicate_cycles(self):
        from addon_server.provider_lifecycle import ProbeEvidence as E, suspension_event
        self.assertEqual(suspension_event((E(1, Incident.ACCESS_DENIED),)), "confirmed_incident")
        self.assertEqual(suspension_event((E(1, Incident.UPSTREAM_FAILURE),)*3), "unknown")
        self.assertEqual(suspension_event((E(3, Incident.UPSTREAM_FAILURE), E(2, Incident.UPSTREAM_FAILURE))), "unknown")
        self.assertEqual(suspension_event(()), "unknown")


class RecoveryPlanningTests(unittest.TestCase):
    def test_backoff_and_retry_after(self):
        from addon_server.provider_lifecycle import ProviderState as S, plan_recovery
        def plan(incident, count=0, retry=None):
            return plan_recovery(S.SUSPENDED, incident, now=100,
                failed_cycles=count, authorized=True, retry_after_seconds=retry)
        self.assertEqual(plan(Incident.UPSTREAM_FAILURE).not_before, 3700)
        self.assertEqual(plan(Incident.UPSTREAM_FAILURE, 2).not_before, 14500)
        self.assertEqual(plan(Incident.UPSTREAM_FAILURE, 100).not_before, 86500)
        self.assertEqual(plan(Incident.RATE_LIMITED, retry=172800).not_before, 172900)
        self.assertIsNone(plan(Incident.RATE_LIMITED).not_before)

    def test_denied_endpoint_and_unknown_hold(self):
        from addon_server.provider_lifecycle import ProviderState as S, plan_recovery
        for incident in (Incident.ACCESS_DENIED, Incident.ENDPOINT_UNAVAILABLE,
                         Incident.UNKNOWN, Incident.HEALTHY):
            self.assertIsNone(plan_recovery(S.SUSPENDED, incident, now=100,
                failed_cycles=0, authorized=True).not_before)

    def test_disabled_unauthorized_and_invalid_inputs(self):
        from addon_server.provider_lifecycle import ProviderState as S, plan_recovery
        for state, auth, now, count, retry in (
            (S.DISABLED, True, 100, 0, None),
            (S.SUSPENDED, False, 100, 0, None),
            (S.SUSPENDED, True, -1, 0, None),
            (S.SUSPENDED, True, 100, -1, None),
            (S.SUSPENDED, True, 100, 0, -1),
            (S.SUSPENDED, True, 253402300799, 0, None),
        ):
            self.assertIsNone(plan_recovery(state, Incident.UPSTREAM_FAILURE,
                now=now, failed_cycles=count, authorized=auth,
                retry_after_seconds=retry).not_before)


class QualificationContractTests(unittest.TestCase):
    def test_all_stages_required_per_instance(self):
        from dataclasses import replace
        from addon_server.provider_lifecycle import QualificationEvidence as E, qualification_complete
        for provider in ("serein.primary", "serein.alternate", "muzo.primary"):
            evidence = E(provider, 2, 3, True, True, True, True, True, True, True)
            def check(value):
                return qualification_complete(value, provider=provider, generation=2, cycle=3)
            self.assertTrue(check(evidence))
            for field in ("authorized", "manifest", "search", "identity",
                          "resolution", "media_quality", "range_supported"):
                self.assertFalse(check(replace(evidence, **{field: False})))
                self.assertFalse(check(replace(evidence, **{field: 1})))
            self.assertFalse(check(replace(evidence, generation=1)))
            self.assertFalse(check(replace(evidence, cycle=2)))
            self.assertFalse(check(replace(evidence, provider="han.primary")))

    def test_han_requires_permission_and_quota(self):
        from dataclasses import replace
        from addon_server.provider_lifecycle import QualificationEvidence as E, qualification_complete
        evidence = E("han.primary", 0, 1, True, True, True, True, True, True, True)
        def check(value):
            return qualification_complete(value, provider="han.primary", generation=0, cycle=1)
        self.assertFalse(check(evidence))
        self.assertFalse(check(replace(evidence, quota_reserved=True)))
        self.assertFalse(check(replace(evidence, han_permission_verified=True)))
        self.assertTrue(check(replace(evidence, quota_reserved=True, han_permission_verified=True)))
        self.assertFalse(qualification_complete(evidence, provider="unknown", generation=0, cycle=1))


class RecoveryOutcomeTests(unittest.TestCase):
    def test_external_failures_do_not_trigger_internal_repair(self):
        from addon_server.provider_lifecycle import QualificationEvidence as E, RecoveryOutcome as O, recovery_outcome
        evidence = E("muzo.primary", 2, 3, authorized=True)
        for incident, expected in (
            (Incident.UPSTREAM_FAILURE, O.EXTERNAL_WAIT),
            (Incident.TRACK_UNAVAILABLE, O.EXTERNAL_WAIT),
            (Incident.ENDPOINT_UNAVAILABLE, O.CONFIGURATION_REVIEW),
            (Incident.ACCESS_DENIED, O.CONFIGURATION_REVIEW),
            (Incident.RATE_LIMITED, O.RATE_LIMIT_WAIT),
            (Incident.UNKNOWN, O.EVIDENCE_REVIEW),
            (Incident.HEALTHY, O.EVIDENCE_REVIEW),
        ):
            self.assertEqual(recovery_outcome(evidence, provider="muzo.primary",
                generation=2, cycle=3, incident=incident), expected)
        self.assertEqual(recovery_outcome(evidence, provider="muzo.primary",
            generation=2, cycle=3, incident=Incident.UNKNOWN,
            verified_internal_fault=True), O.INTERNAL_REPAIR)

    def test_complete_conflicting_and_stale_evidence(self):
        from addon_server.provider_lifecycle import QualificationEvidence as E, RecoveryOutcome as O, recovery_outcome
        evidence = E("serein.primary", 2, 3, True, True, True, True, True, True, True)
        def result(incident, generation=2, fault=False):
            return recovery_outcome(evidence, provider="serein.primary",
                generation=generation, cycle=3, incident=incident,
                verified_internal_fault=fault)
        self.assertEqual(result(Incident.HEALTHY), O.QUALIFIED)
        self.assertEqual(result(Incident.HEALTHY, generation=1), O.EVIDENCE_REVIEW)
        self.assertEqual(result(Incident.HEALTHY, fault=True), O.EVIDENCE_REVIEW)
        self.assertEqual(result(Incident.UPSTREAM_FAILURE), O.EVIDENCE_REVIEW)


class AvailabilityRoutingTests(unittest.TestCase):
    def test_order_and_exclusion(self):
        from addon_server.provider_lifecycle import eligible_fallbacks, FALLBACK_ORDER
        accepted = ("han.primary", "serein.alternate")
        self.assertEqual(eligible_fallbacks(FALLBACK_ORDER, accepted), ("serein.alternate",))
        self.assertEqual(eligible_fallbacks(FALLBACK_ORDER, accepted, han_activated=True),
                         ("serein.alternate", "han.primary"))
        self.assertEqual(eligible_fallbacks(FALLBACK_ORDER, FALLBACK_ORDER, after="serein.primary"),
                         ("serein.alternate", "muzo.primary"))
        self.assertEqual(eligible_fallbacks(FALLBACK_ORDER, ()), ())
        self.assertEqual(eligible_fallbacks(FALLBACK_ORDER, ("unknown",)), ())
        self.assertEqual(eligible_fallbacks(FALLBACK_ORDER, FALLBACK_ORDER, after="unknown"), ())
        self.assertEqual(eligible_fallbacks(FALLBACK_ORDER, FALLBACK_ORDER, han_activated=1), ())
