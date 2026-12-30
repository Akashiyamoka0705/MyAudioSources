"""Opt-in Discovery-first gateway. Existing root and Discovery routes are unchanged."""
from __future__ import annotations

import asyncio
import json
import math
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request

from audio_engine.core import Candidate, SearchRequest, match_score, _browse_norm
from audio_engine.known_media import verify_known_media
from audio_engine.commercial_metadata import IntentLookup, resolve_gateway_intent
from . import discovery

ORDER=(("serein","primary"),("serein","alternate"),("muzo","primary"))
TTL=30*60
MAX_ENTRIES=500
DISCOVERY_BUDGET=7.0
SEARCH_BUDGET=9.0
INTENT_BUDGET=2.5
KNOWN_RESERVE=3.0
MAX_INFLIGHT_SEARCHES=12
KNOWN_BUDGET=12
STREAM_BUDGET=18


def _mode(quality):
    key=re.sub(r"[^a-z0-9]","",quality.casefold())
    if key in {"","auto","any","default"}: return "auto"
    if key in {"lossless","flac","hifi"}: return "lossless"
    if key in {"hires","hireslossless","highres","highresolution","highreslossless"}: return "hires"
    if key in {"lossy","mp3","aac"}: return "lossy"
    return "other"


def _atmos(value):
    return value.strip().casefold() not in {"","false","0","no","off","none"}


def _quality_ok(mode, quality, sample_rate=None, bit_depth=None):
    if mode=="auto": return quality in {"LOSSLESS","LOSSY"}
    if mode=="lossless": return quality=="LOSSLESS"
    if mode=="lossy": return quality=="LOSSY"
    if mode=="hires":
        return (quality=="LOSSLESS" and type(sample_rate) in (int,float) and sample_rate>=48000
                and type(bit_depth) in (int,float) and bit_depth>=24)
    return False


def _string(value):
    if isinstance(value,dict): value=value.get("name","")
    if isinstance(value,list):
        parts=[_string(v) for v in value[:10]]
        value=", ".join(p for p in parts if p)
    return value.strip()[:300] if isinstance(value,str) and not any(ord(c)<32 for c in value) else ""


def _duration(row):
    for key,mult in (("duration",1),("durationSeconds",1),("durationMs",.001),("duration_ms",.001)):
        val=row.get(key)
        if type(val) in (int,float) and math.isfinite(val) and 0<val*mult<=86400:
            return val*mult
    return None


def _candidate(row, source):
    return Candidate(source,source,"known",str(row.get("id","")),_string(row.get("title")),
                     _string(row.get("artist") or row.get("artists")),_string(row.get("album")),
                     _duration(row),_string(row.get("isrc")).upper())


def _recording_key(item, row):
    # Only collapse positively identified copies of the same release/version.
    # Missing identifiers or conflicting release/quality evidence stay separate.
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", item.isrc or ""):
        return None
    if not item.album or not item.duration_seconds:
        return None
    return (item.isrc, item.title.strip().casefold(), item.artist.strip().casefold(),
            item.album.strip().casefold(), item.duration_seconds,
            str(row.get("audioQuality", "")), str(row.get("format", "")),
            str(row.get("sampleRate", "")), str(row.get("bitDepth", "")))


def _deduplicate_recordings(entries):
    seen=set()
    result=[]
    for entry in entries:
        key=_recording_key(entry[1],entry[0])
        if key is not None:
            if key in seen: continue
            seen.add(key)
        result.append(entry)
    return result

def _safe_row(row, token, tier, source):
    item=_candidate(row, source)
    result={"id":token,"title":item.title,"artist":item.artist,"album":item.album,
            "duration":item.duration_seconds,"sourceTier":tier,"source":source}
    for key in ("format","audioQuality"):
        if isinstance(row.get(key),str):
            result[key]=row[key][:40]
    # Known provider rows are descriptive, not independently media-qualified.
    result["qualityEvidence"]="media_header" if tier=="discovery" else "provider_reported"
    return result


@dataclass(frozen=True)
class Entry:
    tier:str
    inner_id:str
    source:str
    position:tuple[str,str] | None
    identity:SearchRequest
    quality:str
    atmos:str
    discovery_quality:str=""


class _AvailabilityDenied(HTTPException):
    def __init__(self):
        super().__init__(503, "Curated provider unavailable")


