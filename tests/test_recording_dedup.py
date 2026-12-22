import unittest
from addon_server.unified import _candidate, _deduplicate_recordings

def entry(n, **changes):
    row = dict(id=f"serein.primary.{n}", title="Song", artist="Artist",
               album="Album", duration=180, isrc="USABC2400001",
               audioQuality="LOSSLESS", format="flac")
    row.update(changes)
    return row, _candidate(row, "serein"), ("serein", "primary")

class RecordingDedupTests(unittest.TestCase):
    def test_same_recording_keeps_first(self):
        first = entry(1)
        self.assertEqual(_deduplicate_recordings([first, entry(2)]), [first])

    def test_distinct_versions_and_quality_survive(self):
        rows = [entry(1), entry(2, title="Song (Live)"),
                entry(3, album="Other"), entry(4, duration=181),
                entry(5, audioQuality="LOSSY"), entry(6, isrc="USABC2400002"),
                entry(7, sampleRate=96000), entry(8, artist="Other")]
        self.assertEqual(_deduplicate_recordings(rows), rows)

    def test_missing_identity_survives(self):
        for changes in (dict(isrc=""), dict(isrc="invalid"), dict(album=""),
                        dict(duration=None)):
            with self.subTest(changes=changes):
                rows = [entry(1, **changes), entry(2, **changes)]
                self.assertEqual(_deduplicate_recordings(rows), rows)
