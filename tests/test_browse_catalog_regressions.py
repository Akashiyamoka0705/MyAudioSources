"""Regression coverage for bounded browse metadata classification."""
import unittest

from audio_engine.metadata import MetadataRecord
from audio_engine.query_intent import classify_query


class BrowseCatalogRegressionTests(unittest.TestCase):
    def test_artist_evidence_after_twentieth_record(self):
        rows = [MetadataRecord("itunes", str(i), "Unrelated " + str(i), "Other")
                for i in range(20)]
        rows += [MetadataRecord("musicbrainz", "a", "Track A", "Example Band"),
                 MetadataRecord("musicbrainz", "b", "Track B", "Example Band")]
        intent = classify_query("Example Band", rows)
        self.assertEqual(intent.kind, "artist")
        self.assertEqual(len(intent.records), 2)

    def test_ambiguous_title_retains_second_catalog(self):
        rows = [MetadataRecord("itunes", str(i), "Speechless", "Artist " + str(i))
                for i in range(20)]
        rows.append(MetadataRecord("musicbrainz", "target", "Speechless", "Naomi Scott"))
        intent = classify_query("Speechless", rows)
        self.assertEqual(intent.kind, "ambiguous")
        self.assertIn(rows[-1], intent.records)

    def test_classification_stays_bounded(self):
        rows = [MetadataRecord("itunes", str(i), "Unrelated", "Other")
                for i in range(40)]
        rows.append(MetadataRecord("musicbrainz", "late", "Target", "Example"))
        self.assertEqual(classify_query("Target", rows).kind, "unknown")
