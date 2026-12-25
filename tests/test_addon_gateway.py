import unittest
from unittest.mock import MagicMock, patch

from addon_server.app import (
    _base_from_manifest, _decode_track_id, _encode_track_id,
    configured_upstreams, _resolve_public_sockaddrs, _PinnedHTTPSConnection,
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

    def test_serein_portal_roles_are_host_pinned(self):
        primary = _base_from_manifest(
            "https://serein.gaury.dev/private/manifest.json", "serein", "primary")
        self.assertEqual(primary.host, "serein.gaury.dev")
        with self.assertRaises(ValueError):
            _base_from_manifest("https://serein-alt.gaury.dev/private/manifest.json", "serein", "primary")
        alternate_on_main_portal = _base_from_manifest(
            "https://serein.gaury.dev/private/manifest.json", "serein", "alternate")
        self.assertEqual(alternate_on_main_portal.host, "serein.gaury.dev")
        backup = _base_from_manifest(
            "https://serein-alt.gaury.dev/private/manifest.json", "serein", "alternate",
            "serein-alt.gaury.dev")
        self.assertEqual(backup.host, "serein-alt.gaury.dev")
        with self.assertRaises(ValueError):
            _base_from_manifest("https://evil.example/manifest.json", "serein", "alternate",
                                "evil.example")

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
            "SEREIN_ADDON_URL": "https://serein.gaury.dev/private/serein/manifest.json",
            "SEREIN_ALT_ADDON_URL": "https://serein-alt.gaury.dev/private/manifest.json",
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
            _base_from_manifest("https://serein.gaury.dev/a/manifest.json", "serein", "primary"),
            _base_from_manifest("https://bitchord-addon.kouzu.in/b/manifest.json", "muzo", "primary"),
        ]
        selected = _filter_upstreams(items, "serein")
        self.assertEqual([(item.provider, item.instance) for item in selected], [("serein", "primary")])
        self.assertEqual([(item.provider, item.instance) for item in _filter_upstreams(items, "serein", "primary")],
                         [("serein", "primary")])
        self.assertEqual([(item.provider, item.instance) for item in _filter_upstreams(items, "muzo", "primary")],
                         [("muzo", "primary")])
        self.assertEqual(_filter_upstreams(items, "serein", "alternate"), [])
        self.assertEqual(_filter_upstreams(items, ""), items)


class GatewayDNSPinningTests(unittest.TestCase):
    def test_dns_validation_rejects_private_addresses(self):
        private = [(2, 1, 6, "", ("127.0.0.1", 443))]
        with patch("addon_server.app.socket.getaddrinfo", return_value=private):
            with self.assertRaisesRegex(ValueError, "non_public_dns_address_refused"):
                _resolve_public_sockaddrs("origin.example", 443)

    def test_dns_validation_returns_only_checked_socket_addresses(self):
        public = [(2, 1, 6, "", ("8.8.8.8", 443))]
        with patch("addon_server.app.socket.getaddrinfo", return_value=public):
            self.assertEqual(_resolve_public_sockaddrs("origin.example", 443), public)

    def test_connection_uses_checked_ip_and_original_tls_hostname(self):
        record = (2, 1, 6, "", ("8.8.8.8", 443))
        sock = MagicMock()
        tls_socket = object()
        context = MagicMock()
        context.wrap_socket.return_value = tls_socket
        with (
            patch("addon_server.app._resolve_public_sockaddrs", return_value=[record]),
            patch("addon_server.app.socket.socket", return_value=sock) as socket_factory,
        ):
            connection = _PinnedHTTPSConnection("origin.example", 443, timeout=3)
            connection._context = context
            connection.connect()
        socket_factory.assert_called_once_with(2, 1, 6)
        sock.connect.assert_called_once_with(("8.8.8.8", 443))
        context.wrap_socket.assert_called_once_with(sock, server_hostname="origin.example")
        self.assertIs(connection.sock, tls_socket)


