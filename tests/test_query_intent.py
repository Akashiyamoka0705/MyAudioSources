import unittest

from audio_engine.metadata import MetadataRecord
from audio_engine.query_intent import classify_query


def record(id, title, artist, album=""):
    return MetadataRecord("musicbrainz", id, title, artist, album)


class QueryIntentTests(unittest.TestCase):
    def test_artist(self):
        self.assertEqual(classify_query("Paramore", [
            record("1", "Decode", "Paramore")
        ]).kind, "artist")

    def test_artist_title_collision(self):
        self.assertEqual(classify_query("Paramore", [
            record("1", "Decode", "Paramore"),
            record("2", "Paramore", "Other artist")
        ]).kind, "ambiguous")

    def test_original_not_remix(self):
        original = record("1", "Like Jennie", "Jennie")
        remix = record("2", "Like Jennie (Remix)", "Jennie")
        result = classify_query("Like Jennie", [remix, original])
        self.assertEqual(result.kind, "title")
        self.assertEqual(result.records, (original,))

    def test_combined_query(self):
        original = record("1", "Yellow", "Coldplay")
        self.assertEqual(classify_query("Yellow Coldplay", [
            record("2", "Yellow", "Other artist"), original
        ]).records, (original,))

    def test_distinct_recordings_not_collapsed(self):
        self.assertEqual(classify_query("Yellow Coldplay", [
            record("1", "Yellow", "Coldplay"),
            record("2", "Yellow", "Coldplay")
        ]).kind, "ambiguous")

    def test_album_and_unknown(self):
        rows = [record("1", "Decode", "Paramore", "Brand New Eyes")]
        self.assertEqual(classify_query("Brand New Eyes", rows).kind, "album")
        self.assertEqual(classify_query("unrelated", rows).kind, "unknown")


class MetadataPreflightTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_combined_query(self):
        from unittest.mock import AsyncMock
        from audio_engine.core import SearchRequest
        from audio_engine.query_intent import resolve_request_intent
        adapter = AsyncMock()
        adapter.search.return_value = [record("1", "Yellow", "Coldplay")]
        request = SearchRequest("Yellow Coldplay", title="Yellow Coldplay", browse=True)
        result = await resolve_request_intent(request, adapter)
        self.assertEqual((result.title, result.artist), ("Yellow", "Coldplay"))
        self.assertTrue(result.strict_identity)
        self.assertFalse(result.browse)

    async def test_ambiguous_and_unavailable_preserve_query(self):
        from unittest.mock import AsyncMock
        from audio_engine.core import SearchRequest
        from audio_engine.query_intent import resolve_request_intent
        adapter = AsyncMock()
        request = SearchRequest("Yellow Coldplay", browse=True)
        adapter.search.return_value = [record("1", "Yellow", "Coldplay"),
                                       record("2", "Yellow", "Coldplay")]
        self.assertIs(await resolve_request_intent(request, adapter), request)
        adapter.search.side_effect = RuntimeError("unavailable")
        self.assertIs(await resolve_request_intent(request, adapter), request)

    async def test_structured_request_skips_lookup(self):
        from unittest.mock import AsyncMock
        from audio_engine.core import SearchRequest
        from audio_engine.query_intent import resolve_request_intent
        adapter = AsyncMock()
        request = SearchRequest("Yellow", title="Yellow", artist="Coldplay")
        self.assertIs(await resolve_request_intent(request, adapter), request)
        adapter.search.assert_not_awaited()

    async def test_unique_title_excludes_remix(self):
        from unittest.mock import AsyncMock
        from audio_engine.core import SearchRequest
        from audio_engine.query_intent import resolve_request_intent
        adapter = AsyncMock()
        adapter.search.return_value = [record("2", "Like Jennie (Remix)", "Jennie"),
                                       record("1", "Like Jennie", "Jennie")]
        request = SearchRequest("Like Jennie", title="Like Jennie", browse=True)
        result = await resolve_request_intent(request, adapter)
        self.assertEqual((result.title, result.artist), ("Like Jennie", "Jennie"))
        self.assertTrue(result.strict_identity)
        self.assertFalse(result.browse)

    async def test_title_collision_preserves_browse(self):
        from unittest.mock import AsyncMock
        from audio_engine.core import SearchRequest
        from audio_engine.query_intent import resolve_request_intent
        adapter = AsyncMock()
        adapter.search.return_value = [record("1", "Yellow", "Coldplay"),
                                       record("2", "Yellow", "Other artist")]
        request = SearchRequest("Yellow", title="Yellow", browse=True)
        self.assertIs(await resolve_request_intent(request, adapter), request)
