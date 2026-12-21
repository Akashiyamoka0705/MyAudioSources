import unittest
from copy import deepcopy
import httpx

from audio_engine.core import Candidate, SearchRequest
from audio_engine.wikimedia import WikimediaSourceAdapter, WikimediaError, _record


class Gate:
    async def enter(self): pass
    def cooldown(self): pass


def fixture():
    return {"pageid":123,"ns":6,"title":"File:Test Song.flac","imageinfo":[{
        "mediatype":"AUDIO","mime":"audio/flac","url":"https://upload.wikimedia.org/wikipedia/commons/a/ab/Test_Song.flac",
        "duration":180,"extmetadata":{
          "LicenseUrl":{"value":"https://creativecommons.org/publicdomain/zero/1.0/"},
          "LicenseShortName":{"value":"CC0"},"Restrictions":{"value":""},
          "ObjectName":{"value":"Test Song"},"Artist":{"value":"<a href='/wiki/User:Test'>Test Artist</a>"},
        }}]}


class CommonsTests(unittest.IsolatedAsyncioTestCase):
    def test_reject_non_primary_or_wrong_license(self):
        for changes in (
            {"url":"https://upload.wikimedia.org.evil.example/wikipedia/commons/a/ab/Test.flac"},
            {"url":"https://upload.wikimedia.org/wikipedia/commons/a/ab/Test.flac?token=x"},
            {"mime":"audio/mpeg"},{"mediatype":"VIDEO"},{"filehidden":True},
        ):
            page=fixture()
            page["imageinfo"][0].update(changes)
            self.assertIsNone(_record(page))
        for key,value in (("LicenseUrl","https://creativecommons.org/licenses/by/4.0/"),
                          ("LicenseShortName","Public domain"),("Restrictions","restricted"),
                          ("Artist","Unknown")):
            page=fixture()
            page["imageinfo"][0]["extmetadata"][key]["value"]=value
            self.assertIsNone(_record(page))

    def test_public_cache_timestamp_only(self):
        page=fixture()
        page["imageinfo"][0]["url"] += "?20130924072650"
        page["imageinfo"][0]["extmetadata"]["LicenseUrl"]["value"] = "http://creativecommons.org/publicdomain/zero/1.0/deed.en"
        self.assertIsNotNone(_record(page))

    def test_known_tracking_removed_but_other_parameters_rejected(self):
        page=fixture()
        original=page["imageinfo"][0]["url"]
        page["imageinfo"][0]["url"]=original+"?utm_source=commons&utm_campaign=api&utm_content=original"
        self.assertEqual(_record(page)["_media"],original)
        page["imageinfo"][0]["url"]+="&token=opaque"
        self.assertIsNone(_record(page))

    async def test_search_and_fresh_resolution(self):
        seen=[]
        page=fixture()
        def handler(req):
            seen.append(req.url.params)
            self.assertEqual(req.url.host,"commons.wikimedia.org")
            return httpx.Response(200,json={"query":{"pages":[page]}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter=WikimediaSourceAdapter(client,Gate())
            rows=await adapter.search(SearchRequest("Test Song Test Artist",browse=True,strict_identity=True))
            self.assertEqual(len(rows),1)
            self.assertNotIn("_media",rows[0])
            self.assertNotIn("url",rows[0])
            candidate=Candidate.from_mapping(rows[0],adapter.source_id,adapter.source_name,adapter.tier)
            result=await adapter.resolve(candidate)
            self.assertEqual(result["codec"],"flac")
            self.assertEqual(seen[1]["pageids"],"123")
            self.assertIn("filetype:audio",seen[0]["gsrsearch"])
            page["imageinfo"][0]["extmetadata"]["LicenseShortName"]["value"]="CC BY"
            with self.assertRaises(WikimediaError):
                await adapter.resolve(candidate)

    async def test_native_filename_alias_is_browse_only_and_revalidated(self):
        page = fixture()
        page["title"] = "File:Goldberg Variations BWV 988 01 Aria.flac"
        page["imageinfo"][0]["extmetadata"]["ObjectName"]["value"] = "Aria"
        calls = []
        def handler(req):
            calls.append(req.url.params)
            return httpx.Response(200, json={"query":{"pages":[page]}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = WikimediaSourceAdapter(client, Gate())
            query = "Goldberg Variations BWV 988 Aria"
            rows = await adapter.search(SearchRequest(query, browse=True, strict_identity=True))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["title"], "Aria")
            self.assertNotIn("_media", rows[0])
            candidate = Candidate.from_mapping(rows[0], adapter.source_id, adapter.source_name, adapter.tier)
            self.assertEqual((await adapter.resolve(candidate))["codec"], "flac")
            self.assertEqual(calls[1]["pageids"], "123")

            for wrong in ("Goldberg Variations BWV 989 Aria",
                          "Goldberg Variations BWV 988 02 Aria",
                          "Goldberg Variations BWV 988"):
                self.assertEqual(await adapter.search(SearchRequest(wrong, browse=True, strict_identity=True)), [])
            self.assertEqual(await adapter.search(SearchRequest(query, title=query,
                artist="Test Artist", strict_identity=True)), [])

            page["title"] = "File:Different work.flac"
            with self.assertRaises(WikimediaError):
                await adapter.resolve(candidate)

    async def test_filename_alias_never_overrides_license_or_version(self):
        page = fixture()
        page["title"] = "File:Goldberg Variations BWV 988 01 Aria.flac"
        page["imageinfo"][0]["extmetadata"]["ObjectName"]["value"] = "Aria (Remix)"
        def handler(req):
            return httpx.Response(200, json={"query":{"pages":[page]}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = WikimediaSourceAdapter(client, Gate())
            request = SearchRequest("Goldberg Variations BWV 988 Aria", browse=True, strict_identity=True)
            self.assertEqual(await adapter.search(request), [])
            page["imageinfo"][0]["extmetadata"]["ObjectName"]["value"] = "Aria"
            page["imageinfo"][0]["extmetadata"]["LicenseShortName"]["value"] = "CC BY"
            self.assertEqual(await adapter.search(request), [])

    async def test_no_album_isrc_or_wrong_duration_substitution(self):
        def handler(req):
            return httpx.Response(200,json={"query":{"pages":[fixture()]}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter=WikimediaSourceAdapter(client,Gate())
            for req in (SearchRequest("Test Song",title="Test Song",artist="Test Artist",isrc="USAAA1234567"),
                        SearchRequest("Test Song",title="Test Song",artist="Test Artist",album="Album"),
                        SearchRequest("Test Song",title="Test Song",artist="Wrong Artist"),
                        SearchRequest("Test Song",title="Test Song",artist="Test Artist",duration_seconds=200)):
                self.assertEqual(await adapter.search(req),[])

    async def test_upstream_throttling_has_no_retry(self):
        class G(Gate):
            cooled=False
            def cooldown(self): self.cooled=True
        gate=G()
        def handler(req):
            return httpx.Response(429)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter=WikimediaSourceAdapter(client,gate)
            with self.assertRaises(WikimediaError):
                await adapter.search(SearchRequest("Test Song",browse=True))
        self.assertTrue(gate.cooled)
