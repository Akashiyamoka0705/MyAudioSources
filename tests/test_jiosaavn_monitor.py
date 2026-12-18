import unittest
from scripts.jiosaavn_monitor import ProbeError, monitor, detail_song

def song(song_id="id-1"):
    return {"id": song_id, "title": "Yellow", "more_info": {
        "album": "Parachutes",
        "artistMap": {"primary_artists": [{"name": "Coldplay"}]},
        "encrypted_media_url": "DO_NOT_LEAK_THIS_ENCRYPTED_VALUE",
        "320kbps": "true",
    }}

class JioSaavnMonitorTests(unittest.TestCase):
    def test_search_and_details_report_up_without_exposing_encrypted_url(self):
        calls = []
        def fake_fetch(params):
            calls.append(params)
            if params["__call"] == "search.getResults":
                return {"results": [song()]}
            return {"id-1": song()}
        result = monitor(fake_fetch)
        self.assertEqual(result["status"], "up")
        self.assertEqual(result["checks"], {"search": "passed", "song_details": "passed"})
        self.assertTrue(result["streamMetadata"]["encryptedMediaUrlPresent"])
        self.assertTrue(result["streamMetadata"]["supports320"])
        self.assertEqual(len(calls), 2)
        self.assertNotIn("DO_NOT_LEAK", str(result))

    def test_search_requires_exact_title_and_artist_match(self):
        result = monitor(lambda _p: {"results": [{
            "id": "id-2", "title": "Yellow (Live)",
            "more_info": {"artistMap": {"primary_artists": [{"name": "Coldplay"}]}}
        }]})
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["checks"]["search"], "no_exact_match")

    def test_details_missing_encrypted_url_is_degraded(self):
        def fake_fetch(params):
            if params["__call"] == "search.getResults":
                return {"results": [song()]}
            return {"id-1": {"id": "id-1", "more_info": {}}}
        result = monitor(fake_fetch)
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["error"], "encrypted_media_url_missing")

    def test_fetcher_accepts_json_body_even_if_content_type_is_text_plain(self):
        from scripts.jiosaavn_monitor import fetch_json
        class Headers(dict):
            def get(self, key, default=None): return super().get(key, default)
        class Response:
            status = 200
            headers = Headers({"Content-Type": "text/plain; charset=utf-8"})
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, _n): return b'{"results":[]}'
        class Opener:
            def open(self, request, timeout): return Response()
        from unittest.mock import patch
        with patch("scripts.jiosaavn_monitor.check_public_dns"):
            self.assertEqual(fetch_json({"q":"test"}, Opener()), {"results":[]})

    def test_http_503_is_down(self):
        result = monitor(lambda _p: (_ for _ in ()).throw(ProbeError("http_503")))
        self.assertEqual(result["status"], "down")

    def test_details_supports_keyed_and_songs_array_envelopes(self):
        self.assertEqual(detail_song({"id-1": song()}, "id-1")["id"], "id-1")
        self.assertEqual(detail_song({"songs": [song()]}, "id-1")["id"], "id-1")

    def test_report_does_not_expose_encrypted_url(self):
        result = monitor(lambda p: {"results": [song()]} if p["__call"] == "search.getResults" else {"id-1": song()})
        self.assertNotIn("DO_NOT_LEAK_THIS_ENCRYPTED_VALUE", str(result))

if __name__ == "__main__":
    unittest.main()
