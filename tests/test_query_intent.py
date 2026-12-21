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
