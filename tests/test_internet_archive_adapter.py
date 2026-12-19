import unittest
import httpx

from audio_engine.core import Candidate, SearchRequest
from audio_engine.internet_archive import InternetArchiveSourceAdapter, InternetArchiveError


class InternetArchiveAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_audio_items(self):
        seen = {}
        def handler(request):
            seen["host"] = request.url.host
            seen["query"] = request.url.params["q"]
            return httpx.Response(200, json={"response": {"docs": [
                {"identifier": "live_recording_01", "title": "Example Song", "creator": "Example Artist"},
                {"identifier": "bad/id", "title": "Bad ID"},
            ]}})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = InternetArchiveSourceAdapter(client)
        rows = await adapter.search(SearchRequest(query="Example Song"))
        self.assertEqual(seen["host"], "archive.org")
        self.assertIn("mediatype:audio", seen["query"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["artist"], "Example Artist")
        await client.aclose()

    async def test_search_ranks_title_and_artist_relevance(self):
        def handler(request):
            return httpx.Response(200, json={"response": {"docs": [
                {"identifier": "unrelated", "title": "Music for Public Spaces", "creator": "Various"},
                {"identifier": "target", "title": "Example Song", "creator": "Example Artist"},
            ]}})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = InternetArchiveSourceAdapter(client)
        rows = await adapter.search(SearchRequest(
            query="Example Song", title="Example Song", artist="Example Artist"
        ))
        self.assertEqual(rows[0]["id"], "target")
        self.assertEqual(rows[1]["id"], "unrelated")
        await client.aclose()

    async def test_resolve_prefers_original_flac_and_requires_allowlisted_rights(self):
        def handler(request):
            return httpx.Response(200, json={
                "metadata": {"mediatype": "audio", "licenseurl":
                    "https://creativecommons.org/licenses/by/4.0/"},
                "files": [
                    {"name": "song.mp3", "source": "original", "size": "1000"},
                    {"name": "song.flac", "source": "original", "size": "4000"},
                    {"name": "song_64kb.mp3", "source": "derivative", "size": "500"},
                ],
            })
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = InternetArchiveSourceAdapter(client)
        result = await adapter.resolve(Candidate("internet-archive", "Internet Archive",
            "last_resort", "item_12345", "Song"))
        self.assertTrue(result["url"].endswith("/item_12345/song.flac"))
        self.assertEqual(result["codec"], "flac")
        self.assertEqual(result["evidence"]["file_origin"], "original")
        await client.aclose()

    async def test_unknown_rights_are_rejected(self):
        def handler(request):
            return httpx.Response(200, json={
                "metadata": {"mediatype": "audio", "title": "Song"},
                "files": [{"name": "song.mp3", "source": "original", "size": "1000"}],
            })
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = InternetArchiveSourceAdapter(client)
        with self.assertRaisesRegex(InternetArchiveError, "license_not_allowlisted"):
            await adapter.resolve(Candidate("internet-archive", "Internet Archive",
                "last_resort", "item_12345", "Song"))
        await client.aclose()

    async def test_free_form_public_domain_text_is_not_a_license(self):
        def handler(request):
            return httpx.Response(200, json={
                "metadata": {"mediatype": "audio", "rights": "This recording is public domain"},
                "files": [{"name": "song.mp3", "source": "original", "size": "1000"}],
            })
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = InternetArchiveSourceAdapter(client)
        with self.assertRaisesRegex(InternetArchiveError, "license_not_allowlisted"):
            await adapter.resolve(Candidate("internet-archive", "Internet Archive",
                "last_resort", "item_12345", "Song"))
        await client.aclose()

    async def test_noncommercial_and_sharealike_licenses_are_not_allowlisted(self):
        for license_url in (
            "https://creativecommons.org/licenses/by-nc/4.0/",
            "https://creativecommons.org/licenses/by-sa/4.0/",
        ):
            def handler(request, license_url=license_url):
                return httpx.Response(200, json={
                    "metadata": {"mediatype": "audio", "licenseurl": license_url},
                    "files": [{"name": "song.mp3", "source": "original", "size": "1000"}],
                })
            client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            adapter = InternetArchiveSourceAdapter(client)
            with self.assertRaisesRegex(InternetArchiveError, "license_not_allowlisted"):
                await adapter.resolve(Candidate("internet-archive", "Internet Archive",
                    "last_resort", "item_12345", "Song"))
            await client.aclose()

    async def test_license_url_substring_or_untrusted_host_is_not_accepted(self):
        for license_url in (
            "https://evil.example/creativecommons.org/licenses/by/4.0/",
            "http://creativecommons.org/licenses/by/4.0/",
            "https://creativecommons.org.evil.example/licenses/by/4.0/",
        ):
            def handler(request, license_url=license_url):
                return httpx.Response(200, json={
                    "metadata": {"mediatype": "audio", "licenseurl": license_url},
                    "files": [{"name": "song.mp3", "source": "original", "size": "1000"}],
                })
            client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            adapter = InternetArchiveSourceAdapter(client)
            with self.assertRaisesRegex(InternetArchiveError, "license_not_allowlisted"):
                await adapter.resolve(Candidate("internet-archive", "Internet Archive",
                    "last_resort", "item_12345", "Song"))
            await client.aclose()

    async def test_restricted_item_is_rejected(self):
        def handler(request):
            return httpx.Response(200, json={
                "metadata": {"mediatype": "audio", "licenseurl":
                    "https://creativecommons.org/publicdomain/zero/1.0/",
                    "access-restricted-item": "true"},
                "files": [{"name": "song.mp3", "source": "original", "size": "1000"}],
            })
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter = InternetArchiveSourceAdapter(client)
        with self.assertRaisesRegex(InternetArchiveError, "item_restricted"):
            await adapter.resolve(Candidate("internet-archive", "Internet Archive",
                "last_resort", "item_12345", "Song"))
        await client.aclose()


if __name__ == "__main__":
    unittest.main()
