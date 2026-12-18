import unittest

from scripts.ai_assess_candidates import select_for_assessment


class AIAssessmentGateTests(unittest.TestCase):
    def test_excludes_docs_only_repo_without_manifest_evidence(self):
        candidates = [{
            "fullName": "owner/docs-only",
            "triageEligibility": "eligible",
            "filterScore": 9,
        }]
        inspections = {"inspections": [{
            "fullName": "owner/docs-only",
            "inspectionStatus": "completed",
            "hasManifestEvidence": False,
            "fileCountInspected": 1,
            "findings": [],
        }]}
        self.assertEqual(select_for_assessment(candidates, inspections), [])

    def test_includes_inspected_manifest_candidate(self):
        candidates = [{
            "fullName": "owner/rechord-addon",
            "triageEligibility": "eligible",
            "filterScore": 9,
            "clientTargets": ["rechord"],
        }]
        inspections = {"inspections": [{
            "fullName": "owner/rechord-addon",
            "inspectionStatus": "completed",
            "hasManifestEvidence": True,
            "fileCountInspected": 3,
            "hasTests": True,
            "riskLevel": "elevated",
            "findings": [{"code": "license_not_found", "severity": "elevated"}],
        }]}
        selected = select_for_assessment(candidates, inspections)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["inspectionRiskLevel"], "elevated")
        self.assertTrue(selected[0]["hasManifestEvidence"])


if __name__ == "__main__":
    unittest.main()
