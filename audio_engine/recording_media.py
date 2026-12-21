"""Bounded compressed-audio header evidence, not full-file decoding."""
from __future__ import annotations

# ISO MPEG Layer III has 1152 samples/frame for MPEG-1 and 576 for MPEG-2/2.5.
MAX_SECONDS = 86400
AAC_RATES = (96000,88200,64000,48000,44100,32000,24000,22050,16000,12000,11025,8000,7350)


def mp3_duration_tag(data: bytes, offset: int, header: dict) -> dict:
    """Read duration only at the defined first-frame Xing/Info or VBRI offset."""
    if header["layer"] != 3:
        return {}
    end = min(len(data), offset + header["frame_length"])
    if end < offset + 4:
        return {}
    def field(pos, size=4):
        return int.from_bytes(data[pos:pos+size], "big") if pos+size <= end else None
    spf = 1152 if header["version_id"] == 3 else 576
    rate = header["sample_rate"]
    sideinfo = (17 if header["channels"] == 1 else 32) if header["version_id"] == 3 else (9 if header["channels"] == 1 else 17)
    # Account for a protected frame's CRC field.
    x = offset + 4 + (0 if data[offset+1] & 1 else 2) + sideinfo
    v = offset + 36
    records = []
    if x+8 <= end and data[x:x+4] in (b"Xing", b"Info"):
        flags = field(x+4)
        if flags is not None and flags & 1:
            count = field(x+8)
            declared_bytes = field(x+12) if flags & 2 else None
            if count and (not flags & 2 or declared_bytes):
                records.append((data[x:x+4].decode("ascii").lower(),count,declared_bytes))
    if v+18 <= end and data[v:v+4] == b"VBRI" and field(v+4,2) == 1:
        count, declared_bytes = field(v+14), field(v+10)
        if count and declared_bytes:
            records.append(("vbri",count,declared_bytes))
    if not records:
        return {}
    if len(records) > 1 and records[0][1:] != records[1][1:]:
        return {"mp3_duration_tag_conflict":True}
    kind, count, declared_bytes = records[0]
    seconds = count * spf / rate
    # A tag is not proof of a full file. Validate basic bounds and retain the
    # reported byte count for comparison against an HTTP object length.
    if count < 2 or not 0 < seconds <= MAX_SECONDS:
        return {}
    if declared_bytes is not None and declared_bytes < header["frame_length"]:
        return {}
    result = {"header_duration_seconds":round(seconds,6),
              "duration_evidence":"mp3_"+kind+"_frame_count",
              "mp3_tag_frame_count":count}
    if declared_bytes is not None:
        result["mp3_tag_bytes"] = declared_bytes
    return result


def _adts_frame(data, offset):
    if offset+7 > len(data):
        return None
    h=data[offset:offset+7]
    if h[0] != 255 or h[1] & 0xF6 != 0xF0:
        return None
    profile=(h[2]>>6)&3
    index=(h[2]>>2)&15
    config=((h[2]&1)<<2)|(h[3]>>6)
    size=((h[3]&3)<<11)|(h[4]<<3)|(h[5]>>5)
    header_size=7 if h[1]&1 else 9
    if index>=len(AAC_RATES) or config==0 or size<=header_size or offset+size>len(data):
        return None
    return (size,profile,index,config,(h[1]>>3)&1)


def inspect_adts(data: bytes) -> dict:
    """Require two complete consistent ADTS frames, no free-form sync scan."""
    first=_adts_frame(data,0)
    if not first:
        return {}
    second=_adts_frame(data,first[0])
    if not second or first[1:] != second[1:]:
        return {}
    _,profile,index,config,version=first
    return {"aac_adts_verified_headers":2,"aac_adts_sample_rate":AAC_RATES[index],
            "aac_adts_channel_configuration":config,"aac_adts_profile":profile+1,
            "aac_adts_mpeg_version":2 if version else 4}
