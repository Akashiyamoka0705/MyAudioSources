"""Fixed, non-musical FLAC silence used solely for controlled qualification."""
import base64
import hashlib

from fastapi import APIRouter, HTTPException, Request, Response

SCOPE = "myaudiosources-silence-flac-v1"
SHA256 = "01df1a4d3fab4c5dd85975556424e0c3f086043878bf7c58c7613e052bea37b1"
SIZE = 608
PREFIX = (0, 128)
SEEK = (256, 64)
# Four seconds of generated stereo silence; no third-party recordings.
DATA = base64.b64decode(
    "ZkxhQwAAACISABIAAAAOAAAQCsRC8AACsRASNN1X8693ddV0k7VNWbzrhAAADgYAAABmZm1wZWcAAAAA//hZGABrAAAAAAAAEIr/+FkYAWwAAAAAAACH///4WRgCZQAAAAAAAL5l//hZGANiAAAAAAAAKRD/+FkYBHcAAAAAAADNUf/4WRgFcAAAAAAAAFok//hZGAZ5AAAAAAAAY77/+FkYB34AAAAAAAD0y//4WRgIUwAAAAAAACs5//hZGAlUAAAAAAAAvEz/+FkYCl0AAAAAAACF1v/4WRgLWgAAAAAAABKj//hZGAxPAAAAAAAA9uL/+FkYDUgAAAAAAABhl//4WRgOQQAAAAAAAFgN//hZGA9GAAAAAAAAz3j/+FkYEBsAAAAAAABn7P/4WRgRHAAAAAAAAPCZ//hZGBIVAAAAAAAAyQP/+FkYExIAAAAAAABedv/4WRgUBwAAAAAAALo3//hZGBUAAAAAAAAALUL/+FkYFgkAAAAAAAAU2P/4WRgXDgAAAAAAAIOt//hZGBgjAAAAAAAAXF//+FkYGSQAAAAAAADLKv/4WRgaLQAAAAAAAPKw//hZGBsqAAAAAAAAZcX/+FkYHD8AAAAAAACBhP/4WRgdOAAAAAAAABbx//hZGB4xAAAAAAAAL2v/+FkYHzYAAAAAAAC4Hv/4WRggiwAAAAAAAP5G//hZGCGMAAAAAAAAaTP/+FkYIoUAAAAAAABQqf/4WRgjggAAAAAAAMfc//hZGCSXAAAAAAAAI53/+FkYJZAAAAAAAAC06P/4eRgmBQ9UAAAAAAAA/T4="
)
METADATA = {"scope": SCOPE, "size": SIZE, "sha256": SHA256,
            "sampleRate": 44100, "bitDepth": 16, "channels": 2, "durationSeconds": 4}
router = APIRouter()


def validate_fixture():
    if len(DATA) != SIZE or hashlib.sha256(DATA).hexdigest() != SHA256:
        raise HTTPException(503, detail="controlled_fixture_integrity_failed")


@router.get("/qualification/control")
async def control_metadata(request: Request):
    if request.query_params:
        raise HTTPException(400, detail="Fixture does not accept query parameters")
    validate_fixture()
    return METADATA


@router.get("/qualification/control/media")
async def control_media(request: Request):
    if request.query_params:
        raise HTTPException(400, detail="Fixture does not accept query parameters")
    validate_fixture()
    for start, length in (PREFIX, SEEK):
        end = start + length - 1
        if request.headers.getlist("range") == [f"bytes={start}-{end}"]:
            return Response(DATA[start:end + 1], status_code=206, media_type="audio/flac",
                            headers={"Content-Range": f"bytes {start}-{end}/{SIZE}",
                                     "Accept-Ranges": "bytes", "Cache-Control": "no-store"})
    # No full-file, arbitrary, multi-range or unbounded response.
    return Response(status_code=416, headers={"Content-Range": f"bytes */{SIZE}"})