class Unified:
    def __init__(self, known_search, known_stream, configured, media_verifier=verify_known_media, *, availability=None):
        self.known_search=known_search
        self.known_stream=known_stream
        self.configured=configured
        self.availability=availability
        self.media_verifier=media_verifier
        self.entries=OrderedDict()
        self.lock=threading.Lock()
        self.semaphore=asyncio.Semaphore(3)
        self.searches={}

    def _remember(self, entry):
        token=uuid4().hex
        with self.lock:
            now=time.monotonic()
            for key,(_,expires) in list(self.entries.items()):
                if expires<=now: self.entries.pop(key,None)
            while len(self.entries)>=MAX_ENTRIES: self.entries.popitem(last=False)
            self.entries[token]=(entry,now+TTL)
        return token

    def _read(self, token):
        if not re.fullmatch(r"[a-f0-9]{32}",token):
            raise HTTPException(404,"Unknown unified track")
        with self.lock:
            stored=self.entries.get(token)
            if not stored or stored[1]<=time.monotonic():
                self.entries.pop(token,None)
                raise HTTPException(404,"Unified track expired; search again")
            return stored[0]

    @staticmethod
    def _identity(item, request):
        # Preserve explicit identity fields; avoid invented ISRC or release.
        return SearchRequest(item.title+" "+item.artist,title=item.title,artist=item.artist,
                             album=request.album or item.album,
                             duration_seconds=request.duration_seconds if request.duration_seconds is not None else item.duration_seconds,
                             isrc=request.isrc or item.isrc,strict_identity=True)

    def _dispatch_allowed(self, position):
        # None preserves the existing production route until explicit activation.
        if self.availability is None:
            return position in ORDER
        from .provider_lifecycle import eligible_fallbacks
        try:
            if position not in ORDER:
                return False
            configured={(p.provider,p.instance) for p in self.configured()}
            name = ".".join(position)
            return position in configured and name in eligible_fallbacks((name,), self.availability())
        except Exception:
            return False

    def _require_dispatch(self, position):
        if self.availability is not None and not self._dispatch_allowed(position):
            raise _AvailabilityDenied()

    async def _guarded_call(self, position, call, *args, **kwargs):
        # Check inside the dispatched coroutine, not just before scheduling it.
        self._require_dispatch(position)
        result=await call(*args,**kwargs)
        # An in-flight response is not authority to continue after suspension.
        self._require_dispatch(position)
        return result

    async def _known(self, request, quality, atmos, after=None, deadline=None):
        try:
            configured={(p.provider,p.instance) for p in self.configured()}
        except Exception:
            configured=set()
        unavailable=0
        start=ORDER.index(after)+1 if after in ORDER else 0
        for position in ORDER[start:]:
            if position not in configured: continue
            provider,instance=position
            depth=60 if after is None and request.browse and request.browse_kind in {"artist","album"} else 30
            options={"candidate_limit":depth} if depth>30 else {}
            try:
                payload=await asyncio.wait_for(self._guarded_call(position,self.known_search,q=request.query,title=request.title if not request.browse else "",
                    artist=request.artist,quality=quality,atmos=atmos,provider=provider,instance=instance,**options),KNOWN_BUDGET)
                rows=payload.get("tracks",[]) if isinstance(payload,dict) else []
                eligible=[]
                seen_ids=set()
                for row in rows[:depth] if isinstance(rows,list) else []:
                    if not isinstance(row,dict) or row.get("preview_only") is True or row.get("is_preview") is True: continue
                    ident=row.get("id")
                    if not isinstance(ident,str) or len(ident)>1000 or not ident.startswith(f"{provider}.{instance}."): continue
                    item=_candidate(row,provider)
                    if not item.title or not item.artist or match_score(request,item)[0]<.78: continue
                    if ident in seen_ids: continue
                    seen_ids.add(ident)
                    eligible.append((row,item,position))
                if eligible:
                    # Select a missing normalized title/artist lead, not an existing row.
                    present={_browse_norm(item.title+' '+item.artist) for _,item,_ in eligible}
                    present.add(_browse_norm(request.query))
                    lead=next((value for value in request.browse_leads if _browse_norm(value) and _browse_norm(value) not in present),None)
                    # One optional same-provider metadata lead for sparse browse.
                    if (after is None and request.browse and request.browse_kind in {"artist","album"}
                            and len(eligible)<20 and lead
                            and (deadline is None or deadline-asyncio.get_running_loop().time()>0.9)):
                        try:
                            extra=await asyncio.wait_for(self._guarded_call(position,self.known_search,
                                q=lead,title="",artist="",quality=quality,
                                atmos=atmos,provider=provider,instance=instance,**options),timeout=0.75)
                            extra_rows=extra.get("tracks",[]) if isinstance(extra,dict) else []
                            for row in extra_rows[:depth] if isinstance(extra_rows,list) else []:
                                if not isinstance(row,dict) or row.get("preview_only") is True or row.get("is_preview") is True: continue
                                ident=row.get("id")
                                if not isinstance(ident,str) or len(ident)>1000 or not ident.startswith(f"{provider}.{instance}.") or ident in seen_ids: continue
                                item=_candidate(row,provider)
                                if not item.title or not item.artist or match_score(request,item)[0]<.78: continue
                                seen_ids.add(ident)
                                eligible.append((row,item,position))
                        except _AvailabilityDenied:
                            raise
                        except Exception:
                            pass
                    if request.browse and after is None:
                        # Catalog corroboration breaks relevance ties for classified browse only.
                        # It is not a popularity or release-identity signal.
                        leads={_browse_norm(value) for value in request.browse_leads} if request.browse_kind in {"artist","album"} else set()
                        eligible.sort(key=lambda entry: (-match_score(request,entry[1])[0],
                            _browse_norm(entry[1].title+' '+entry[1].artist) not in leads))
                        eligible=_deduplicate_recordings(eligible)
                    self._require_dispatch(position)
                    return eligible,unavailable
            except (HTTPException,TimeoutError,ValueError,OSError):
                unavailable+=1
            except Exception:
                unavailable+=1
        return [],unavailable

    def _search_finished(self, key, task):
        # Retrieve exceptions even if all waiting HTTP clients disconnected.
        if not task.cancelled():
            task.exception()
        if self.searches.get(key) is task:
            self.searches.pop(key, None)

    async def search(self, context, request, quality, atmos):
        client=context.client.host if context.client else "unknown"
        discovery._enforce_search_rate_limit("unified:"+client)
        key=(client,request,quality,atmos)
        task=self.searches.get(key)
        if task is None or task.done():
            if len(self.searches)>=MAX_INFLIGHT_SEARCHES:
                raise HTTPException(503,"Search capacity reached; retry shortly")
            task=asyncio.create_task(self._search_bounded(context,request,quality,atmos))
            self.searches[key]=task
            task.add_done_callback(lambda done: self._search_finished(key,done))
        # A timed-out client must not cancel a shared lookup. No completed
        # results or failures are cached here; metadata already has a TTL cache.
        result=await asyncio.shield(task)
        # Shared search waiters may resume after the authority has changed.
        if self.availability is not None:
            for row in result.get("tracks",[]):
                if row.get("sourceTier")=="known_provider":
                    self._require_dispatch(tuple(row["source"].split(".")))
        return result

    async def _search_bounded(self, context, request, quality, atmos):
        loop=asyncio.get_running_loop()
        deadline=loop.time()+SEARCH_BUDGET
        try:
            async with asyncio.timeout_at(deadline):
                async with self.semaphore:
                    refined=await resolve_gateway_intent(request,lookup=IntentLookup(timeout=INTENT_BUDGET))
                    return await self._search_tiers(context,refined,quality,atmos,deadline)
        except TimeoutError:
            raise HTTPException(503,"Search deadline exceeded; retry shortly") from None

    async def _discovery_rows(self, context, request, quality, atmos, deadline):
        mode=_mode(quality)
        def early_accept(item):
            return (item.evidence.get("stream_probe")=="range_supported"
                    and _quality_ok(mode,discovery._audio_quality(item.evidence.get("integrity")),
                                    item.evidence.get("sample_rate"),item.evidence.get("bit_depth")))
        response=await discovery.search_discovery(context,request,deadline=deadline,early_accept=early_accept)
        chosen=[]
        for row in response.get("tracks",[])[:5]:
            if not isinstance(row,dict) or not isinstance(row.get("id"),str): continue
            item=discovery._get_cached_candidate(row["id"])
            if (item.evidence.get("stream_probe")!="range_supported"
                    or not _quality_ok(mode,row.get("audioQuality"),item.evidence.get("sample_rate"),item.evidence.get("bit_depth"))):
                continue
            entry=Entry("discovery",row["id"],item.source_name,None,
                        self._identity(item,request),quality,atmos,row.get("audioQuality",""))
            chosen.append((row,entry))
        return chosen

    def _known_rows(self, rows, request, quality, atmos):
        return {"tracks":[_safe_row(row,self._remember(Entry("known_provider",row["id"],".".join(pos),pos,
                   self._identity(item,request),quality,atmos)),"known_provider",".".join(pos))
                   for row,item,pos in rows[:(30 if request.browse_kind in {"artist", "album"} else 20 if request.browse_kind == "metadata_ambiguous" else 10)]]}

    async def _search_tiers(self, context, request, quality, atmos, deadline):
        if _atmos(atmos) or _mode(quality)=="other":
            rows,failures=await self._known(request,quality,atmos,deadline=deadline)
            if not rows and failures:
                raise HTTPException(503,"No qualified result; one or more sources unavailable")
            return self._known_rows(rows,request,quality,atmos)

        loop=asyncio.get_running_loop()
        # Reserve part of the remaining global budget for the curated chain.
        now=loop.time()
        discovery_deadline=min(now+DISCOVERY_BUDGET,deadline-min(KNOWN_RESERVE,max(0,deadline-now)/2))
        failed=False
        try:
            async with asyncio.timeout_at(discovery_deadline):
                choices=await self._discovery_rows(context,request,quality,atmos,discovery_deadline)
            if choices:
                return {"tracks":[_safe_row(row,self._remember(entry),"discovery",entry.source)
                                  for row,entry in choices]}
        except HTTPException as exc:
            if exc.status_code in {400,429}: raise
            failed=True
        except Exception:
            failed=True
        rows,failures=await self._known(request,quality,atmos,deadline=deadline)
        if rows:
            return self._known_rows(rows,request,quality,atmos)
        if failed or failures:
            raise HTTPException(503,"No qualified result; one or more sources unavailable")
        return {"tracks":[]}

    async def _resolve_known(self, ident, quality, atmos, identity, *, position=None):
        if self.availability is not None:
            if (position not in ORDER or not isinstance(ident,str)
                    or not ident.startswith(".".join(position)+".")
                    or len(ident)<=len(".".join(position))+1):
                raise _AvailabilityDenied()
        response=await asyncio.wait_for(self._guarded_call(position,self.known_stream,
            ident,quality=quality,atmos=atmos),STREAM_BUDGET)
        payload=json.loads(response.body) if hasattr(response,"body") else response
        if not isinstance(payload,dict):
            raise HTTPException(502,"Known provider returned an invalid stream")
        url=discovery._require_public_https(payload.get("url"))
        # Keep existing provider protocol, adding independent bounded evidence.
        # Unsupported/encrypted streams retain explicit provider-reported status.
        mode=_mode(quality)
        labels=" ".join(str(payload.get(k,"")) for k in ("audioQuality","quality","format","codec")).casefold()
        declared_lossless=("lossless" in labels or bool(re.search(r"\bflac\b|\balac\b",labels))) and not any(
            negative in labels for negative in ("lossy","not lossless","non-lossless","unknown lossless"))
        evidence=await self._guarded_call(position,self.media_verifier,url,identity,payload)
        if evidence.get("status")=="rejected":
            raise HTTPException(502,"Provider media failed recording qualification")
        verified=evidence.get("status")=="header_verified"
        if verified:
            measured=evidence.get("quality")
            if declared_lossless and measured=="LOSSY":
                raise HTTPException(502,"Provider lossless declaration conflicts with media")
            if mode in {"lossless","hires","lossy"} and not _quality_ok(mode,measured,
                    evidence.get("sample_rate"),evidence.get("bit_depth")):
                raise HTTPException(502,"Provider media does not meet requested quality")
            if _atmos(atmos) and evidence.get("codec")!="eac3":
                raise HTTPException(502,"Provider media does not match requested Atmos codec family")
            # Evidence establishes EAC3 family only, not JOC extensions.
            if not _atmos(atmos):
                result={**payload,"url":url,"sourceTier":"known_provider",
                        "audioQuality":measured,"qualityEvidence":"media_header",
                        "mediaVerification":evidence}
                for source,target in (("sample_rate","sampleRate"),("bit_depth","bitDepth"),("channels","channels")):
                    if type(evidence.get(source)) is int: result[target]=evidence[source]
                return result
        if mode=="lossless" and not declared_lossless:
            raise HTTPException(502,"Provider did not declare requested lossless quality")
        if mode=="hires" and not (declared_lossless and _quality_ok("hires","LOSSLESS",
                payload.get("sampleRate"),payload.get("bitDepth"))):
            raise HTTPException(502,"Provider did not declare requested high-resolution quality")
        if mode=="lossy" and declared_lossless:
            raise HTTPException(502,"Provider did not declare requested lossy quality")
        if _atmos(atmos) and not any(term in labels for term in ("atmos","eac3-joc","e-ac-3-joc")):
            raise HTTPException(502,"Provider did not declare requested Atmos quality")
        return {**payload,"url":url,"sourceTier":"known_provider","qualityEvidence":"provider_reported","mediaVerification":evidence}

    async def stream(self, token, quality, atmos):
        entry=self._read(token)
        if quality and _mode(entry.quality)!="auto" and quality.casefold()!=entry.quality.casefold():
            raise HTTPException(409,"Quality changed; search again")
        if atmos and _atmos(entry.atmos)!=_atmos(atmos):
            raise HTTPException(409,"Atmos selection changed; search again")
        quality=quality or entry.quality
        atmos=atmos or entry.atmos
        async with self.semaphore:
            try:
                if entry.tier=="known_provider":
                    return await self._resolve_known(entry.inner_id,quality,atmos,entry.identity,position=entry.position)
                if _atmos(atmos) or _mode(quality)=="other": raise HTTPException(502,"Discovery does not support selected quality")
                payload=await asyncio.wait_for(discovery.discovery_stream(entry.inner_id),STREAM_BUDGET)
                required=_mode(quality)
                if required=="auto" and entry.discovery_quality=="LOSSLESS": required="lossless"
                if (payload.get("rangeSupport")!="range_supported" or not _quality_ok(required,
                        payload.get("audioQuality"),payload.get("sampleRate"),payload.get("bitDepth"))):
                    raise HTTPException(502,"Discovery stream no longer meets quality or seeking requirements")
                return {**payload,"sourceTier":"discovery","qualityEvidence":"media_header"}
            except Exception:
                # Never substitute a similarly named recording after playback
                # failure. Require title/artist and a release/duration/ISRC discriminator.
                identity=entry.identity
                if not (identity.title and identity.artist and (identity.album or identity.duration_seconds or identity.isrc)):
                    raise HTTPException(502,"Selected stream unavailable; search again") from None
                # Commons creator credit need not be a commercial performer.
                if entry.tier=="discovery" and entry.source=="Wikimedia Commons":
                    raise HTTPException(502,"Selected recording unavailable; search again") from None
                if _mode(quality)=="auto" and entry.discovery_quality=="LOSSLESS": quality="LOSSLESS"
                after = entry.position
                # Try at most one identity-qualified candidate per remaining
                # provider position; a failed resolver must not end the chain.
                for _ in ORDER:
                    rows,_=await self._known(identity,quality,atmos,after=after)
                    if not rows:
                        break
                    row, _, after = rows[0]
                    try:
                        return await self._resolve_known(row["id"],quality,atmos,identity,position=after)
                    except Exception:
                        continue
                raise HTTPException(502,"Selected recording unavailable; no verified identity fallback") from None


