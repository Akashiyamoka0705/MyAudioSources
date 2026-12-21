"""Check deployed opt-in unified route and actual catalog revision; never print URLs."""
import argparse
import asyncio
import os
import time
import json
import re
from urllib.parse import urlsplit
from scripts.discovery_expansion_smoke import expected_identity
import httpx

BASE="https://myaudiosources-rechord.onrender.com"

def safe_https(value):
    try:
        url = urlsplit(value or "")
        return url.scheme == "https" and bool(url.hostname) and not url.username and not url.password
    except (ValueError, TypeError, AttributeError):
        return False


def readiness_exit_code(state, strict=False):
    return int(state == "identity_or_contract_failed" or (strict and state != "server_qualified"))


def emit_readiness(state):
    print(json.dumps({"serverReadiness": state, "deviceQualification": "not_tested",
                      "productionActivation": "not_authorized_by_smoke"}), flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as output:
            output.write("### Unified release readiness\n"
                         f"- Server readiness: **{state}**\n"
                         "- Real ReChord playback and seeking: **not tested by this workflow**\n"
                         "- Root production activation: **not authorized by this workflow**\n")


async def check_fallback(client, *, repeat=False):
    """Check one exact known-provider result without logging credentials or URLs."""
    try:
        started = time.monotonic()
        search = await client.get(BASE+"/unified/search", params={
            "q": "Yellow Coldplay", "quality": "LOSSLESS"})
        print(json.dumps({"fallbackSearchSeconds":round(time.monotonic()-started,3)}),flush=True)
        if not search.is_success:
            print(json.dumps({"commercialQuery": "Yellow Coldplay", "http": search.status_code}), flush=True)
            return "fallback_unavailable"
        payload = search.json()
        rows = payload.get("tracks") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            return "identity_or_contract_failed"
        correct = [row for row in rows if isinstance(row, dict)
                   and expected_identity("yellow coldplay", row)]
        print(json.dumps({"commercialQuery": "Yellow Coldplay", "http": search.status_code,
                          "resultCount": len(rows), "exactTitleArtistCount": len(correct)}), flush=True)
        if len(correct) != len(rows):
            return "identity_or_contract_failed"
        candidate = next((row for row in correct if row.get("sourceTier") == "known_provider"), None)
        if not candidate:
            return "fallback_not_exercised"
        token = candidate.get("id")
        if not isinstance(token, str) or not re.fullmatch("[a-f0-9]{32}", token):
            return "identity_or_contract_failed"
        resolved = await client.get(BASE+"/unified/stream/"+token, params={"quality": "LOSSLESS"})
        print(json.dumps({"knownResolutionHttp": resolved.status_code}), flush=True)
        if not resolved.is_success:
            return "fallback_unavailable"
        media = resolved.json()
        if not isinstance(media, dict):
            return "identity_or_contract_failed"
        evidence = media.get("mediaVerification")
        if (not safe_https(media.get("url")) or media.get("sourceTier") != "known_provider"
                or media.get("audioQuality") == "LOSSY"):
            return "identity_or_contract_failed"
        if (media.get("qualityEvidence") != "media_header"
                or not isinstance(evidence, dict) or evidence.get("status") != "header_verified"
                or media.get("audioQuality") != "LOSSLESS"):
            return "fallback_media_unverified"
        if repeat and candidate.get("source") in {"serein.primary", "serein.alternate"}:
            # One repeat with the same request, not evidence of a cold cache
            # on a shared deployment. No second media request.
            started=time.monotonic()
            again=await client.get(BASE+"/unified/search",params={"q":"Yellow Coldplay","quality":"LOSSLESS"})
            repeated=again.json().get("tracks",[]) if again.is_success else []
            if not isinstance(repeated,list):
                return "identity_or_contract_failed"
            matched=sum(isinstance(row,dict) and expected_identity("yellow coldplay",row) for row in repeated)
            print(json.dumps({"repeatSearchSeconds":round(time.monotonic()-started,3),
                              "repeatHttp":again.status_code,"repeatResultCount":len(repeated),
                              "repeatExactCount":matched}),flush=True)
            if matched!=len(repeated):
                return "identity_or_contract_failed"
            if not repeated:
                return "fallback_unavailable"
        return "server_qualified"
    except httpx.HTTPError:
        return "fallback_unavailable"
    except (ValueError, TypeError, AttributeError):
        return "identity_or_contract_failed"


async def main(strict=False):
    async with httpx.AsyncClient(timeout=httpx.Timeout(85,connect=15),follow_redirects=False) as client:
        for _ in range(15):
            try:
                r=await client.get(BASE+"/unified/manifest.json")
                r.raise_for_status()
                catalog=await client.get(BASE+"/discovery/catalog/status")
                catalog.raise_for_status()
                receipt=catalog.json()
                if (r.json().get("id")=="org.myaudiosources.unified" and r.json().get("version")=="0.2.3" and receipt.get("state")=="ready"
                        and receipt.get("revision",0)>=2 and receipt.get("record_count",0)>=1):
                    print(json.dumps({"manifest":"ok","catalogRevision":receipt["revision"],"catalogRecords":receipt["record_count"]}),flush=True)
                    break
            except Exception:
                pass
            await asyncio.sleep(10)
        else:
            print(json.dumps({"state":"deployment_or_catalog_not_ready"}),flush=True)
            emit_readiness("deployment_or_catalog_not_ready")
            return 1
        try:
            started=time.monotonic()
            response=await client.get(BASE+"/unified/search",params={
                "q":"Goldberg Variations BWV 988 01 Aria","quality":"LOSSLESS"})
            print(json.dumps({"discoverySearchSeconds":round(time.monotonic()-started,3)}),flush=True)
            response.raise_for_status()
            rows=response.json().get("tracks",[])
            first=next((row for row in rows if row.get("sourceTier")=="discovery" and row.get("audioQuality")=="LOSSLESS"),None)
            if not first or not re.fullmatch("[a-f0-9]{32}",first.get("id","")):
                print(json.dumps({"state":"no_qualified_discovery_result"}),flush=True)
                emit_readiness("discovery_unqualified")
                return 1
            stream=await client.get(BASE+"/unified/stream/"+first["id"],params={"quality":"LOSSLESS"})
            stream.raise_for_status()
            data=stream.json()
            url=urlsplit(data.get("url",""))
            qualified=(url.scheme=="https" and bool(url.hostname) and not url.username and not url.password
                       and data.get("sourceTier")=="discovery" and data.get("audioQuality")=="LOSSLESS"
                       and data.get("rangeSupport")=="range_supported")
            print(json.dumps({"state":"verified" if qualified else "unqualified",
                              "sourceTier":data.get("sourceTier"),"audioQuality":data.get("audioQuality"),
                              "rangeSupport":data.get("rangeSupport"),"sampleRate":data.get("sampleRate"),
                              "bitDepth":data.get("bitDepth")}),flush=True)
            if not qualified:
                emit_readiness("discovery_unqualified")
                return 1
            state = await check_fallback(client, repeat=True)
            # Availability failures are not deployment incidents. A strict release
            # check fails closed; ordinary monitoring still fails on wrong identity.
            emit_readiness(state)
            return readiness_exit_code(state, strict)
        except Exception as exc:
            print(json.dumps({"state":"unavailable","errorType":type(exc).__name__}),flush=True)
            emit_readiness("discovery_unavailable")
            return 1

if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true", help="Require server-side fallback qualification; never proof of device playback")
    raise SystemExit(asyncio.run(main(parser.parse_args().strict)))
