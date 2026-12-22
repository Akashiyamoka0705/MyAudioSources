import unittest
from datetime import datetime, timedelta, timezone

from scripts.watchdog_evidence import expected_ticks, pages, build

END = datetime(2026, 12, 22, 14, 0, tzinfo=timezone.utc)


class EvidenceTests(unittest.TestCase):
    def test_frequent_schedule_counts_and_grace(self):
        self.assertEqual(expected_ticks([{"cron": "7,22,37,52 * * * *"}],
                         END-timedelta(hours=24), END), (96, 94))

    def test_daily_schedule_and_unknown_timezone(self):
        self.assertEqual(expected_ticks([{"cron": "47 6 * * *"}],
                         END-timedelta(hours=24), END), (1, 1))
        self.assertEqual(expected_ticks([{"cron": "0 2 * * 1"}],
                         END-timedelta(hours=24), END), (None, None))

    def test_window_boundary_counted_once(self):
        self.assertEqual(expected_ticks([{"cron": "0 * * * *"}],
                         END-timedelta(hours=24), END), (24, 22))

    def test_duplicate_page_fails_closed(self):
        rows = [{"id": i} for i in range(100)]
        data, complete = pages(lambda _: rows, "items")
        self.assertEqual(len(data), 100)
        self.assertFalse(complete)

    def test_distinguish_schedule_and_push(self):
        runs = [{"id": 1, "workflow_id": 10, "created_at": "2026-12-22T13:52:00Z",
                 "event": "schedule", "status": "completed", "conclusion": "success"},
                {"id": 2, "workflow_id": 10, "created_at": "2026-12-22T13:50:00Z",
                 "event": "push", "status": "completed", "conclusion": "failure", "run_attempt": 2}]
        def fetch(path):
            if path.startswith("actions/runs"):
                return {"workflow_runs": runs}
            if path.startswith("actions/workflows"):
                return {"workflows": [{"id": 10, "path": ".github/workflows/provider-health-check.yml",
                                       "state": "active"}]}
            return [{"id": 5, "number": 5, "title": "[OpenAI intervention needed] monitor"}]
        result = build(fetch, lambda _: [{"cron": "7,22,37,52 * * * *"}], END)
        self.assertEqual(result["openEscalations"], [5])
        self.assertEqual(result["failedRunCount"], 1)
        row = result["workflowLedger"][0]
        self.assertEqual((row["observed"], row["newRuns"], row["missed"]), (1, 2, 93))
        self.assertEqual(row["latestRunId"], 1)
