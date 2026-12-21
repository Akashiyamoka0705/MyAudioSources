"""Live read-only checks; commercial metadata is not evidence of full playback."""
import json
import time
import re
import unicodedata

import httpx

BASE = "https://myaudiosources-rechord.onrender.com/discovery"
QUERIES = ("still into you paramore", "paramore", "like jennie", "yellow coldplay", "brand new eyes")


def norm(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", str(value or "")).casefold()))


def expected_identity(query, row):
    title, artist, album = (norm(row.get(k)) for k in ("title", "artist", "album"))
    return {
        "still into you paramore": title == "still into you" and artist == "paramore",
        "paramore": artist == "paramore",
        "like jennie": title == "like jennie" and artist == "jennie",
        "yellow coldplay": title == "yellow" and artist == "coldplay",
        "brand new eyes": album == "brand new eyes" and artist == "paramore",
    }[query]


def main():
    with httpx.Client(timeout=40,follow_redirects=False) as client:
        for attempt in range(18):
            try:
                result = client.get(BASE+"/manifest.json")
                if result.is_success and result.json().get("version") == "0.4.1":
                    break
            except (ValueError,httpx.HTTPError):
                pass
            time.sleep(10)
        else:
            print("Discovery deployment not yet verified")
            return 1
        for query in QUERIES:
            summary = {"query":query}
            for name,path in (("metadata","/metadata/search"),("playable","/search")):
                try:
                    response=client.get(BASE+path,params={"q":query})
                    summary[name+"_http"]=response.status_code
                    if response.is_success:
                        payload=response.json()
                        rows=payload.get("results" if name=="metadata" else "tracks")
                        if not isinstance(rows,list):
                            raise ValueError("invalid shape")
                        if name=="metadata":
                            if any(row.get("playable") is not False or not row.get("metadataOnly") for row in rows):
                                raise ValueError("metadata classified as playable")
                            summary["metadata_sources"]=payload.get("sources")
                            diagnostics=payload.get("sourceDiagnostics")
                            if isinstance(diagnostics, dict):
                                allowed = {"timeout", "cooldown", "shared_rate_limiter_unavailable",
                                           "configuration_error", "transport_error", "upstream_throttled_or_unavailable",
                                           "upstream_http_error", "invalid_or_unavailable_metadata", "unexpected_error"}
                                summary["metadata_diagnostics"] = {
                                    key: {"status": value.get("status"), "reason": value.get("reason")
                                          if isinstance(value.get("reason"), str) and value.get("reason") in allowed else None}
                                    for key, value in diagnostics.items()
                                    if key in ("itunes", "musicbrainz") and isinstance(value, dict)
                                    and value.get("status") in ("available", "unavailable")
                                }
                        summary[name+"_count"]=len(rows)
                        summary[name+"_expected_identity_count"]=sum(expected_identity(query, row) for row in rows if isinstance(row, dict))
                        summary[name+"_other_identity_count"]=len(rows)-summary[name+"_expected_identity_count"]
                        if name == "playable":
                            summary["identity_labels"] = [{"title":str(row.get("title",""))[:120], "artist":str(row.get("artist",""))[:120]} for row in rows[:5] if isinstance(row,dict)]
                            summary["reported_qualities"] = sorted({str(row.get("audioQuality","unknown"))[:20]
                                                                     for row in rows})
                    elif name == "playable" and response.status_code == 503:
                        detail = response.json().get("detail", {})
                        if isinstance(detail, dict):
                            summary["pipeline_status"] = detail.get("pipelineStatus")
                            for stage in ("catalogSearch","streamResolution","mediaInspection","transportVerification"):
                                value=detail.get(stage,{})
                                if isinstance(value,dict):
                                    summary[stage] = {"status":value.get("status"),"failedCount":value.get("failedCount")}
                except (ValueError,httpx.HTTPError) as exc:
                    summary[name+"_error"]=type(exc).__name__
            print(json.dumps(summary),flush=True)
    # Availability and zero results are reported separately; an absent licensed
    # stream is not a route deployment failure.
    return 0


if __name__=="__main__":
    raise SystemExit(main())