def install_unified(app, known_search, known_stream, configured):
    service=Unified(known_search,known_stream,configured)
    router=APIRouter()

    @router.get("/manifest.json")
    async def manifest():
        return {"id":"org.myaudiosources.unified","name":"MyAudioSources Unified (Preview)",
                "version":"0.2.3","resources":["search","stream"],"searchMetadata":True,"bitchordAuth":False}

    @router.get("/search")
    async def search(context: Request,q:str=Query("",max_length=200),title:str=Query("",max_length=200),
                     artist:str=Query("",max_length=200),album:str=Query("",max_length=300),
                     duration:float|None=Query(None,gt=0,le=86400),isrc:str=Query("",max_length=20),
                     quality:str=Query("",max_length=80),atmos:str=Query("",max_length=40)):
        if not q.strip(): return {"tracks":[]}
        request=SearchRequest(q.strip(),title=title.strip() or q.strip(),artist=artist.strip(),
            album=album.strip(),duration_seconds=duration,isrc=isrc.strip().upper(),
            browse=not any((title.strip(),artist.strip(),album.strip(),duration,isrc.strip())),strict_identity=True)
        return await service.search(context,request,quality,atmos)

    @router.get("/stream/{track_id}")
    async def stream(track_id:str,quality:str=Query("",max_length=80),atmos:str=Query("",max_length=40)):
        return await service.stream(track_id,quality,atmos)

    app.include_router(router,prefix="/unified")
    return service
