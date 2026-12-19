import unittest
from unittest.mock import patch

from addon_server.app import (
    _base_from_manifest, _decode_track_id, _encode_track_id,
    configured_upstreams,
)


class AddonGatewayTests(unittest.TestCase):
    def test_manifest_urls_are_host_pinned(self):
        good = _base_from_manifest(
            "https://bitchord-addon.kouzu.in/private/path/manifest.json",
            "muzo", "primary")
        self.assertEqual(good.base_url, "https://bitchord-addon.kouzu.in/private/path")
        for value in (
            "http://bitchord-addon.kouzu.in/private/manifest.json",
            "https://evil.example/private/manifest.json",
            "https://user:pass@bitchord-addon.kouzu.in/private/manifest.json",
            "https://bitchord-addon.kouzu.in/private/manifest.json?token=x",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                _base_from_manifest(value, "muzo", "primary")

    def test_alternate_serein_host_must_be_explicitly_pinned(self):
        with self.assertRaises(ValueError):
            _base_from_manifest("https://serein-backup.example/manifest.json", "serein", "alternate")
        backup = _base_from_manifest(
            "https://serein-backup.example/manifest.json", "serein", "alternate",
            "serein-backup.example")
        self.assertEqual(backup.host, "serein-backup.example")
        with self.assertRaises(ValueError):
            _base_from_manifest("https://evil.example/manifest.json", "serein", "alternate",
                                "serein-backup.example")

    def test_track_ids_are_provider_and_instance_scoped(self):
        for provider, instance, raw_id in (
            ("muzo", "primary", "9qnqYL0eNNI"),
            ("serein", "alternate", "track/id?with spaces"),
        ):
            encoded = _encode_track_id(provider, instance, raw_id)
            self.assertEqual(_decode_track_id(encoded), (provider, instance, raw_id))

    def test_unknown_provider_track_id_is_rejected(self):
        with self.assertRaises(Exception):
            _decode_track_id("unknown.primary.dHJhY2s")

    def test_secrets_are_read_without_being_returned(self):
        env = {
            "MUZO_ADDON_URL": "https://bitchord-addon.kouzu.in/private/muzo/manifest.json",
            "SEREIN_ADDON_URL": "https://serein-alt.gaury.dev/private/serein/manifest.json",
            "SEREIN_ALT_ADDON_URL": "https://serein-alt.gaury.dev/alternate/manifest.json",
            "SEREIN_ALT_ALLOWED_HOST": "serein-alt.gaury.dev",
        }
        with patch.dict("os.environ", env, clear=True):
            items = configured_upstreams()
        self.assertEqual([(x.provider, x.instance) for x in items],
                         [("serein", "primary"), ("serein", "alternate"), ("muzo", "primary")])
        self.assertNotIn("private/muzo", repr(items))

    def test_provider_filter_isolates_serein_and_excludes_muzo(self):
        from addon_server.app import _filter_upstreams
        items = [
            _base_from_manifest("https://serein-alt.gaury.dev/a/manifest.json", "serein", "primary"),
            _base_from_manifest("https://bitchord-addon.kouzu.in/b/manifest.json", "muzo", "primary"),
        ]
        selected = _filter_upstreams(items, "serein")
        self.assertEqual([(item.provider, item.instance) for item in selected], [("serein", "primary")])
        self.assertEqual(_filter_upstreams(items, ""), items)


if __name__ == "__main__":
    unittest.main()
