"""Conservative bounded ISO BMFF initialization inspection; no media decoding."""
from __future__ import annotations

MAX_BYTES=65536
MAX_BOXES=128

class BoxError(ValueError):
    pass


def boxes(data):
    if len(data)>MAX_BYTES: raise BoxError("too_large")
    result=[]
    off=0
    while off<len(data):
        if len(result)>=MAX_BOXES or len(data)-off<8: raise BoxError("invalid_box_header")
        size=int.from_bytes(data[off:off+4],"big")
        kind=data[off+4:off+8]
        header=8
        if size==1:
            if len(data)-off<16: raise BoxError("invalid_extended_size")
            size=int.from_bytes(data[off+8:off+16],"big")
            header=16
        if size<header or size>len(data)-off: raise BoxError("invalid_box_length")
        result.append((kind,data[off+header:off+size]))
        off+=size
    return result


def one(data, kind):
    matches=[v for k,v in boxes(data) if k==kind]
    if len(matches)!=1: raise BoxError("ambiguous_box")
    return matches[0]


def inspect_mp4_audio_init(data):
    """Recognize only one clear audio sample entry with a valid codec config.

    A sample entry confirms header-level codec information, not the codec of
    every media sample, source provenance, DRM status, or Atmos JOC decoding.
    """
    try:
        top=boxes(data)
        if any(k==b"pssh" for k,_ in top): return {}
        moov=one(data,b"moov")
        if any(k==b"pssh" for k,_ in boxes(moov)): return {}
        audio=[]
        for kind,track in boxes(moov):
            if kind!=b"trak": continue
            mdia=one(track,b"mdia")
            hdlr=one(mdia,b"hdlr")
            if len(hdlr)<12: return {}
            if hdlr[8:12]==b"soun": audio.append(mdia)
        if len(audio)!=1: return {}
        stsd=one(one(one(audio[0],b"minf"),b"stbl"),b"stsd")
        if len(stsd)<8 or stsd[:4]!=bytes(4) or int.from_bytes(stsd[4:8],"big")!=1: return {}
        entries=boxes(stsd[8:])
        if len(entries)!=1: return {}
        kind,entry=entries[0]
        if kind not in (b"fLaC",b"ec-3") or len(entry)<28 or entry[8:10]!=bytes(2):
            return {}
        child=boxes(entry[28:])
        if any(k in (b"sinf",b"pssh",b"schm") for k,_ in child): return {}
        if kind==b"ec-3":
            config=one(entry[28:],b"dec3")
            if len(config)<5: return {}
            return {"codec":"eac3","quality":"LOSSY","evidence":"mp4_ec3_sample_entry"}
        config=one(entry[28:],b"dfLa")
        # FullBox flags followed by a FLAC STREAMINFO metadata block.
        if len(config)<42 or config[:4]!=bytes(4) or config[4]&0x7f or int.from_bytes(config[5:8],"big")!=34:
            return {}
        packed=int.from_bytes(config[18:26],"big")
        rate=(packed>>44)&0xfffff
        depth=((packed>>36)&31)+1
        channels=((packed>>41)&7)+1
        if not 1<=rate<=655350 or not 4<=depth<=32: return {}
        return {"codec":"flac","quality":"LOSSLESS","sample_rate":rate,"bit_depth":depth,
                "channels":channels,"evidence":"mp4_flac_streaminfo"}
    except (BoxError,ValueError,TypeError):
        return {}


def has_fragment_prefix(data):
    """Recognize bounded moof followed by mdat header (body may be partial)."""
    off=0
    found=False
    for _ in range(MAX_BOXES):
        if off+8>len(data): return False
        size=int.from_bytes(data[off:off+4],"big")
        kind=data[off+4:off+8]
        header=8
        if size==1:
            if off+16>len(data): return False
            size=int.from_bytes(data[off+8:off+16],"big");header=16
        if kind==b"mdat": return found and size>=header and off+header<len(data)
        if size<header or off+size>len(data): return False
        if kind==b"moof":
            try:
                found=any(k==b"traf" for k,_ in boxes(data[off+header:off+size]))
            except BoxError: return False
        off+=size
    return False
