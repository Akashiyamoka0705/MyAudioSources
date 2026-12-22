"""Offline regression coverage for metadata intent and fallback ordering."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

from audio_engine.commercial_metadata import IntentLookup, resolve_gateway_intent, commercial_search
from audio_engine.core import SearchRequest, Candidate, match_score
from audio_engine.metadata import MetadataRecord, MetadataAdapterError
from audio_engine.audius import AudiusSourceAdapter
from addon_server.unified import Unified, ORDER
from addon_server import discovery
from fastapi import HTTPException


def record(source, ident, title, artist, album="", disambiguation=""):
    return MetadataRecord(source, ident, title, artist, album, disambiguation=disambiguation)


def request(q):
    return SearchRequest(q, title=q, browse=True, strict_identity=True)


def adapter(rows=(), error=None):
    value = AsyncMock()
    value.search.return_value = rows
    value.search.side_effect = error
    return value


class IntentIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_itunes_fallback_preserves_exact_title_artist(self):
        mb = adapter(error=MetadataAdapterError("musicbrainz_cooldown"))
        apple = adapter([record("itunes", "1", "Yellow", "Coldplay")])
        result = await resolve_gateway_intent(request("Yellow Coldplay"), lookup=IntentLookup(apple, mb))
        self.assertEqual((result.title, result.artist), ("Yellow", "Coldplay"))
        self.assertFalse(result.browse)
        self.assertTrue(result.intent_checked)
        self.assertEqual(match_score(result, Candidate("p","P","discovery","x","Yellow","Other"))[0], 0)
        self.assertIn('recording:"Yellow"', mb.search.await_args.args[0])
        self.assertIs(await resolve_gateway_intent(result, lookup=IntentLookup(apple, mb)), result)
        self.assertEqual(apple.search.await_count, 1)

    async def test_conflicting_catalogs_do_not_guess(self):
        apple = adapter([record("itunes","1","Yellow","Coldplay")])
        mb = adapter([record("musicbrainz","1","Yellow","Other")])
        result = await resolve_gateway_intent(request("Yellow"), lookup=IntentLookup(apple, mb))
        self.assertTrue(result.browse)
        self.assertEqual(result.artist, "")

    async def test_artist_intent_excludes_same_name_title(self):
        rows = [record("itunes","1","Decode","Paramore")]
        result = await resolve_gateway_intent(request("Paramore"), lookup=IntentLookup(adapter(rows),adapter()))
        self.assertEqual(result.browse_kind, "artist")
        self.assertEqual(result.browse_leads, ("Decode Paramore",))
        self.assertGreater(match_score(result,Candidate("p","P","discovery","x","Decode","Paramore"))[0],0)
        self.assertEqual(match_score(result,Candidate("p","P","discovery","y","Paramore","Other"))[0],0)

    async def test_album_intent_requires_actual_album(self):
        rows = [record("itunes","1","Decode","Paramore","Brand New Eyes")]
        result = await resolve_gateway_intent(request("Brand New Eyes"),lookup=IntentLookup(adapter(rows),adapter()))
        self.assertEqual(result.browse_kind,"album")
        self.assertGreater(match_score(result,Candidate("p","P","discovery","x","Decode","Paramore","Brand New Eyes"))[0],0)
        self.assertEqual(match_score(result,Candidate("p","P","discovery","y","Brand New Eyes","Other","Other"))[0],0)
        metadata = await commercial_search(request("Brand New Eyes"),itunes=adapter(rows),musicbrainz=adapter())
        self.assertEqual(metadata["results"][0]["identity"],"browse_album")
        self.assertFalse(metadata["results"][0]["playable"])

    async def test_disambiguation_only_version_is_not_refined(self):
        rows = [record("musicbrainz","1","Yellow","Coldplay",disambiguation="live")]
        result = await resolve_gateway_intent(request("Yellow Coldplay"),lookup=IntentLookup(adapter(),adapter(rows)))
        self.assertTrue(result.browse)

    async def test_audius_lead_is_bounded_and_checked_against_artist(self):
        rows = [record("itunes","1","Decode","Paramore")]
        req = await resolve_gateway_intent(request("Paramore"),lookup=IntentLookup(adapter(rows),adapter()))
        source = AudiusSourceAdapter()
        with patch.object(source, "_request_json", AsyncMock(side_effect=[
            {"data":[{"id":"wrong","title":"Paramore","user":{"name":"Other"}}]},
            {"data":[{"id":"right","title":"Decode","user":{"name":"Paramore"}}]}
        ])) as fetch:
            found=await source.search(req)
        self.assertEqual(fetch.await_count,2)
        self.assertEqual(fetch.await_args.args[1]["query"],"Decode Paramore")
        self.assertEqual(found[0]["id"],"right")

    async def test_structured_requests_never_query_metadata_preflight(self):
        lookup = adapter(error=AssertionError("unexpected"))
        result = await resolve_gateway_intent(SearchRequest("Yellow",title="Yellow",artist="Coldplay"),lookup=lookup)
        self.assertTrue(result.intent_checked)
        lookup.search.assert_not_awaited()


class CombinedBrowseCatalogTests(unittest.IsolatedAsyncioTestCase):
    async def test_agreed_artist_catalogs_contribute_unique_leads(self):
        apple = adapter([record("itunes","1","Track A","Artist"),
                         record("itunes","2","Track B","Artist")])
        mb = adapter([record("musicbrainz","1","Track C","Artist"),
                      record("musicbrainz","2","Track A","Artist")])
        result = await resolve_gateway_intent(request("Artist"), lookup=IntentLookup(apple, mb))
        self.assertEqual(result.browse_kind, "artist")
        self.assertEqual(result.browse_leads, ("Track C Artist", "Track A Artist", "Track B Artist"))
        self.assertEqual(apple.search.await_count, 1)
        self.assertEqual(mb.search.await_count, 1)

    async def test_agreed_album_catalogs_contribute_unique_leads(self):
        apple = adapter([record("itunes","1","Track A","Artist","Album")])
        mb = adapter([record("musicbrainz","1","Track B","Artist","Album")])
        result = await resolve_gateway_intent(request("Album"), lookup=IntentLookup(apple, mb))
        self.assertEqual(result.browse_kind, "album")
        self.assertEqual(result.browse_leads, ("Track B Artist", "Track A Artist"))

    async def test_agreed_exact_recording_keeps_single_catalog_identity(self):
        apple = adapter([record("itunes","1","Song","Artist")])
        mb = adapter([record("musicbrainz","1","Song","Artist")])
        result = await resolve_gateway_intent(request("Song Artist"), lookup=IntentLookup(apple, mb))
        self.assertFalse(result.browse)
        self.assertEqual((result.title, result.artist), ("Song", "Artist"))


class UnifiedIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_preflight_identity_applies_to_known_fallback(self):
        rows = [record("itunes","1","Decode","Paramore")]
        known = AsyncMock(side_effect=[
            {"tracks":[{"id":"serein.primary.bad","title":"Paramore","artist":"Other"}]},
            {"tracks":[{"id":"serein.alternate.good","title":"Decode","artist":"Paramore"}]}
        ])
        service=Unified(known,AsyncMock(),lambda:[SimpleNamespace(provider=p,instance=i) for p,i in ORDER])
        context=SimpleNamespace(client=SimpleNamespace(host="intent-test"))
        refined = await resolve_gateway_intent(request("Paramore"),lookup=IntentLookup(adapter(rows),adapter()))
        with patch("addon_server.unified.resolve_gateway_intent",AsyncMock(return_value=refined)), \
             patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[]})) as d, \
             patch.object(discovery,"_enforce_search_rate_limit"):
            result=await service.search(context,request("Paramore"),"","")
        self.assertIs(d.await_args.args[1],refined)
        self.assertEqual(result["tracks"][0]["source"],"serein.alternate")
        self.assertEqual(len(result["tracks"]),1)
        self.assertEqual(known.await_count,2)
        self.assertEqual([c.kwargs["instance"] for c in known.await_args_list], ["primary","alternate"])
        self.assertEqual(refined.browse_leads, ("Decode Paramore",))
        self.assertEqual(known.await_args_list[-1].kwargs["q"], "Paramore")

    async def test_failed_known_resolution_continues_to_next_provider(self):
        known=AsyncMock(side_effect=[
            {"tracks":[{"id":"serein.primary.x","title":"Song","artist":"Artist","duration":180}]},
            {"tracks":[{"id":"serein.alternate.x","title":"Song","artist":"Artist","duration":180}]},
            {"tracks":[{"id":"muzo.primary.x","title":"Song","artist":"Artist","duration":180}]},
        ])
        resolve=AsyncMock(side_effect=[HTTPException(502,"unavailable"),HTTPException(502,"unavailable"),
                                      {"url":"https://cdn.example/music","format":"flac","audioQuality":"LOSSLESS"}])
        service=Unified(known,resolve,lambda:[SimpleNamespace(provider=p,instance=i) for p,i in ORDER],
                        media_verifier=AsyncMock(return_value={"status":"unverified"}))
        context=SimpleNamespace(client=SimpleNamespace(host="intent-test"))
        req=SearchRequest("Song Artist",title="Song",artist="Artist",strict_identity=True)
        with patch.object(discovery,"search_discovery",AsyncMock(return_value={"tracks":[]})), \
             patch.object(discovery,"_enforce_search_rate_limit"):
            result=await service.search(context,req,"LOSSLESS","")
            stream=await service.stream(result["tracks"][0]["id"],"","")
        self.assertEqual(stream["sourceTier"],"known_provider")
        self.assertEqual([c.args[0] for c in resolve.await_args_list],["serein.primary.x","serein.alternate.x","muzo.primary.x"])


class MetadataCollisionRegression(unittest.IsolatedAsyncioTestCase):
    async def test_self_titled_album_does_not_hide_artist_intent(self):
        rows = [record("itunes","1","Decode","Paramore","Paramore"),
                record("itunes","2","Still Into You","Paramore","Paramore"),
                record("itunes","3","Paramore","Other","Unrelated")]
        result = await resolve_gateway_intent(request("Paramore"),lookup=IntentLookup(adapter(rows),adapter()))
        self.assertEqual(result.browse_kind,"artist")
        self.assertEqual(match_score(result,Candidate("p","P","discovery","x","Paramore","Other"))[0],0)

    async def test_single_title_wins_over_album_name_collision(self):
        rows = [record("itunes","1","Like Jennie","Jennie","Ruby"),
                record("itunes","2","Like Jennie (Remix)","Other","Like Jennie")]
        result=await resolve_gateway_intent(request("Like Jennie"),lookup=IntentLookup(adapter(rows),adapter()))
        self.assertEqual(result.artist,"Jennie")
        self.assertEqual(match_score(result,Candidate("p","P","discovery","x","Like Jennie","Other"))[0],0)

    async def test_ambiguous_title_browse_excludes_uncorroborated_artist(self):
        rows=[record("itunes","1","Yellow","Coldplay"),record("itunes","2","Yellow","Other")]
        result=await resolve_gateway_intent(request("Yellow"),lookup=IntentLookup(adapter(rows),adapter()))
        self.assertEqual(result.browse_kind,"metadata_ambiguous")
        self.assertEqual(match_score(result,Candidate("p","P","discovery","x","Yellow","Unlisted"))[0],0)
        self.assertGreater(match_score(result,Candidate("p","P","discovery","x","Yellow","Coldplay"))[0],0)


class SoundtrackBrowseTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_soundtrack_requires_catalog_pair_and_release(self):
        rows = [record("itunes","1","Song","Artist","Example Soundtrack Deluxe")]
        result = await resolve_gateway_intent(request("Example Soundtrack"), lookup=IntentLookup(adapter(rows),adapter()))
        self.assertEqual(result.browse_kind,"soundtrack")
        self.assertGreater(match_score(result,Candidate("p","P","discovery","x","Song","Artist","Example Soundtrack Deluxe"))[0],0)
        self.assertEqual(match_score(result,Candidate("p","P","discovery","x","Song","Artist","Other Album"))[0],0)
        self.assertEqual(match_score(result,Candidate("p","P","discovery","x","Other","Artist","Example Soundtrack Deluxe"))[0],0)

    async def test_exact_title_collision_not_reclassified(self):
        rows = [record("itunes","1","Example Soundtrack","Artist"),record("itunes","2","Song","Other","Example Soundtrack Deluxe")]
        result = await resolve_gateway_intent(request("Example Soundtrack"), lookup=IntentLookup(adapter(rows),adapter()))
        self.assertNotEqual(result.browse_kind,"soundtrack")

    async def test_qualified_soundtrack_metadata_release(self):
        rows = [record("itunes","1","Song","Artist","Example (Original Motion Picture Soundtrack)"),
                record("itunes","2","Other","Artist","Example Studio Album"),
                record("itunes","3","Different","Artist","Unrelated Soundtrack")]
        result = await resolve_gateway_intent(request("Example Soundtrack"), lookup=IntentLookup(adapter(rows),adapter()))
        self.assertEqual(result.browse_kind,"soundtrack")
        self.assertEqual(result.browse_pairs,(("song","artist"),))
