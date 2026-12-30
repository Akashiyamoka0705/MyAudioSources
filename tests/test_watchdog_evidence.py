import unittest
from datetime import datetime, timedelta, timezone

from scripts.watchdog_evidence import expected_ticks, pages, build, provider_cadence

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
        cadence = result["providerHealthCadence"]
        self.assertEqual(cadence["scheduledRunCount"], 1)
        self.assertEqual(cadence["nonScheduledRunCount"], 1)
        self.assertEqual(cadence["gapThresholdSeconds"], 1800)
        self.assertEqual(cadence["provisionalMaturedRunDeficit"], 93)
        self.assertEqual(cadence["deliveryState"], "no_interarrival_gap_observed")

    def test_provider_cadence_separates_gaps_retry_and_status(self):
        def run(ident, minutes, *, event="schedule", attempt=1, status="completed", conclusion="success"):
            created = END - timedelta(minutes=minutes)
            return {"id": ident, "event": event, "created_at": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "updated_at": (created + timedelta(seconds=20)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "run_attempt": attempt, "status": status, "conclusion": conclusion}
        rows = [run(4, 5, status="queued", conclusion=None), run(2, 60, attempt=2),
                run(9, 40, event="push"), run(1, 120), run(3, 30, conclusion="cancelled")]
        info = provider_cadence(rows, END-timedelta(hours=24), END, 30)
        self.assertEqual(info["scheduledRunCount"], 4)
        self.assertEqual(info["deliveryState"], "interarrival_gaps_observed")
        self.assertEqual(info["nonScheduledRunCount"], 1)
        self.assertEqual(info["scheduledStatusCounts"], {"completed": 3, "queued": 1})
        self.assertEqual(info["scheduledConclusionCounts"], {"cancelled": 1, "pending": 1, "success": 2})
        self.assertEqual(info["retriedRunCount"], 1)
        self.assertEqual(info["longestInterarrivalSeconds"], 3600)
        self.assertEqual(info["interarrivalGapCountAboveThreshold"], 1)
        self.assertEqual([(g["fromRunId"], g["toRunId"]) for g in info["longestGaps"]], [(1, 2)])
        self.assertEqual(info["firstAttemptCompletedSpanSamples"], 2)
        self.assertEqual(info["maxFirstAttemptCreatedToUpdatedSeconds"], 20)

    def test_empty_window_is_not_an_observed_gap(self):
        info = provider_cadence([], END-timedelta(hours=24), END, 30)
        self.assertEqual(info["scheduledRunCount"], 0)
        self.assertEqual(info["deliveryState"], "no_scheduled_runs")
        self.assertIsNone(info["longestInterarrivalSeconds"])
        self.assertIsNone(info["startToFirstSeconds"])
        self.assertIsNone(info["lastToEndSeconds"])
        self.assertEqual(info["longestGaps"], [])

    def test_gap_details_bounded_and_no_invalid_timestamp_claim(self):
        rows = [{"id": i, "event": "schedule", "status": "completed", "conclusion": "success",
                 "run_attempt": 1, "updated_at": "invalid",
                 "created_at": (END-timedelta(hours=8-i)).strftime("%Y-%m-%dT%H:%M:%SZ")}
                for i in range(8)]
        info = provider_cadence(rows, END-timedelta(hours=24), END, 30)
        self.assertEqual(info["interarrivalGapCountAboveThreshold"], 7)
        self.assertEqual(len(info["longestGaps"]), 5)
        self.assertIsNone(info["maxFirstAttemptCreatedToUpdatedSeconds"])

    def test_incomplete_history_suppresses_cadence_details(self):
        rows = [{"id": i, "workflow_id": 10, "created_at": "2026-12-22T13:52:00Z",
                 "event": "schedule", "status": "completed", "conclusion": "success"}
                for i in range(100)]
        def fetch(path):
            if path.startswith("actions/runs"):
                return {"workflow_runs": rows}
            if path.startswith("actions/workflows"):
                return {"workflows": [{"id": 10, "path": ".github/workflows/provider-health-check.yml",
                                       "state": "active"}]}
            return []
        report = build(fetch, lambda _: [{"cron": "7,22,37,52 * * * *"}], END)
        self.assertFalse(report["historyComplete"])
        self.assertIsNone(report["providerHealthCadence"])

    def test_successful_but_stale_schedule_is_not_healthy_delivery(self):
        row = {"id": 42, "event": "schedule", "status": "completed", "conclusion": "success",
               "created_at": "2026-12-22T13:00:00Z", "run_attempt": 1,
               "updated_at": "2026-12-22T13:00:20Z"}
        info = provider_cadence([row], END-timedelta(hours=24), END, 30)
        self.assertEqual(info["deliveryState"], "stale_latest_run")
        self.assertEqual(info["scheduledConclusionCounts"], {"success": 1})
        self.assertEqual(info["lastToEndSeconds"], 3600)

    def test_fresh_attempt_does_not_hide_stale_success(self):
        rows = [
            {"id": 1, "event": "schedule", "status": "completed", "conclusion": "success",
             "run_attempt": 1, "created_at": "2026-12-22T13:00:00Z",
             "run_started_at": "2026-12-22T13:00:10Z", "updated_at": "2026-12-22T13:00:20Z"},
            {"id": 2, "event": "schedule", "status": "completed", "conclusion": "failure",
             "run_attempt": 1, "created_at": "2026-12-22T13:55:00Z",
             "run_started_at": "2026-12-22T13:56:00Z", "updated_at": "2026-12-22T13:57:00Z"},
        ]
        info = provider_cadence(rows, END-timedelta(hours=24), END, 30)
        self.assertEqual(info["successfulCheckFreshness"], "stale")
        self.assertEqual(info["lastSuccessfulCheckAgeSeconds"], 3580)
        self.assertEqual(info["firstAttemptStartDelaySamples"], 2)
        self.assertEqual(info["maxFirstAttemptStartDelaySeconds"], 60)
        self.assertIn("inspect_failed_run", info["monitoringActions"])

    def test_retry_and_future_completion_do_not_establish_freshness(self):
        row = {"id": 1, "event": "schedule", "status": "completed", "conclusion": "success",
               "run_attempt": 2, "created_at": "2026-12-22T13:55:00Z",
               "updated_at": "2026-12-22T13:59:00Z"}
        for candidate in (row, dict(row, run_attempt=1, updated_at="2026-12-22T14:01:00Z")):
            info = provider_cadence([candidate], END-timedelta(hours=24), END, 30)
            self.assertEqual(info["successfulCheckFreshness"], "unverified")
            self.assertIsNone(info["lastSuccessfulCheckAgeSeconds"])
            self.assertIn("review_monitoring_freshness", info["monitoringActions"])

    def test_fresh_success_and_invalid_start_timestamp(self):
        row = {"id": 1, "event": "schedule", "status": "completed", "conclusion": "success",
               "run_attempt": 1, "created_at": "2026-12-22T13:55:00Z",
               "run_started_at": "invalid", "updated_at": "2026-12-22T13:59:00Z"}
        info = provider_cadence([row], END-timedelta(hours=24), END, 30)
        self.assertEqual(info["successfulCheckFreshness"], "fresh")
        self.assertEqual(info["lastSuccessfulCheckAgeSeconds"], 60)
        self.assertIsNone(info["maxFirstAttemptStartDelaySeconds"])
        self.assertEqual(info["monitoringActions"], [])

    def test_malformed_attempts_cannot_establish_first_attempt_evidence(self):
        base = {"id": 1, "event": "schedule", "status": "completed", "conclusion": "success",
                "created_at": "2026-12-22T13:55:00Z",
                "run_started_at": "2026-12-22T13:55:10Z", "updated_at": "2026-12-22T13:59:00Z"}
        for attempt in (True, 1.0, "1", None, 0, -1):
            with self.subTest(attempt=attempt):
                info = provider_cadence([dict(base, run_attempt=attempt)], END-timedelta(hours=24), END, 30)
                self.assertEqual(info["unknownAttemptCount"], 1)
                self.assertEqual(info["successfulCheckFreshness"], "unverified")
                self.assertEqual(info["firstAttemptStartDelaySamples"], 0)
                self.assertEqual(info["firstAttemptCompletedSpanSamples"], 0)
        valid = provider_cadence([dict(base, run_attempt=1)], END-timedelta(hours=24), END, 30)
        self.assertEqual(valid["successfulCheckFreshness"], "fresh")
        self.assertEqual(valid["firstAttemptStartDelaySamples"], 1)
        self.assertEqual(valid["firstAttemptCompletedSpanSamples"], 1)

    def test_future_completion_excluded_from_span_evidence(self):
        row = {"id": 1, "event": "schedule", "status": "completed", "conclusion": "success",
               "run_attempt": 1, "created_at": "2026-12-22T13:55:00Z",
               "updated_at": "2026-12-22T14:01:00Z"}
        info = provider_cadence([row], END-timedelta(hours=24), END, 30)
        self.assertEqual(info["firstAttemptCompletedSpanSamples"], 0)
        self.assertIsNone(info["maxFirstAttemptCreatedToUpdatedSeconds"])
        self.assertEqual(info["successfulCheckFreshness"], "unverified")
