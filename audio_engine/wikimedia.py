"""Conservative Wikimedia Commons original-FLAC discovery.

Only explicit CC0 recording files are eligible. No scraping, arbitrary
URL resolution, previews or inference from the composition's age.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
import threading
import time
import unicodedata
from urllib.parse import urlsplit, unquote, parse_qsl, urlunsplit
from email.utils import parsedate_to_datetime

import httpx

from .core import Candidate, SearchRequest, match_score

API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "MyAudioSourcesBot/0.3 (https://github.com/Akashiyamoka0705/MyAudioSources)"
MAX_BYTES = 1_500_000
MAX_RESULTS = 5
CC0_URLS = {"https://creativecommons.org/publicdomain/zero/1.0/",
            "http://creativecommons.org/publicdomain/zero/1.0/",
            "https://creativecommons.org/publicdomain/zero/1.0/deed.en",
            "http://creativecommons.org/publicdomain/zero/1.0/deed.en"}


class WikimediaError(ValueError):
    pass


# Fixed categories only: never expose a request URL, raw API error, or query.
FAILURE_CODES = frozenset({
    "commons_rate_limited_locally", "commons_cooldown", "commons_http_429",
    "commons_http_503", "commons_http_403", "commons_http_error",
    "commons_maxlag", "commons_api_rate_limited", "commons_api_error",
    "commons_api_search_error", "commons_api_invalid_parameter", "commons_api_permission_denied",
    "commons_response_too_large", "commons_invalid_response",
    "commons_invalid_json", "commons_timeout", "commons_transport_error",
    "commons_invalid_page_id", "commons_recording_or_license_changed",
})
STOP_CODES = frozenset({"commons_cooldown", "commons_rate_limited_locally",
    "commons_http_429", "commons_http_503", "commons_http_403",
    "commons_maxlag", "commons_api_rate_limited", "commons_api_permission_denied"})


def failure_reason(exc):
    if isinstance(exc, WikimediaError) and str(exc) in FAILURE_CODES:
        return str(exc)
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return "commons_timeout"
    return "commons_unexpected_error"


def _retry_after(value):
    try:
        if isinstance(value, str) and value.isdecimal() and len(value) <= 12:
            return max(60, int(value))
        if value:
            return max(60, parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, TypeError, OverflowError):
        pass
    return 60


class _Gate:
    """Process-wide no-burst admission and bounded response to upstream throttling."""
    def __init__(self):
        self.lock = threading.Lock()
        self.next_at = 0.0
        self.cooldown_until = 0.0

    async def enter(self):
        with self.lock:
            now = time.monotonic()
            if now < self.cooldown_until:
                raise WikimediaError("commons_cooldown")
            delay = max(0.0, self.next_at - now)
            if delay > 2.0:
                raise WikimediaError("commons_rate_limited_locally")
            self.next_at = now + delay + 1.0
        if delay:
            await asyncio.sleep(delay)
            with self.lock:
                if time.monotonic() < self.cooldown_until:
                    raise WikimediaError("commons_cooldown")

    def cooldown(self, seconds=60):
        with self.lock:
            self.cooldown_until = max(self.cooldown_until, time.monotonic() + max(60, seconds))
            self.next_at = max(self.next_at, self.cooldown_until)


_GATE = _Gate()


def _plain(value):
    if not isinstance(value, str) or len(value) > 4000:
        return ""
    # Metadata may contain inline links. Discard markup, never render HTML.
    text = html.unescape(re.sub(r"<[^>]*>", "", value))
    if any(ord(c) < 32 and c not in "\t\r\n" for c in text):
        return ""
    text = " ".join(text.split())
    return text if len(text) <= 300 and not any(c in text for c in "<>") else ""


def _norm(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))


def _meta(meta, key):
    entry = meta.get(key)
    return entry.get("value") if isinstance(entry, dict) else None


def _tracking_only(query):
    if not query:
        return False
    try:
        pairs=parse_qsl(query,strict_parsing=True,max_num_fields=3)
    except ValueError:
        return False
    return (bool(pairs) and len({k for k,_ in pairs})==len(pairs)
            and all(k in {"utm_source","utm_campaign","utm_content"} and
                    bool(re.fullmatch(r"[A-Za-z0-9_. -]{1,100}",v)) for k,v in pairs))


def _safe_media(url):
    if not isinstance(url, str) or len(url) > 4096:
        return False
    try:
        p = urlsplit(url)
        return (p.scheme == "https" and p.hostname == "upload.wikimedia.org"
                and p.port in (None,443) and not (p.username or p.password or p.fragment)
                and (not p.query or re.fullmatch(r"[0-9]{14}",p.query) or p.query=="download=1" or _tracking_only(p.query))
                and not any(x in unquote(p.path.rsplit("/",1)[-1]) for x in ("/","\\"))
                and bool(re.fullmatch(r"/wikipedia/commons/[a-f0-9]/[a-f0-9]{2}/[^/]+\.flac",p.path,re.I)))
    except ValueError:
        return False


def _record(page):
    if (not isinstance(page, dict) or page.get("ns") != 6 or type(page.get("pageid")) is not int
            or page["pageid"] < 1 or page.get("missing") or page.get("invalid")):
        return None
    filename = page.get("title")
    if not isinstance(filename,str) or not filename.startswith("File:") or not filename.lower().endswith(".flac"):
        return None
    infos = page.get("imageinfo")
    if not isinstance(infos,list) or len(infos)!=1 or not isinstance(infos[0],dict):
        return None
    info=infos[0]
    if (info.get("filehidden") or info.get("mediatype") != "AUDIO"
            or info.get("mime") not in ("audio/flac","audio/x-flac") or not _safe_media(info.get("url"))):
        return None
    meta=info.get("extmetadata")
    if not isinstance(meta,dict):
        return None
    # Explicit dedication on this file. PDM or composition-only PD is not enough.
    if (_meta(meta,"LicenseUrl") not in CC0_URLS
            or _plain(_meta(meta,"LicenseShortName")).casefold() not in ("cc0","cc0 1.0")
            or _meta(meta,"Restrictions") not in (None,"",False)):
        return None
    title=_plain(_meta(meta,"ObjectName")) or _plain(filename[5:-5])
    if title.lower().endswith(".flac"):
        title=title[:-5].strip()
    creator=_plain(_meta(meta,"Artist"))
    if not title or not creator or creator.casefold() in ("unknown","anonymous","unknown author"):
        return None
    # The metadata field is a creator credit, not proof of a commercial performer.
    duration=info.get("duration")
    if type(duration) not in (int,float) or not 0 < duration <= 86400:
        duration=None
    return {"id":str(page["pageid"]),"title":title,"artist":creator,"duration":duration,
            "codec":"flac","quality":"Original FLAC file (unverified bytes)",
            "_media":urlunsplit(urlsplit(info["url"])._replace(query=""))
                     if _tracking_only(urlsplit(info["url"]).query) else info["url"]}


class WikimediaSourceAdapter:
    source_id="wikimedia-commons"
    source_name="Wikimedia Commons"
    tier="discovery"
    enabled=True

    def __init__(self, client=None, gate=None, lead_catalog=None):
        self.client=client
        self.gate=gate or _GATE
        self.lead_catalog=lead_catalog

    async def _request_query(self, params):
        await self.gate.enter()
        client=self.client or httpx.AsyncClient(timeout=6,trust_env=False,follow_redirects=False)
        try:
            async with client.stream("GET",API,params={
                "action":"query","format":"json","formatversion":"2",
                "maxlag":"5",**params},
                headers={"User-Agent":USER_AGENT,"Accept":"application/json"},
                follow_redirects=False) as response:
                retry = _retry_after(response.headers.get("Retry-After"))
                status = response.status_code
                if status in (429,503,403):
                    self.gate.cooldown(retry)
                    raise WikimediaError(f"commons_http_{status}")
                if status != 200:
                    raise WikimediaError("commons_http_error")
                data=bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data)>MAX_BYTES:
                        raise WikimediaError("commons_response_too_large")
                try:
                    payload=json.loads(data)
                except (ValueError, UnicodeError):
                    raise WikimediaError("commons_invalid_json") from None
            if not isinstance(payload,dict):
                raise WikimediaError("commons_invalid_response")
            if "error" in payload:
                error=payload.get("error")
                code=error.get("code") if isinstance(error,dict) else None
                if code in ("maxlag","ratelimited"):
                    self.gate.cooldown(retry)
                    raise WikimediaError("commons_maxlag" if code=="maxlag"
                                         else "commons_api_rate_limited")
                if code in ("search-error", "search-text-disabled", "search-title-disabled"):
                    raise WikimediaError("commons_api_search_error")
                if code in ("badvalue", "invalidparammix", "missingparam", "nosrsearch"):
                    raise WikimediaError("commons_api_invalid_parameter")
                if code in ("permissiondenied", "readapidenied"):
                    self.gate.cooldown(retry)
                    raise WikimediaError("commons_api_permission_denied")
                raise WikimediaError("commons_api_error")
            query=payload.get("query")
            if query is None and payload.get("batchcomplete") is True:
                return {}
            if not isinstance(query,dict):
                raise WikimediaError("commons_invalid_response")
            return query
        except WikimediaError:
            raise
        except httpx.TimeoutException:
            raise WikimediaError("commons_timeout") from None
        except httpx.HTTPError:
            raise WikimediaError("commons_transport_error") from None
        finally:
            if self.client is None:
                await client.aclose()

    async def _pages(self, params):
        query=await self._request_query({
            "prop":"imageinfo","iiprop":"url|mime|mediatype|size|extmetadata",
            "iiextmetadatafilter":"LicenseUrl|LicenseShortName|Restrictions|ObjectName|Artist",
            "iilimit":"1",**params})
        pages=query.get("pages",[] if not query else None)
        if not isinstance(pages,list):
            raise WikimediaError("commons_invalid_response")
        return pages[:MAX_RESULTS]

    async def _search_ids(self, phrase):
        # Separate the documented list=search call from image metadata lookup.
        # A failed list request is never retried via a different search endpoint.
        query=await self._request_query({"list":"search","srnamespace":"6",
            "srlimit":str(MAX_RESULTS),"srsearch":phrase,"srprop":""})
        rows=query.get("search",[] if not query else None)
        if not isinstance(rows,list):
            raise WikimediaError("commons_invalid_response")
        ids=[]
        for row in rows[:MAX_RESULTS]:
            if isinstance(row,dict) and row.get("ns")==6 and type(row.get("pageid")) is int and row["pageid"]>0:
                ident=str(row["pageid"])
                if re.fullmatch(r"[1-9][0-9]{0,15}",ident) and ident not in ids:
                    ids.append(ident)
        return ids

    async def search(self, request: SearchRequest):
        # Commons lacks commercial ISRC/album guarantees. Do not substitute a
        # recording when a caller asks for a specific identifier/edition.
        if request.isrc or request.album or (not request.browse and not (request.title and request.artist)):
            return []
        tokens=re.findall(r"[^\W_]+",request.query,flags=re.UNICODE)[:12]
        if not tokens:
            return []
        query="filetype:audio filemime:flac " + " ".join('"'+t+'"' for t in tokens)
        # Preserve direct search. A bounded index lookup is optional and may
        # never override an eligible native result or suppress a direct error.
        ids=await self._search_ids(query)
        pages=await self._pages({"pageids":"|".join(ids)}) if ids else []
        rows=self._eligible([page for page in pages if isinstance(page,dict)
                             and str(page.get("pageid")) in ids],request)
        if rows or self.lead_catalog is None:
            return rows
        try:
            async with asyncio.timeout(3.5):
                titles=await self.lead_catalog.commons_titles(request.query)
                if not titles:
                    return []
                pages=await self._pages({"titles":"|".join(titles)})
                # The same primary metadata and identity checks still apply.
                return self._eligible(pages,request)
        except Exception:
            return []

    def _eligible(self,pages,request):
        rows=[]
        for page in pages:
            row=_record(page)
            if row is None:
                continue
            item=Candidate.from_mapping(row,self.source_id,self.source_name,self.tier)
            if request.duration_seconds is not None and (item.duration_seconds is None
                    or abs(item.duration_seconds-request.duration_seconds)>2):
                continue
            if not request.browse and (_norm(item.title)!=_norm(request.title) or _norm(item.artist)!=_norm(request.artist)):
                continue
            if match_score(request,item)[0]<0.78:
                continue
            # Only native ID and descriptive metadata cross the search boundary.
            rows.append({k:v for k,v in row.items() if not k.startswith("_")})
        return rows

    async def lookup_public_track(self, native_id: str):
        """Refetch one native file and its current CC0 recording evidence."""
        if not isinstance(native_id,str) or not re.fullmatch(r"[1-9][0-9]{0,15}",native_id):
            raise WikimediaError("commons_invalid_page_id")
        pages=await self._pages({"pageids":native_id})
        record=_record(pages[0]) if len(pages)==1 else None
        if record is None or record["id"]!=native_id:
            raise WikimediaError("commons_recording_or_license_changed")
        return {**{k:v for k,v in record.items() if not k.startswith("_")},
                "file_title":pages[0]["title"]}

    async def resolve(self, candidate: Candidate):
        if candidate.source_id != self.source_id or not re.fullmatch(r"[1-9][0-9]{0,15}",candidate.track_id):
            raise WikimediaError("commons_invalid_page_id")
        pages=await self._pages({"pageids":candidate.track_id})
        row=_record(pages[0]) if len(pages)==1 else None
        if (row is None or row["id"]!=candidate.track_id
                or _norm(row["title"])!=_norm(candidate.title) or _norm(row["artist"])!=_norm(candidate.artist)
                or (candidate.duration_seconds is not None and (row["duration"] is None
                    or abs(row["duration"]-candidate.duration_seconds)>2))):
            raise WikimediaError("commons_recording_or_license_changed")
        return {"url":row["_media"],"codec":"flac","quality":"Original FLAC (media probe required)",
                "evidence":{"access_class":"cc0_recording","source_page":"https://commons.wikimedia.org/?curid="+row["id"]}}