class SereinFailoverTests(unittest.IsolatedAsyncioTestCase):
    async def test_primary_timeout_falls_through_to_alternate_instance(self):
        from unittest.mock import AsyncMock
        import httpx
        from addon_server import app as gateway

        primary = _base_from_manifest(
            "https://serein.gaury.dev/user-a/manifest.json", "serein", "primary")
        alternate = _base_from_manifest(
            "https://serein-alt.gaury.dev/user-b/manifest.json", "serein", "alternate",
            "serein-alt.gaury.dev")
        with (
            patch.object(gateway, "_refresh_provider_database", new=AsyncMock()),
            patch.object(gateway, "_ensure_metrics_loaded", new=AsyncMock()),
            patch.object(gateway, "configured_upstreams", return_value=[primary, alternate]),
            patch.object(gateway, "_is_provider_cooling_down", return_value=False),
            patch.object(gateway, "_record_provider_event", new=AsyncMock()) as record,
            patch.object(gateway, "_get_json", new=AsyncMock(side_effect=[
                httpx.ReadTimeout("primary timed out"),
                {"tracks": [{"id": "track-42", "title": "Test Track"}]},
            ])) as get_json,
        ):
            result = await gateway.search(q="Test Track", provider="serein")
        self.assertEqual(len(result["tracks"]), 1)
        self.assertEqual(_decode_track_id(result["tracks"][0]["id"]),
                         ("serein", "alternate", "track-42"))
        self.assertEqual(get_json.await_count, 2)
        self.assertEqual(record.await_count, 2)

    async def test_instance_filter_probes_only_selected_serein_instance(self):
        from unittest.mock import AsyncMock
        from addon_server import app as gateway

        primary = _base_from_manifest(
            "https://serein.gaury.dev/user-a/manifest.json", "serein", "primary")
        alternate = _base_from_manifest(
            "https://serein-alt.gaury.dev/user-b/manifest.json", "serein", "alternate",
            "serein-alt.gaury.dev")
        with (
            patch.object(gateway, "_refresh_provider_database", new=AsyncMock()),
            patch.object(gateway, "_ensure_metrics_loaded", new=AsyncMock()),
            patch.object(gateway, "configured_upstreams", return_value=[primary, alternate]),
            patch.object(gateway, "_is_provider_cooling_down", return_value=False),
            patch.object(gateway, "_record_provider_event", new=AsyncMock()),
            patch.object(gateway, "_get_json", new=AsyncMock(return_value={
                "tracks": [{"id": "alternate-track", "title": "Test Track"}],
            })) as get_json,
        ):
            result = await gateway.search(q="Test Track", provider="serein", instance="alternate")
        self.assertEqual(_decode_track_id(result["tracks"][0]["id"]),
                         ("serein", "alternate", "alternate-track"))
        get_json.assert_awaited_once()
        self.assertEqual(get_json.await_args.args[0].instance, "alternate")
        self.assertEqual(get_json.await_args.args[0].base_url, "https://serein-alt.gaury.dev/user-b")

    async def test_primary_first_with_results_prevents_extra_request(self):
        from unittest.mock import AsyncMock
        from addon_server import app as gateway

        primary = _base_from_manifest(
            "https://serein.gaury.dev/user-a/manifest.json", "serein", "primary")
        alternate = _base_from_manifest(
            "https://serein-alt.gaury.dev/user-b/manifest.json", "serein", "alternate",
            "serein-alt.gaury.dev")
        with (
            patch.object(gateway, "_refresh_provider_database", new=AsyncMock()),
            patch.object(gateway, "_ensure_metrics_loaded", new=AsyncMock()),
            patch.object(gateway, "configured_upstreams", return_value=[primary, alternate]),
            patch.object(gateway, "_is_provider_cooling_down", return_value=False),
            patch.object(gateway, "_record_provider_event", new=AsyncMock()),
            patch.object(gateway, "_get_json", new=AsyncMock(return_value={
                "tracks": [{"id": "primary-track", "title": "Test Track"}],
            })) as get_json,
        ):
            result = await gateway.search(q="Test Track", provider="serein")
        self.assertEqual(len(result["tracks"]), 1)
        self.assertEqual(_decode_track_id(result["tracks"][0]["id"]),
                         ("serein", "primary", "primary-track"))
        get_json.assert_awaited_once()


class RedirectDiagnosticTests(unittest.TestCase):
    def test_bounded_classification(self):
        from urllib.error import HTTPError
        from addon_server.app import _redirect_diagnostic
        source = "https://serein.gaury.dev/private-secret/manifest.json"
        for location, expected, secure in (
            ("/login?secret=private-secret", "same_host", True),
            ("https://serein-alt.gaury.dev/private-secret", "approved_provider_host", True),
            ("https://private-secret.example/path", "unapproved_host", True),
            ("http://serein.gaury.dev/login", "same_host", False),
            ("https://user:private-secret@serein.gaury.dev/", "invalid", True),
            ("", "invalid", False),
        ):
            with self.subTest(expected=expected, secure=secure):
                exc = HTTPError(source, 302, "Found", {"Location": location}, None)
                self.assertEqual(_redirect_diagnostic(source, exc),
                                 {"status": 302, "destination": expected, "https": secure})

    def test_redirect_remains_refused(self):
        from urllib.error import HTTPError
        from addon_server.app import _get_json_sync, _safe_upstream_error_code, _RefusedRedirect
        source = "https://serein.gaury.dev/private-secret/manifest.json"
        with patch("addon_server.app.urllib.request.build_opener") as build:
            build.return_value.open.side_effect = HTTPError(
                source, 307, "Redirect", {"Location": "/login"}, None)
            with self.assertRaises(_RefusedRedirect) as caught:
                _get_json_sync(source)
            self.assertEqual(_safe_upstream_error_code(caught.exception), "upstream_redirect_refused")
            self.assertEqual(caught.exception.diagnostic["status"], 307)
            self.assertEqual(build.return_value.open.call_count, 1)


class DeploymentRevisionTests(unittest.TestCase):
    def test_revision_accepts_only_full_hex_sha(self):
        from addon_server.app import _deployment_revision
        for value, expected in (
            ("A" * 40, "a" * 40),
            ("", None),
            ("a" * 39, None),
            ("a" * 41, None),
            ("g" * 40, None),
            ("private-token", None),
            ("a" * 40 + "\n", None),
        ):
            with self.subTest(value=value):
                with patch.dict("os.environ", {"RENDER_GIT_COMMIT": value}):
                    self.assertEqual(_deployment_revision(), expected)

    def test_missing_revision_is_unknown(self):
        from addon_server.app import _deployment_revision
        with patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(_deployment_revision())


if __name__ == "__main__":
    unittest.main()
