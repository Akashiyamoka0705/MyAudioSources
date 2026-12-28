import unittest
from scripts.discover_candidates import select_candidates


def record(name, stars, queries):
    return {"fullName": name, "stars": stars, "matchedQueries": queries}


class CandidateSelectionTests(unittest.TestCase):
    def test_low_star_independent_lead_retained(self):
        rows = [record("a/one", 100, ["addon"]),
                record("a/two", 90, ["addon"]),
                record("b/one", 1, ["independent"])]
        result = select_candidates(rows, ["independent"], 2, 1)
        self.assertEqual({r["fullName"] for r in result}, {"a/one", "b/one"})

    def test_unused_reserve_filled(self):
        rows = [record("a/one", 100, ["addon"]), record("a/two", 90, ["addon"])]
        self.assertEqual(len(select_candidates(rows, ["independent"], 2, 1)), 2)

    def test_overlap_not_duplicated(self):
        rows = [record("a/one", 100, ["addon", "independent"]),
                record("a/two", 90, ["addon"])]
        self.assertEqual(len(select_candidates(rows, ["independent"], 2, 1)), 2)

    def test_reserve_cannot_exceed_total(self):
        rows = [record("a/one", 100, ["independent"]), record("a/two", 90, ["independent"])]
        self.assertEqual(len(select_candidates(rows, ["independent"], 1, 40)), 1)
