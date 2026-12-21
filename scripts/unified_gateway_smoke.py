"""Check deployed opt-in unified route and actual catalog revision; never print URLs."""
import asyncio
import json
import re
from urllib.parse import urlsplit
from scripts.discovery_expansion_smoke import expected_identity
import httpx

BASE="https://myaudiosources-rechord.onrender.com"

async def main():
    async with httpx.AsyncClient(timeout=httpx.Timeout(85,connect=15),follow_redirects=False) as client:
        for _ in range(15):
            try:
                r=await client.get(BASE+"/unified/manifest.json")
                r.raise_for_status()
                catalog=await client.get(BASE+"/discovery/catalog/status")
                catalog.raise_for_status()
                receipt=catalog.json()
                if (r.json().get("id")=="org.myaudiosources.unified" and r.json().get("version")=="0.2.1" and receipt.get("state")=="ready"
                        and receipt.get("revision",0)>=2 and receipt.get("record_count",0)>=1):
                    print(json.dumps({"manifest":"ok","catalogRevision":receipt["revision"],"catalogRecords":receipt["record_count"]}),flush=True)
                    break
            except Exception:
                pass
            await asyncio.sleep(10)
        else:
            print(json.dumps({"state":"deployment_or_catalog_not_ready"}),flush=True)
            return 1
        try:
            response=await client.get(BASE+"/unified/search",params={
                "q":"Goldberg Variations BWV 988 01 Aria","quality":"LOSSLESS"})
            response.raise_for_status()
            rows=response.json().get("tracks",[])
            first=next((row for row in rows if row.get("sourceTier")=="discovery" and row.get("audioQuality")=="LOSSLESS"),None)
            if not first or not re.fullmatch("[a-f0-9]{32}",first.get("id","")):
                print(json.dumps({"state":"no_qualified_discovery_result"}),flush=True)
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
                return 1
            # One bounded commercial-catalog query, not a guarantee of access.
            # The existing provider order and account limits still apply.
            try:
                fallback = await client.get(BASE+"/unified/search",params={"q":"Yellow Coldplay","quality":"LOSSLESS"})
                rows = fallback.json().get("tracks",[]) if fallback.is_success else []
                if not isinstance(rows,list):
                    raise ValueError("bad tracks shape")
                correct = [row for row in rows if isinstance(row,dict) and expected_identity("yellow coldplay",row)]
                print(json.dumps({"commercialQuery":"Yellow Coldplay","http":fallback.status_code,
                    "resultCount":len(rows),"exactTitleArtistCount":len(correct),
                    "sourceTiers":sorted({row.get("sourceTier","unknown") for row in correct})}),flush=True)
                if len(correct)!=len(rows):
                    return 1
                candidate=next((row for row in correct if row.get("sourceTier")=="known_provider"),None)
                if candidate and re.fullmatch("[a-f0-9]{32}",candidate.get("id","")):
                    resolved=await client.get(BASE+"/unified/stream/"+candidate["id"],params={"quality":"LOSSLESS"})
                    media=resolved.json() if resolved.is_success else {}
                    evidence=media.get("mediaVerification",{})
                    print(json.dumps({"knownResolutionHttp":resolved.status_code,"sourceTier":media.get("sourceTier"),
                                      "qualityEvidence":media.get("qualityEvidence"),"mediaStatus":evidence.get("status"),
                                      "audioQuality":media.get("audioQuality")}),flush=True)
                    if resolved.is_success and (media.get("sourceTier")!="known_provider" or media.get("audioQuality")=="LOSSY"):
                        return 1
            except (httpx.HTTPError,ValueError):
                print(json.dumps({"commercialQuery":"Yellow Coldplay","state":"unavailable"}),flush=True)
            return 0
        except Exception as exc:
            print(json.dumps({"state":"unavailable","errorType":type(exc).__name__}),flush=True)
            return 1

if __name__=="__main__":
    raise SystemExit(asyncio.run(main()))
