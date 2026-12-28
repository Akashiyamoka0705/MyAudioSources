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
