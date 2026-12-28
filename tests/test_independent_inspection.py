import unittest
from scripts.inspect_candidates import select_repositories, independent_evidence


class IndependentInspectionTests(unittest.TestCase):
    def test_reserved_slots(self):
        addons = [{"triageEligibility": "eligible"} for _ in range(20)]
        leads = [{"independentReview": "metadata_lead"} for _ in range(10)]
        selected = select_repositories(addons + leads)
        self.assertEqual(len(selected), 20)
        self.assertEqual(sum(x.get("independentReview") == "metadata_lead" for x in selected), 5)

    def test_unused_slots_return_to_addons(self):
        addons = [{"triageEligibility": "eligible"} for _ in range(20)]
        self.assertEqual(len(select_repositories(addons)), 20)

    def test_no_duplicate_classification(self):
        dual = {"triageEligibility": "eligible", "independentReview": "metadata_lead"}
        self.assertEqual(select_repositories([dual]), [dual])

    def test_documentation_never_qualifies_playback(self):
        evidence = independent_evidence({"README.md": "Creative Commons music search API. API key, rate limit, FLAC and preview."})
        for key in ("searchMentioned", "apiMentioned", "rightsMentioned",
                    "accessConditionsMentioned", "previewMentioned", "losslessMentioned"):
            self.assertTrue(evidence[key])
        self.assertEqual(evidence["authorization"], "unverified")
        self.assertEqual(evidence["playback"], "unverified")

    def test_source_code_not_documentation(self):
        evidence = independent_evidence({"app.py": "FLAC public domain API"})
        self.assertFalse(evidence["losslessMentioned"])
        self.assertFalse(evidence["rightsMentioned"])
        self.assertEqual(evidence["authorization"], "unverified")
