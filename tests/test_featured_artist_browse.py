import unittest
from audio_engine.core import Candidate, SearchRequest, match_score


class FeaturedArtistBrowseTests(unittest.TestCase):
    def test_explicit_featured_credit(self):
        req = SearchRequest("Example Artist", browse=True, browse_kind="artist", strict_identity=True)
        item = Candidate("test", "Test", "known", "1", "Song", "Other feat. Example Artist")
        self.assertEqual(match_score(req, item)[0], 0.82)

    def test_no_partial_artist_match(self):
        req = SearchRequest("Example Artist", browse=True, browse_kind="artist", strict_identity=True)
        item = Candidate("test", "Test", "known", "1", "Song", "Example Artist Tribute")
        self.assertEqual(match_score(req, item)[0], 0)

    def test_structured_identity_unchanged(self):
        req = SearchRequest("Song", title="Song", artist="Example Artist", strict_identity=True)
        item = Candidate("test", "Test", "known", "1", "Song", "Other feat. Example Artist")
        self.assertEqual(match_score(req, item)[0], 0)
