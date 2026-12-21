import unittest
import httpx
from audio_engine.openverse import OpenverseCatalog, OpenverseError, commons_title, _Gate
from audio_engine.core import SearchRequest
from audio_engine.wikimedia import WikimediaSourceAdapter
from test_wikimedia_adapter import fixture, Gate

def lead(**kwargs):
    return dict({"title":"Test Song","creator":"Test Artist","source":"wikimedia","license":"cc0",
        "category":"music","mature":False,
        "foreign_landing_url":"https://commons.wikimedia.org/wiki/File:Test_Song.flac",
        "url":"https://untrusted.example/raw.flac"}, **kwargs)

class GateOV:
    def enter(self): pass
    def cooldown(self, seconds=3600): self.cooled=True

class OpenverseTests(unittest.IsolatedAsyncioTestCase):
    def test_native_title_boundary(self):
        self.assertEqual(commons_title(lead()),"File:Test Song.flac")
        for url in ("https://commons.wikimedia.org.evil.test/wiki/File:Test.flac",
                    "https://commons.wikimedia.org/wiki/File:foo%7CFile:bar.flac",
                    "https://commons.wikimedia.org/wiki/File:foo%252Fbar.flac",
                    "https://commons.wikimedia.org/wiki/File:foo.flac?x=1",
                    "https://commons.wikimedia.org/wiki/File:foo.ogg"):
            self.assertIsNone(commons_title(lead(foreign_landing_url=url)))
        self.assertIsNone(commons_title(lead(license="by")))
        self.assertIsNone(commons_title(lead(source="jamendo")))

    async def test_leads_are_metadata_only(self):
        def handler(req):
            self.assertEqual(req.url.host,"api.openverse.org")
            self.assertEqual(req.url.params["category"],"music")
            return httpx.Response(200,json={"results":[lead(),lead(mature=True),lead(category="sound_effect"),lead(source="jamendo",license="by")]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            rows=await OpenverseCatalog(client,GateOV()).leads("test")
            self.assertEqual(len(rows),2)
            self.assertTrue(all(r["playable"] is False and r["requiresPrimaryVerification"] and "url" not in r for r in rows))

    async def test_primary_validation_after_index_lookup(self):
        page=fixture()
        def handler(req):
            if req.url.host=="api.openverse.org":
                return httpx.Response(200,json={"results":[lead()]})
            self.assertEqual(req.url.host,"commons.wikimedia.org")
            if "generator" in req.url.params:
                return httpx.Response(200,json={"query":{"pages":[]}})
            self.assertEqual(req.url.params["titles"],"File:Test Song.flac")
            return httpx.Response(200,json={"query":{"pages":[page]}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter=WikimediaSourceAdapter(client,Gate(),OpenverseCatalog(client,GateOV()))
            req=SearchRequest("Test Song Test Artist",browse=True)
            self.assertEqual(len(await adapter.search(req)),1)
            page["imageinfo"][0]["extmetadata"]["LicenseShortName"]["value"]="CC BY"
            self.assertEqual(await adapter.search(req),[])

    async def test_no_retry_or_redirect(self):
        gate=GateOV()
        calls=[]
        def handler(req):
            calls.append(req)
            return httpx.Response(429)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(OpenverseError):
                await OpenverseCatalog(client,gate).leads("test")
        self.assertTrue(gate.cooled)
        self.assertEqual(len(calls),1)

    def test_budget(self):
        gate=_Gate()
        gate.enter()
        with self.assertRaises(OpenverseError): gate.enter()

    async def test_targeted_cc0_flac_query_only_returns_native_titles(self):
        def handler(req):
            self.assertEqual(req.url.host,"api.openverse.org")
            self.assertEqual(req.url.params["license"],"cc0")
            self.assertEqual(req.url.params["extension"],"flac")
            return httpx.Response(200,json={"results":[lead(),lead(source="jamendo"),
                lead(license="by"),lead(foreign_landing_url="https://evil.test/wiki/File:Bad.flac")]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            titles=await OpenverseCatalog(client,GateOV()).commons_titles("Test Song")
        self.assertEqual(titles,["File:Test Song.flac"])

    async def test_independent_lookup_never_fetches_index_media_or_wrong_page(self):
        from audio_engine.commons_index_leads import cc0_commons_leads
        seen=[]
        page=fixture()
        wrong=fixture()
        wrong["pageid"]=456
        wrong["title"]="File:Other.flac"
        def handler(req):
            seen.append(req)
            if req.url.host=="api.openverse.org":
                return httpx.Response(200,json={"results":[lead()]})
            self.assertEqual(req.url.host,"commons.wikimedia.org")
            self.assertEqual(req.url.params["titles"],"File:Test Song.flac")
            self.assertNotIn("generator",req.url.params)
            return httpx.Response(200,json={"query":{"pages":[page,wrong]}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            catalog=OpenverseCatalog(client,GateOV())
            adapter=WikimediaSourceAdapter(client,Gate())
            request=SearchRequest("Test Song Test Artist",browse=True,strict_identity=True)
            rows=await cc0_commons_leads(catalog,adapter,request)
            self.assertEqual([row["id"] for row in rows],["123"])
            self.assertNotIn("https://",str(rows))
            self.assertEqual(len(seen),2)
            page["imageinfo"][0]["extmetadata"]["LicenseShortName"]["value"]="CC BY"
            self.assertEqual(await cc0_commons_leads(catalog,adapter,request),[])

    async def test_index_retry_after_and_no_followup(self):
        class GateTest(GateOV):
            def cooldown(self,seconds=3600):
                self.delay=seconds
        gate=GateTest()
        def handler(req):
            return httpx.Response(503,headers={"Retry-After":"7200"})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaisesRegex(OpenverseError,"openverse_http_503"):
                await OpenverseCatalog(client,gate).commons_titles("test")
        self.assertEqual(gate.delay,7200)
