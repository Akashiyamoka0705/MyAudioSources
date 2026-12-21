import unittest
from copy import deepcopy
import httpx

from audio_engine.core import Candidate, SearchRequest
from audio_engine.wikimedia import WikimediaSourceAdapter, WikimediaError, _record, _Gate, failure_reason


class Gate:
    async def enter(self): pass
    def cooldown(self, seconds=60): pass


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
            if req.url.params.get("list")=="search":
                self.assertNotIn("prop",req.url.params)
                return httpx.Response(200,json={"query":{"search":[{"ns":6,"pageid":123}]}})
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
            self.assertEqual(seen[2]["pageids"],"123")
            self.assertIn("filetype:audio",seen[0]["srsearch"])
            self.assertIn("filemime:flac",seen[0]["srsearch"])
            page["imageinfo"][0]["extmetadata"]["LicenseShortName"]["value"]="CC BY"
            with self.assertRaises(WikimediaError):
                await adapter.resolve(candidate)

    async def test_no_album_isrc_or_wrong_duration_substitution(self):
        def handler(req):
            if req.url.params.get("list")=="search":
                return httpx.Response(200,json={"query":{"search":[{"ns":6,"pageid":123}]}})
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
            def cooldown(self, seconds=60): self.cooled=True
        gate=G()
        def handler(req):
            return httpx.Response(429)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter=WikimediaSourceAdapter(client,gate)
            with self.assertRaises(WikimediaError):
                await adapter.search(SearchRequest("Test Song",browse=True))
        self.assertTrue(gate.cooled)

    async def test_specific_failure_reason_and_no_followup_during_cooldown(self):
        for response,expected in ((httpx.Response(429,headers={"Retry-After":"180"}),"commons_http_429"),
                                  (httpx.Response(503),"commons_http_503"),
                                  (httpx.Response(403),"commons_http_403"),
                                  (httpx.Response(200,json={"error":{"code":"maxlag","info":"private host"}},
                                                  headers={"Retry-After":"180"}),"commons_maxlag"),
                                  (httpx.Response(200,json={"error":{"code":"ratelimited"}}),"commons_api_rate_limited")):
            with self.subTest(expected=expected):
                calls=[]
                gate=_Gate()
                def handler(req):
                    calls.append(req)
                    return response
                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    adapter=WikimediaSourceAdapter(client,gate)
                    with self.assertRaisesRegex(WikimediaError,expected) as caught:
                        await adapter.search(SearchRequest("Test Song",browse=True))
                    self.assertEqual(failure_reason(caught.exception),expected)
                    with self.assertRaisesRegex(WikimediaError,"commons_cooldown"):
                        await adapter.search(SearchRequest("Other Song",browse=True))
                self.assertEqual(len(calls),1)
                if expected in ("commons_http_429","commons_maxlag"):
                    import time
                    self.assertGreater(gate.cooldown_until-time.monotonic(),175)

    async def test_empty_and_invalid_payloads_are_distinct(self):
        for payload,expected in (({"batchcomplete":True},None),
                                 ({"query":{"search":[]}},None),
                                 ({"query":[]}, "commons_invalid_response"),
                                 ({"error":{"code":"search-error","info":"private detail"}},"commons_api_search_error"),
                                 ({"error":{"code":"badvalue"}},"commons_api_invalid_parameter"),
                                 ({"error":{"code":"something","info":"private detail"}},"commons_api_error")):
            async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda req:httpx.Response(200,json=payload))) as client:
                adapter=WikimediaSourceAdapter(client,Gate())
                if expected:
                    with self.assertRaisesRegex(WikimediaError,expected):
                        await adapter.search(SearchRequest("Test",browse=True))
                else:
                    self.assertEqual(await adapter.search(SearchRequest("Test",browse=True)),[])
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda req:httpx.Response(200,text="not JSON"))) as client:
            with self.assertRaisesRegex(WikimediaError,"commons_invalid_json"):
                await WikimediaSourceAdapter(client,Gate()).search(SearchRequest("Test",browse=True))

    async def test_transport_failure_never_exposes_raw_request(self):
        def handler(req):
            raise httpx.ReadTimeout("private request details", request=req)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaisesRegex(WikimediaError,"^commons_timeout$") as caught:
                await WikimediaSourceAdapter(client,Gate()).search(SearchRequest("Test",browse=True))
            self.assertEqual(failure_reason(caught.exception),"commons_timeout")

    async def test_search_hydrates_only_valid_native_ids(self):
        seen=[]
        def handler(req):
            seen.append(req.url.params)
            if req.url.params.get("list")=="search":
                return httpx.Response(200,json={"query":{"search":[
                    {"ns":6,"pageid":123},{"ns":6,"pageid":123},{"ns":0,"pageid":456},
                    {"ns":6,"pageid":"789"}]}})
            extra=fixture()
            extra["pageid"]=999
            return httpx.Response(200,json={"query":{"pages":[fixture(),extra]}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            rows=await WikimediaSourceAdapter(client,Gate()).search(
                SearchRequest("Test Song Test Artist",browse=True,strict_identity=True))
        self.assertEqual([row["id"] for row in rows],["123"])
        self.assertEqual(len(seen),2)
        self.assertEqual(seen[1]["pageids"],"123")
