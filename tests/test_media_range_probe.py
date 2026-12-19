import unittest
from unittest.mock import MagicMock, patch

from audio_engine.media_probe import MediaProbeError
from audio_engine.media_range_probe import probe_media_range


class RangeProbeTests(unittest.TestCase):
    def _response(self, status, headers, body):
        response = MagicMock()
        response.status = status
        response.headers = headers
        response.read.side_effect = [body, b""]
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        return response

    @patch("audio_engine.media_range_probe._validate_public_https")
    @patch("audio_engine.media_range_probe.build_opener")
    def test_nonzero_range_is_verified(self, build_opener, validate):
        body = b"x" * 16384
        response = self._response(206, {"Content-Range": "bytes 1048576-1064959/9000000"}, body)
        build_opener.return_value.open.return_value = response
        result = probe_media_range("https://cdn.example/audio")
        self.assertEqual(result["status"], "range_supported")
        self.assertEqual(result["range_start"], 1048576)
        self.assertEqual(result["bytes_inspected"], 16384)
        validate.assert_called_once()

    @patch("audio_engine.media_range_probe._validate_public_https")
    @patch("audio_engine.media_range_probe.build_opener")
    def test_server_ignoring_range_is_reported(self, build_opener, validate):
        response = self._response(200, {}, b"x" * 100)
        build_opener.return_value.open.return_value = response
        result = probe_media_range("https://cdn.example/audio")
        self.assertEqual(result["status"], "range_ignored")
        self.assertEqual(result["http_status"], 200)

    @patch("audio_engine.media_range_probe._validate_public_https")
    @patch("audio_engine.media_range_probe.build_opener")
    def test_small_resource_range_unsatisfiable_is_not_misreported_as_support(self, build_opener, validate):
        error = __import__("urllib.error", fromlist=["HTTPError"]).HTTPError(
            "https://cdn.example/audio", 416, "Range Not Satisfiable", {}, None)
        build_opener.return_value.open.side_effect = error
        result = probe_media_range("https://cdn.example/audio")
        self.assertEqual(result["status"], "range_unsatisfiable")
        self.assertEqual(result["http_status"], 416)

    @patch("audio_engine.media_range_probe._validate_public_https")
    @patch("audio_engine.media_range_probe.build_opener")
    def test_416_beyond_eof_retries_at_nonzero_midpoint(self, build_opener, validate):
        error = __import__("urllib.error", fromlist=["HTTPError"]).HTTPError(
            "https://cdn.example/audio", 416, "Range Not Satisfiable",
            {"Content-Range": "bytes */900000"}, None)
        retry_start = 450000
        retry_end = retry_start + 16383
        response = self._response(
            206, {"Content-Range": f"bytes {retry_start}-{retry_end}/900000"},
            b"x" * 16384)
        build_opener.return_value.open.side_effect = [error, response]
        result = probe_media_range("https://cdn.example/audio")
        self.assertEqual(result["status"], "range_supported")
        self.assertEqual(result["range_start"], retry_start)
        self.assertEqual(result["total_bytes"], 900000)
        self.assertEqual(build_opener.return_value.open.call_count, 2)
        validate.assert_called_once()

    @patch("audio_engine.media_range_probe._validate_public_https")
    @patch("audio_engine.media_range_probe.build_opener")
    def test_416_reports_resource_length_when_offset_is_beyond_eof(self, build_opener, validate):
        error = __import__("urllib.error", fromlist=["HTTPError"]).HTTPError(
            "https://cdn.example/audio", 416, "Range Not Satisfiable",
            {"Content-Range": "bytes */500000"}, None)
        retry_start = 250000
        retry_end = retry_start + 16383
        response = self._response(
            206, {"Content-Range": f"bytes {retry_start}-{retry_end}/500000"},
            b"x" * 16384)
        build_opener.return_value.open.side_effect = [error, response]
        result = probe_media_range("https://cdn.example/audio")
        self.assertEqual(result["status"], "range_supported")
        self.assertEqual(result["range_start"], retry_start)
        self.assertEqual(result["total_bytes"], 500000)

    @patch("audio_engine.media_range_probe._validate_public_https")
    @patch("audio_engine.media_range_probe.build_opener")
    def test_wrong_offset_is_rejected(self, build_opener, validate):
        response = self._response(206, {"Content-Range": "bytes 0-16383/9000000"}, b"x" * 16384)
        build_opener.return_value.open.return_value = response
        with self.assertRaises(MediaProbeError):
            probe_media_range("https://cdn.example/audio")

    def test_probe_bounds_are_enforced(self):
        with self.assertRaises(MediaProbeError):
            probe_media_range("https://cdn.example/audio", start=0)
        with self.assertRaises(MediaProbeError):
            probe_media_range("https://cdn.example/audio", length=16385)


if __name__ == "__main__":
    unittest.main()
