import unittest

from addon_server.provider_lifecycle import Incident as I
from scripts.watchdog_credential_expiry import ExpirySource, credential_expiry_advice


class CredentialExpiryTests(unittest.TestCase):
    def advice(self, incident=I.ACCESS_DENIED, **kwargs):
        inputs = dict(generation=2, evidence_generation=2, source=ExpirySource.OFFICIAL_METADATA,
                      expiry_at=1000, observed_at=999, now=1000,
                      scope_verified=True, clock_verified=True)
        inputs.update(kwargs)
        return credential_expiry_advice("muzo.primary", incident, **inputs)

    def test_http_status_alone_does_not_prove_expiry(self):
        for incident in (I.ACCESS_DENIED, I.ENDPOINT_UNAVAILABLE, I.UPSTREAM_FAILURE,
                         I.RATE_LIMITED, I.TRACK_UNAVAILABLE):
            result = credential_expiry_advice("muzo.primary", incident)
            self.assertEqual(result["status"], "expiry_unverified")
            self.assertFalse(result["automatic_renewal"])
            self.assertFalse(result["automatic_retry"])
            self.assertFalse(result["provider_activation"])

    def test_official_expired_evidence_still_requires_review(self):
        r = self.advice()
        self.assertEqual(r["status"], "expiry_confirmed")
        self.assertEqual(r["action"], "private_operator_review")
        self.assertFalse(r["automatic_renewal"])
        r = self.advice(source=ExpirySource.OPERATOR_VERIFIED_OFFICIAL_EVIDENCE,
                        renewal_authorized=True, renewal_method_verified=True)
        self.assertEqual(r["action"], "authorized_renewal_review")
        self.assertFalse(r["automatic_renewal"])
        self.assertFalse(r["provider_activation"])

    def test_future_expiry_is_not_confirmation_of_valid_credentials(self):
        r = self.advice(expiry_at=1001, renewal_authorized=True, renewal_method_verified=True)
        self.assertEqual(r["status"], "expiry_not_reached")
        self.assertEqual(r["action"], "configuration_review")

    def test_invalid_untrusted_or_stale_evidence_stops_renewal(self):
        for change in (
            dict(scope_verified=False), dict(scope_verified=1), dict(clock_verified=False),
            dict(clock_verified=1), dict(source="official_metadata"), dict(source=None),
            dict(evidence_generation=1), dict(generation=True), dict(expiry_at=True),
            dict(expiry_at=-1), dict(expiry_at=2**63), dict(now=None),
            dict(observed_at=699), dict(observed_at=1001),
        ):
            with self.subTest(change=change):
                r = self.advice(renewal_authorized=True, renewal_method_verified=True, **change)
                self.assertEqual(r["status"], "expiry_unverified")
                self.assertEqual(r["action"], "configuration_review")
                self.assertFalse(r["automatic_renewal"])

    def test_authorization_and_method_require_strict_booleans(self):
        for auth, method in ((False, True), (True, False), (1, True), (True, 1)):
            self.assertEqual(self.advice(renewal_authorized=auth,
                                        renewal_method_verified=method)["action"],
                             "private_operator_review")

    def test_freshness_boundary_and_invalid_provider(self):
        self.assertEqual(self.advice(observed_at=700)["status"], "expiry_confirmed")
        r = credential_expiry_advice("https://example.invalid/private", I.ACCESS_DENIED,
                                    generation=2, evidence_generation=2,
                                    source=ExpirySource.OFFICIAL_METADATA,
                                    expiry_at=1000, observed_at=999, now=1000,
                                    scope_verified=True, clock_verified=True)
        self.assertEqual(r["status"], "expiry_unverified")
        self.assertNotIn("private", str(r))
        self.assertFalse(r["automatic_renewal"])
