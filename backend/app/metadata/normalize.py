"""Text normalisation for artist/title/version matching. Never merges different versions."""

from __future__ import annotations

import re
import unicodedata

VERSION_WORDS = (
    "original mix", "extended mix", "extended", "radio edit", "radio mix", "club mix", "dub mix", "dub",
    "remix", "edit", "rework", "re-work", "bootleg", "remaster", "remastered", "vip", "instrumental",
    "mix", "version", "refix", "flip",
)
_PAREN = re.compile(r"[\(\[]([^\)\]]+)[\)\]]")
_FEAT = re.compile(r"\s+(feat\.?|ft\.?|featuring)\s+", re.I)


def fold(s: str | None) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.casefold().replace("&", " and ")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def split_version(title: str) -> tuple[str, str | None]:
    """'Track (Extended Mix)' -> ('Track', 'Extended Mix'). Only bracketed version-like suffixes."""
    version = None
    base = title
    for m in reversed(list(_PAREN.finditer(title))):
        inner = m.group(1).strip()
        if any(w in inner.lower() for w in VERSION_WORDS):
            version = inner
            base = (title[: m.start()] + title[m.end():]).strip()
            break
    if version is None:
        m = re.search(r"\s+-\s+([^-]+(?:mix|edit|remix|dub|version|rework|bootleg))$", title, re.I)
        if m:
            version = m.group(1).strip()
            base = title[: m.start()].strip()
    return base, version


def norm_key(artist: str | None, title: str | None, version: str | None) -> str:
    a = fold(_FEAT.split(artist or "")[0])
    t = fold(title)
    v = fold(version)
    if v in ("original mix", "original"):
        v = ""
    return f"{a}|{t}|{v}"


def parse_artist_title(text: str) -> tuple[str | None, str]:
    """'Artist - Title (Version)' style strings (filenames, tracklists)."""
    s = text.strip()
    s = re.sub(r"^\d{1,3}[\s.\-_)]+", "", s)  # leading track numbers
    if " - " in s:
        a, t = s.split(" - ", 1)
        return a.strip() or None, t.strip()
    return None, s
