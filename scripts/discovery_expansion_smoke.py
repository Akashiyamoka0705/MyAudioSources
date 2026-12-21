"""Live read-only checks; commercial metadata is not evidence of full playback."""
import json
import time

import httpx

BASE = "https://myaudiosources-rechord.onrender.com/discovery"
QUERIES = ("still into you paramore","paramore","like jennie")


def main():
    with httpx.Client(timeout=80,follow_redirects=False) as client:
        for attempt in range(18):
            try:
                result = client.get(BASE+"/manifest.json")
                if result.is_success and result.json().get("version") == "0.3.0":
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
                        summary[name+"_count"]=len(rows)
                        if name == "playable":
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

