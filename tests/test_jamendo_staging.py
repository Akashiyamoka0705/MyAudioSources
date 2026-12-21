import unittest
from dataclasses import replace

import httpx

from audio_engine.core import Candidate, SearchRequest
from audio_engine.jamendo import JamendoError, JamendoStagingAdapter

# Synthetic track and credential. Never sent to the network.
CLIENT_ID = "fixture-client"


def track(**changes):
    return {
        "id": "123", "name": "Example Song", "artist_name": "Example Artist",
        "album_name": "Example Album", "duration": 201,
        "license_ccurl": "http://creativecommons.org/licenses/by-nc-nd/3.0/",
        "shareurl": "https://www.jamendo.com/track/123",
        "audio": "https://prod-1.storage.jamendo.com/?trackid=123&format=flac&from=app-example",
        "audiodownload": "https://prod-1.storage.jamendo.com/download/track/123/flac/",
        "audiodownload_allowed": False, **changes,
    }


def payload(rows):
    return {"headers": {"status": "success", "code": 0}, "results": rows}


class Gate:
    def __init__(self):
        self.entries = 0
        self.cooldowns = []
    async def enter(self):
        self.entries += 1
    def cooldown(self, delay):
        self.cooldowns.append(delay)


def adapter(client, gate=None, **overrides):
    settings = dict(authorized_test=True, noncommercial=True, attribution_ready=True)
    settings.update(overrides)
    return JamendoStagingAdapter(CLIENT_ID, client=client, gate=gate or Gate(), **settings)


class JamendoStagingTests(unittest.IsolatedAsyncioTestCase):
    request = SearchRequest("Example Song Example Artist", title="Example Song",
                           artist="Example Artist", album="Example Album", duration_seconds=201,
                           strict_identity=True)

    async def test_no_network_without_all_prerequisites_and_registry_disabled(self):
        def handler(request):
            self.fail("must not make a network request")
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            for flag in ("authorized_test", "noncommercial", "attribution_ready"):
                source = adapter(client, **{flag:False})
                self.assertFalse(source.enabled)
                with self.assertRaisesRegex(JamendoError, "not_authorized"):
                    await source.search(self.request)
            from audio_engine.registry import SourceRegistry
            reg = SourceRegistry()
            reg.register(adapter(client))
            self.assertEqual(reg.adapters_for("discovery"), ())

    async def test_search_and_native_lookup_only_stream_with_attribution(self):
        seen = []
        def handler(request):
            self.assertEqual(request.url.host, "api.jamendo.com")
            self.assertEqual(request.url.path, "/v3.0/tracks/")
            self.assertEqual(request.url.params["audioformat"], "flac")
            self.assertEqual(request.url.params["client_id"], CLIENT_ID)
            seen.append(dict(request.url.params))
            return httpx.Response(200, json=payload([track()]))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            source = adapter(client)
            rows = await source.search(self.request)
            self.assertEqual(len(rows), 1)
            self.assertNotIn("storage.jamendo.com", str(rows))
            self.assertNotIn(CLIENT_ID, str(rows))
            self.assertIn("unverified", rows[0]["quality"])
            item = Candidate.from_mapping(rows[0], source.source_id, source.source_name, source.tier)
            resolved = await source.resolve(item)
            self.assertEqual(resolved["url"], track()["audio"])
            self.assertNotIn("download", resolved["url"])
            self.assertEqual(resolved["evidence"]["sourcePage"], track()["shareurl"])
            self.assertEqual(resolved["evidence"]["creatorCredit"], "Example Artist")
            self.assertFalse(resolved["evidence"]["persistent_cache_allowed"])
            self.assertEqual(seen[1]["id"], "123")

    async def test_reject_wrong_identity_unverified_isrc_and_unsafe_stream_shapes(self):
        for changes in (
            {"artist_name":"Another Artist"}, {"duration":30}, {"name":"Example Song Live"},
            {"audio":""}, {"audio":track()["audiodownload"]}, {"audio":"http://prod-1.storage.jamendo.com/?trackid=123&format=flac"},
            {"audio":"https://prod-1.storage.jamendo.com.evil.test/?trackid=123&format=flac"},
            {"audio":"https://prod-1.storage.jamendo.com/?trackid=456&format=flac"},
            {"audio":"https://prod-1.storage.jamendo.com/?trackid=123&format=mp31"},
            {"audio":"https://prod-1.storage.jamendo.com/?trackid=123&format=flac&format=flac"},
            {"audio":"https://prod-1.storage.jamendo.com/?trackid=123&format=flac&client_id=fixture-client"},
            {"license_ccurl":""}, {"license_ccurl":"https://evil.test/licenses/by/4.0/"},
            {"shareurl":"https://www.jamendo.com/track/456"},
        ):
            with self.subTest(changes=changes):
                async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, json=payload([track(**changes)])))) as client:
                    self.assertEqual(await adapter(client).search(self.request), [])
        def handler(request):
            self.fail("ISRC lookup must not make a network request")
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            self.assertEqual(await adapter(client).search(replace(self.request, isrc="USABC1234567")), [])

    async def test_resolve_checks_current_recording_license_and_duration(self):
        candidate = Candidate("jamendo", "Jamendo", "discovery", "123", "Example Song",
                              "Example Artist", "Example Album", 201)
        for changes in ({"id":"456"}, {"duration":204}, {"album_name":"Other Edition"},
                        {"license_ccurl":""}, {"artist_name":"Cover Artist"}):
            with self.subTest(changes=changes):
                async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, json=payload([track(**changes)])))) as client:
                    with self.assertRaisesRegex(JamendoError, "recording_or_license_changed"):
                        await adapter(client).resolve(candidate)

    async def test_throttling_no_retry_and_no_sensitive_error(self):
        gate = Gate()
        calls = []
        def handler(request):
            calls.append(request)
            return httpx.Response(429, headers={"Retry-After":"180"})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaisesRegex(JamendoError, "^jamendo_http_error$"):
                await adapter(client, gate).search(self.request)
        self.assertEqual(len(calls), 1)
        self.assertEqual(gate.cooldowns, [180])
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"headers":{"status":"failed","error_message":CLIENT_ID},"results":[]}))) as client:
            with self.assertRaisesRegex(JamendoError, "^jamendo_api_error$"):
                await adapter(client).search(self.request)
