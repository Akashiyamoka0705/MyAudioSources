import unittest

from scripts.filter_candidates import classify


class CandidateFilterTests(unittest.TestCase):
    def test_explicit_rechord_addon_is_eligible(self):
        result = classify({
            "fullName": "owner/octave-rechord-addon",
            "description": "Octave music source for ReChord",
        })
        self.assertEqual(result["triageEligibility"], "eligible")
        self.assertIn("rechord", result["clientTargets"])

    def test_bitchord_firmware_is_not_eligible(self):
        result = classify({
            "fullName": "owner/bitchord-firmware",
            "description": "Replacement firmware for a music player",
        })
        self.assertEqual(result["triageEligibility"], "low_signal")

    def test_generic_music_player_is_not_eligible(self):
        result = classify({
            "fullName": "owner/music-player",
            "description": "A beautiful music player",
        })
        self.assertEqual(result["triageEligibility"], "low_signal")

    def test_target_mention_without_addon_signal_is_not_eligible(self):
        result = classify({
            "fullName": "owner/rechord-desktop",
            "description": "A desktop client for ReChord",
        })
        self.assertEqual(result["triageEligibility"], "low_signal")

    def test_plural_audio_sources_do_not_make_player_an_addon(self):
        result = classify({
            "fullName": "owner/ReChord",
            "description": "An Android music player with multiple audio sources",
        })
        self.assertEqual(result["triageEligibility"], "low_signal")

    def test_both_targets_are_preserved(self):
        result = classify({
            "fullName": "owner/shared-addon",
            "description": "A provider plugin for ReChord and BitChord",
        })
        self.assertEqual(result["triageEligibility"], "eligible")
        self.assertEqual(set(result["clientTargets"]), {"rechord", "bitchord"})

    def test_independent_lead_does_not_enter_addon_triage(self):
        result = classify({"fullName": "owner/audio-api",
                           "description": "Creative Commons music catalog API"})
        self.assertEqual(result["independentReview"], "metadata_lead")
        self.assertEqual(result["triageEligibility"], "low_signal")
        self.assertEqual(result["clientTargets"], [])

    def test_independent_rights_signal_required(self):
        result = classify({"description": "Music streaming API"})
        self.assertEqual(result["independentReview"], "not_identified")

    def test_independent_player_excluded(self):
        result = classify({"description": "Music player with public domain audio API"})
        self.assertEqual(result["independentReview"], "not_identified")

    def test_addon_classification_unchanged(self):
        result = classify({"description": "ReChord addon for Creative Commons music API"})
        self.assertEqual(result["triageEligibility"], "eligible")
        self.assertEqual(result["independentReview"], "not_identified")


if __name__ == "__main__":
    unittest.main()
