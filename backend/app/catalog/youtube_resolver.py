"""Score YouTube search results against a recording. Penalises covers, tutorials, full mixes, wrong versions,
nightcore/sped-up/slowed unless requested. Returns exact / likely / alternative / missing; never invents IDs."""

from __future__ import annotations

import re
from typing import Any

from app.metadata.normalize import fold

BAD = ("cover", "tutorial", "lesson", "karaoke", "nightcore", "sped up", "speed up", "slowed", "reverb", "8d audio",
       "full album", "live set", "dj set", "boiler room", "mix 20", "megamix", "mashup", "reaction", "how to make",
       "remake", "instrumental", "1 hour", "10 hours", "loop")
VERSION_WORDS = ("extended", "radio edit", "dub", "remix", "edit", "rework", "bootleg", "vip", "remaster")


def iso_duration_s(d: str | None) -> int | None:
    if not d:
        return None
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d)
    if not m:
        return None
    dd, h, mi, s = (int(x or 0) for x in m.groups())
    return dd * 86400 + h * 3600 + mi * 60 + s


def score(cand: dict[str, Any], artist: str, title: str, version: str | None, duration_ms: int | None
          ) -> tuple[float, list[str]]:
    sn = cand.get("snippet", {})
    vt = fold(sn.get("title"))
    ch = fold(sn.get("channelTitle"))
    t, v = fold(title), fold(version)
    why = []
    s = 0.0
    a_main = fold(re.split(r",|&| x | and | feat", artist or "", flags=re.I)[0])
    if t and t in vt:
        s += 45
        why.append("title")
    elif t and all(w in vt for w in t.split()):
        s += 30
        why.append("title words")
    if a_main and (a_main in vt or a_main in ch):
        s += 30
        why.append("artist")
    if ch.endswith(" topic") or "vevo" in ch:
        s += 10
        why.append("official channel")
    for b in BAD:
        if b in vt and b not in t and b not in v:
            s -= 40
            why.append(f"penalty:{b}")
    if v and v not in ("original mix", "original"):
        if v in vt:
            s += 10
            why.append("version")
        else:
            s -= 15
            why.append("version not in title")
    else:
        for w in VERSION_WORDS:
            if w in vt and w not in t:
                s -= 15
                why.append(f"other version:{w}")
                break
    dur = iso_duration_s((cand.get("contentDetails") or {}).get("duration"))
    if dur is not None:
        if dur > 20 * 60:
            s -= 60
            why.append("too long (mix?)")
        elif duration_ms:
            diff = abs(dur - duration_ms / 1000)
            if diff <= 8:
                s += 15
                why.append("duration match")
            elif diff > 45:
                s -= 15
                why.append("duration mismatch")
    return s, why


def classify(best: float, second: float) -> str:
    if best >= 85 and best - second >= 10:
        return "exact"
    if best >= 65:
        return "likely"
    if best >= 40:
        return "alternative"
    return "missing"
