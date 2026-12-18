import unittest

from scripts.reliability_harness import ProviderPolicy, ProviderResult, ReliabilityRouter


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class ReliabilityTests(unittest.TestCase):
    def test_primary_timeout_retries_then_backup_succeeds(self):
        router = ReliabilityRouter(ProviderPolicy(retries=1, failure_threshold=3))
        calls = []
        def invoke(client, provider, attempt):
            calls.append((client, provider, attempt))
            if provider == "primary":
                raise TimeoutError()
            return ProviderResult(True, value="fixture-track")
        result = router.resolve("rechord", ["primary", "backup"], invoke)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["provider"], "backup")
        self.assertEqual(len(calls), 3)
        self.assertEqual([x["status"] for x in result["attempts"]],
                         ["timeout", "timeout", "success"])

    def test_permanent_failure_falls_back_without_retry(self):
        router = ReliabilityRouter(ProviderPolicy(retries=3))
        calls = []
        def invoke(client, provider, attempt):
            calls.append(provider)
            if provider == "primary":
                return ProviderResult(False, "http_403")
            return ProviderResult(True, value="ok")
        result = router.resolve("bitchord", ["primary", "backup"], invoke)
        self.assertEqual(result["provider"], "backup")
        self.assertEqual(calls, ["primary", "backup"])

    def test_cooldown_skips_provider_until_expiry(self):
        clock = FakeClock()
        router = ReliabilityRouter(
            ProviderPolicy(retries=0, cooldown_seconds=30, failure_threshold=2),
            clock=clock,
        )
        def fail(*_):
            return ProviderResult(False, "http_5xx")
        router.resolve("rechord", ["flaky"], fail)
        router.resolve("rechord", ["flaky"], fail)
        self.assertTrue(router.is_cooling_down("rechord", "flaky"))
        skipped = router.resolve("rechord", ["flaky"], lambda *_: ProviderResult(True))
        self.assertEqual(skipped["attempts"][0]["status"], "skipped_cooldown")
        clock.advance(31)
        recovered = router.resolve("rechord", ["flaky"], lambda *_: ProviderResult(True, value="recovered"))
        self.assertEqual(recovered["status"], "success")
        self.assertFalse(router.is_cooling_down("rechord", "flaky"))

    def test_state_is_isolated_between_clients(self):
        router = ReliabilityRouter(
            ProviderPolicy(retries=0, failure_threshold=1),
            clock=FakeClock(),
        )
        router.resolve("rechord", ["same-id"], lambda *_: ProviderResult(False, "http_5xx"))
        self.assertTrue(router.is_cooling_down("rechord", "same-id"))
        self.assertFalse(router.is_cooling_down("bitchord", "same-id"))
        result = router.resolve("bitchord", ["same-id"], lambda *_: ProviderResult(True))
        self.assertEqual(result["status"], "success")

    def test_all_sources_failed_is_explicit(self):
        router = ReliabilityRouter(ProviderPolicy(retries=0))
        result = router.resolve(
            "rechord", ["one", "two"],
            lambda *_: ProviderResult(False, "http_404"),
        )
        self.assertEqual(result["status"], "all_sources_failed")
        self.assertIsNone(result["provider"])
        self.assertEqual(len(result["attempts"]), 2)

    def test_retry_and_policy_bounds(self):
        with self.assertRaises(ValueError):
            ProviderPolicy(retries=4)
        with self.assertRaises(ValueError):
            ProviderPolicy(cooldown_seconds=0)
        with self.assertRaises(ValueError):
            ReliabilityRouter().resolve("other", [], lambda *_: ProviderResult(True))

    def test_unknown_provider_response_is_not_treated_as_success(self):
        router = ReliabilityRouter(ProviderPolicy(retries=0))
        result = router.resolve("rechord", ["bad"], lambda *_: {"ok": True})
        self.assertEqual(result["status"], "all_sources_failed")
        self.assertEqual(result["attempts"][0]["status"], "invalid_response")


if __name__ == "__main__":
    unittest.main()
