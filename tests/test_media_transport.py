import unittest

from scripts.media_transport import (
    TransportError,
    classify_response,
    probe_range,
    run_transport_smoke,
)


class MediaTransportTests(unittest.TestCase):
    def test_valid_partial_content(self):
        result = classify_response(206, {"Content-Range": "bytes 0-3/10", "Content-Length": "4"}, b"1234")
        self.assertEqual(result["classification"], "partial_content")
        self.assertTrue(result["range_supported"])

    def test_rejects_malformed_or_mismatched_partial_content(self):
        cases = [
            ({"Content-Range": "bad"}, b"1234"),
            ({"Content-Range": "bytes 1-4/10"}, b"1234"),
            ({"Content-Range": "bytes 0-3/10", "Content-Length": "5"}, b"1234"),
        ]
        for headers, body in cases:
            with self.subTest(headers=headers), self.assertRaises(TransportError):
                classify_response(206, headers, body)

    def test_classifies_ignored_range_and_http_failures(self):
        self.assertEqual(classify_response(200, {}, b"full")["classification"], "range_ignored_full_response")
        self.assertEqual(classify_response(416, {}, b"")["classification"], "range_not_satisfiable")
        self.assertEqual(classify_response(403, {}, b"")["classification"], "expired_or_access_denied")
        self.assertEqual(classify_response(404, {}, b"")["classification"], "media_unavailable")

    def test_probe_refuses_non_loopback_or_non_http_urls(self):
        for url in ("https://example.com/media", "http://example.com/media", "file:///etc/passwd"):
            with self.subTest(url=url), self.assertRaises(TransportError):
                probe_range(url)

    def test_loopback_transport_scenarios(self):
        results = run_transport_smoke()
        self.assertEqual(results["/range"]["classification"], "partial_content")
        self.assertEqual(results["/ignore-range"]["classification"], "range_ignored_full_response")
        self.assertEqual(results["/redirect"]["classification"], "partial_content")
        self.assertEqual(results["/expired"]["classification"], "expired_or_access_denied")
        self.assertEqual(results["/missing"]["classification"], "media_unavailable")
        self.assertEqual(results["/invalid-range"]["classification"], "range_not_satisfiable")


if __name__ == "__main__":
    unittest.main()
