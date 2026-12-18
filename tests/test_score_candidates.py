import unittest
from scripts.score_candidates import score_candidate

class CandidateScoringTests(unittest.TestCase):
    def candidate(self, targets=("rechord", "bitchord")):
        return {"fullName": "owner/addon", "clientTargets": list(targets)}

    def test_unknown_evidence_is_not_a_pass_or_rank(self):
        result = score_candidate(self.candidate(), {})[0]
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIsNone(result["score"])
        self.assertFalse(result["rankEligible"])
        self.assertEqual(result["coveragePercent"], 0)

    def test_missing_license_blocks(self):
        inspection = {"inspectionStatus": "completed", "hasTests": True,
                      "hasManifestEvidence": True, "licenseSpdxId": None, "findings": []}
        result = score_candidate(self.candidate(), inspection)[0]
        self.assertEqual(result["status"], "blocked")
        self.assertIn("license_not_verified", result["blockReasons"])
        self.assertIsNone(result["score"])

    def test_critical_and_elevated_findings_block(self):
        for severity in ("critical", "elevated"):
            result = score_candidate(self.candidate(), {"licenseSpdxId": "MIT",
                "findings": [{"severity": severity}]})[0]
            self.assertEqual(result["status"], "blocked")

    def test_clients_are_separate(self):
        results = score_candidate(self.candidate(("bitchord",)), {})
        self.assertEqual(results[0]["status"], "not_targeted")
        self.assertEqual(results[1]["status"], "insufficient_evidence")

    def test_ai_relevance_does_not_prove_compatibility(self):
        inspection = {"licenseSpdxId": "MIT", "inspectionStatus": "completed",
                      "hasTests": True, "hasManifestEvidence": True, "findings": []}
        result = score_candidate(self.candidate(), inspection, {"relevance": "relevant"})[0]
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIsNone(result["score"])
        self.assertEqual(result["dimensions"]["protocol"]["state"], "unknown")

    def test_generic_fixture_status_without_evidence_ref_is_unknown(self):
        inspection = {"licenseSpdxId": "MIT", "inspectionStatus": "completed",
                      "hasTests": True, "hasManifestEvidence": True, "findings": []}
        ev = {"status": "passed"}
        result = score_candidate(self.candidate(), inspection, {"relevance": "relevant"},
                                 {"rechord": ev}, {"rechord": ev})[0]
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["dimensions"]["protocol"]["state"], "unknown")

    def test_provider_specific_evidence_only_enables_manual_review_score(self):
        inspection = {"licenseSpdxId": "MIT", "inspectionStatus": "completed",
                      "hasTests": True, "hasManifestEvidence": True, "findings": []}
        ev = {"status": "passed", "evidenceRef": "provider-test-report"}
        result = score_candidate(self.candidate(), inspection, {"relevance": "relevant"},
                                 {"rechord": ev}, {"rechord": ev})[0]
        self.assertEqual(result["status"], "evidence_ready_for_manual_review")
        self.assertIsNotNone(result["score"])
        self.assertFalse(result["rankEligible"])

if __name__ == "__main__":
    unittest.main()
