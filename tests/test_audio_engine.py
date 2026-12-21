import unittest
from audio_engine.core import Candidate, SearchRequest, match_score, rank_candidates

class AudioEngineTests(unittest.TestCase):
    def test_isrc_exact_match_requires_metadata_consistency(self):
        req = SearchRequest("Song", title="Song", artist="Artist", isrc="USAAA1234567")
        item = Candidate("x", "X", "discovery", "1", "Song", "Artist", isrc="USAAA1234567")
        self.assertEqual(match_score(req, item)[0], 1.0)

    def test_isrc_match_with_contradictory_title_is_rejected(self):
        req = SearchRequest("Song", title="Song", artist="Artist", isrc="USAAA1234567")
        item = Candidate("x", "X", "discovery", "1", "Different Recording", "Other Artist",
                         isrc="USAAA1234567")
        score, evidence = match_score(req, item)
        self.assertEqual(score, 0.0)
        self.assertEqual(evidence["identity"], "isrc_metadata_conflict")

    def test_metadata_conflict_makes_candidate_ineligible(self):
        req = SearchRequest("Song", title="Song", artist="Artist")
        item = Candidate("x", "X", "discovery", "1", "Song", "Artist",
                         stream_url="https://cdn.example/a")
        item.evidence["stream_probe"] = "range_supported"
        item.evidence["metadata_enrichment"] = {"metadata_status": "conflict"}
        self.assertEqual(rank_candidates(req, [item]), [])

    def test_conflicting_valid_isrcs_are_rejected_even_when_title_matches(self):
        req = SearchRequest("Song", title="Song", artist="Artist", isrc="USAAA1234567")
        item = Candidate("x", "X", "discovery", "1", "Song", "Artist", isrc="USBBB1234567")
        score, evidence = match_score(req, item)
        self.assertEqual(score, 0.0)
        self.assertEqual(evidence["identity"], "isrc_mismatch")

    def test_studio_request_rejects_live_candidate_even_with_close_title(self):
        request = SearchRequest("Get Lucky", title="Get Lucky", artist="Daft Punk")
        candidate = Candidate("x", "X", "discovery", "1", "Get Lucky (Live)",
                              "Daft Punk", stream_url="https://cdn.example/a")
        score, evidence = match_score(request, candidate)
        self.assertEqual(score, 0.0)
        self.assertEqual(evidence["identity"], "version_mismatch")
        candidate.evidence["integrity"] = "verified_flac"
        self.assertEqual(rank_candidates(request, [candidate]), [])

    def test_explicit_live_request_accepts_matching_live_candidate(self):
        request = SearchRequest("Get Lucky Live", title="Get Lucky (Live)",
                                artist="Daft Punk")
        candidate = Candidate("x", "X", "discovery", "1", "Get Lucky - Live",
                              "Daft Punk")
        score, evidence = match_score(request, candidate)
        self.assertGreaterEqual(score, 0.78)
        self.assertEqual(evidence["identity"], "fuzzy")

    def test_exact_isrc_does_not_override_explicit_version_mismatch(self):
        request = SearchRequest("Get Lucky", title="Get Lucky", artist="Daft Punk",
                                 isrc="USAAA1234567")
        candidate = Candidate("x", "X", "discovery", "1", "Get Lucky (Remix)",
                              "Daft Punk", isrc="USAAA1234567")
        score, evidence = match_score(request, candidate)
        self.assertEqual(score, 0.0)
        self.assertEqual(evidence["identity"], "version_mismatch")

    def test_duration_mismatch_reduces_score(self):
        req = SearchRequest("Song", title="Song", artist="Artist", duration_seconds=200)
        good = Candidate("x", "X", "discovery", "1", "Song", "Artist", duration_seconds=201)
        bad = Candidate("x", "X", "discovery", "2", "Song", "Artist", duration_seconds=240)
        self.assertGreater(match_score(req, good)[0], match_score(req, bad)[0])
    def test_declared_flac_claim_is_not_verified_quality(self):
        item = Candidate("x", "X", "discovery", "1", "Song", stream_url="https://cdn.example/a.flac",
                         declared_codec="flac", declared_quality="lossless")
        self.assertEqual(rank_candidates(SearchRequest("Song", title="Song"), [item]), [])
    def test_range_probe_is_not_lossless_certification(self):
        item = Candidate("x", "X", "discovery", "1", "Song", stream_url="https://cdn.example/a")
        item.evidence["stream_probe"] = "range_supported"
        result = rank_candidates(SearchRequest("Song", title="Song"), [item])
        self.assertEqual(result[0].evidence["qualityEvidence"], "stream_reachable_range_supported_codec_unknown")
    def test_payload_verified_flac_ranks_above_lossy(self):
        req = SearchRequest("Song", title="Song", artist="Artist")
        flac = Candidate("a", "A", "discovery", "1", "Song", "Artist", stream_url="https://a")
        flac.evidence["integrity"] = "verified_flac"
        lossy = Candidate("b", "B", "discovery", "2", "Song", "Artist", stream_url="https://b")
        lossy.evidence["integrity"] = "verified_lossy"
        self.assertEqual(rank_candidates(req, [lossy, flac])[0], flac)
    def test_identity_gate_rejects_weak_match_before_quality_ranking(self):
        request = SearchRequest("Song", title="Song", artist="Artist")
        exact_lossy = Candidate("a", "A", "discovery", "1", "Song", "Artist", stream_url="https://a")
        exact_lossy.evidence["integrity"] = "verified_lossy"
        weak_flac = Candidate("b", "B", "discovery", "2", "Song (Live Remix)", "Other Artist", stream_url="https://b")
        weak_flac.evidence["integrity"] = "verified_flac"
        ranked = rank_candidates(request, [weak_flac, exact_lossy])
        self.assertEqual(ranked, [exact_lossy])

    def test_measured_quality_ranks_first_after_identity_gate(self):
        request = SearchRequest("Song", title="Song", artist="Artist")
        stronger_lossy = Candidate("a", "A", "discovery", "1", "Song", "Artist", stream_url="https://a")
        stronger_lossy.evidence["integrity"] = "verified_lossy"
        slightly_lower_match_flac = Candidate("b", "B", "discovery", "2", "Song", "Artist X", stream_url="https://b")
        slightly_lower_match_flac.evidence["integrity"] = "verified_flac"
        ranked = rank_candidates(request, [stronger_lossy, slightly_lower_match_flac])
        self.assertGreaterEqual(stronger_lossy.evidence["matchScore"], 0.78)
        self.assertGreaterEqual(slightly_lower_match_flac.evidence["matchScore"], 0.78)
        self.assertGreater(stronger_lossy.evidence["matchScore"], slightly_lower_match_flac.evidence["matchScore"])
        self.assertEqual(ranked[0], slightly_lower_match_flac)
    def test_range_support_breaks_tie_after_measured_quality(self):
        request = SearchRequest("Song", title="Song", artist="Artist")
        range_ok = Candidate("a", "A", "discovery", "1", "Song", "Artist", stream_url="https://a")
        range_ok.evidence.update({"integrity": "verified_flac", "stream_probe": "range_supported"})
        range_ignored = Candidate("b", "B", "discovery", "2", "Song", "Artist", stream_url="https://b")
        range_ignored.evidence.update({"integrity": "verified_flac", "stream_probe": "range_ignored"})
        ranked = rank_candidates(request, [range_ignored, range_ok])
        self.assertEqual(ranked[0], range_ok)
        self.assertEqual(range_ok.evidence["transportEvidence"], "range_supported")
        self.assertEqual(range_ignored.evidence["transportEvidence"], "range_ignored")

    def test_range_ignored_candidate_remains_eligible_when_media_is_verified(self):
        item = Candidate("x", "X", "discovery", "1", "Song", "Artist", stream_url="https://x")
        item.evidence.update({"integrity": "valid_media_container", "stream_probe": "range_ignored"})
        ranked = rank_candidates(SearchRequest("Song", title="Song", artist="Artist"), [item])
        self.assertEqual(ranked, [item])
        self.assertEqual(item.evidence["transportRank"], 1)

    def test_requested_album_breaks_ties_without_rejecting_compilation_release(self):
        request = SearchRequest("Song", title="Song", artist="Artist", album="Studio Album")
        exact_release = Candidate("a", "A", "discovery", "1", "Song", "Artist",
                                  album="Studio Album", stream_url="https://a")
        compilation = Candidate("b", "B", "discovery", "2", "Song", "Artist",
                                album="Greatest Hits", stream_url="https://b")
        for item in (exact_release, compilation):
            item.evidence["integrity"] = "verified_flac"
        ranked = rank_candidates(request, [compilation, exact_release])
        self.assertEqual(ranked[0], exact_release)
        self.assertIn(compilation, ranked)
        self.assertTrue(compilation.evidence["eligible"])
        self.assertLess(compilation.evidence["match"]["albumScore"],
                        exact_release.evidence["match"]["albumScore"])

    def test_album_is_not_part_of_recording_identity_gate(self):
        request = SearchRequest("Song", title="Song", artist="Artist", album="Original Album")
        compilation = Candidate("x", "X", "discovery", "1", "Song", "Artist",
                                album="Compilation", stream_url="https://x")
        compilation.evidence["integrity"] = "verified_lossy"
        self.assertEqual(rank_candidates(request, [compilation]), [compilation])

    def test_browse_prefers_exact_artist_over_unrelated_same_title_even_at_lower_quality(self):
        request = SearchRequest("Paramore", browse=True, strict_identity=True)
        artist_match = Candidate("a", "A", "discovery", "1", "Still Into You", "Paramore",
                                 stream_url="https://example.org/a")
        title_collision = Candidate("b", "B", "discovery", "2", "Paramore", "Another Artist",
                                    stream_url="https://example.org/b")
        artist_match.evidence["integrity"] = "verified_lossy"
        title_collision.evidence["integrity"] = "verified_flac"
        self.assertEqual(rank_candidates(request, [title_collision, artist_match]),
                         [artist_match, title_collision])

    def test_browse_file_alias_is_not_a_general_fuzzy_match_or_structured_identity(self):
        candidate = Candidate("wikimedia-commons", "Commons", "discovery", "1", "Aria", "Creator",
                              source_file_title="File:Goldberg Variations BWV 988 01 Aria.flac")
        query = "Goldberg Variations BWV 988 Aria"
        self.assertGreaterEqual(match_score(SearchRequest(query, browse=True), candidate)[0], .78)
        self.assertEqual(match_score(SearchRequest(query, title=query, artist="Creator",
                                                  strict_identity=True), candidate)[0], 0)
        candidate.source_id = "unknown"
        self.assertEqual(match_score(SearchRequest(query, browse=True), candidate)[0], 0)

    def test_no_stream_is_ineligible(self):
        item = Candidate("x", "X", "discovery", "1", "Song")
        item.evidence["integrity"] = "verified_flac"
        self.assertEqual(rank_candidates(SearchRequest("Song", title="Song"), [item]), [])
if __name__ == "__main__": unittest.main()
