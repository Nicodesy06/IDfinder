"""Store links. Only provider-verified URLs are 'direct'; everything built here is an explicit SEARCH link."""

from __future__ import annotations

from urllib.parse import quote_plus

SEARCH = {
    "beatport": "https://www.beatport.com/search?q={q}",
    "traxsource": "https://www.traxsource.com/search?term={q}",
    "bandcamp": "https://bandcamp.com/search?q={q}",
    "soundcloud": "https://soundcloud.com/search?q={q}",
    "youtube": "https://www.youtube.com/results?search_query={q}",
    "spotify": "https://open.spotify.com/search/{q}",
    "apple_music": "https://music.apple.com/search?term={q}",
    "deezer": "https://www.deezer.com/search/{q}",
    "discogs": "https://www.discogs.com/search/?q={q}&type=all",
    "musicbrainz": "https://musicbrainz.org/search?query={q}&type=recording",
}


def search_links(artist: str, title: str, version: str | None = None) -> dict[str, dict[str, str]]:
    q = quote_plus(" ".join(x for x in (artist, title, version or "") if x).strip())
    return {k: {"url": v.format(q=q), "type": "search"} for k, v in SEARCH.items()}


def all_links(artist: str, title: str, version: str | None, verified: dict[str, str] | None,
              mbid: str | None = None) -> dict[str, dict[str, str]]:
    out = search_links(artist, title, version)
    if mbid:
        out["musicbrainz"] = {"url": f"https://musicbrainz.org/recording/{mbid}", "type": "verified"}
    for k, url in (verified or {}).items():
        out[k] = {"url": url, "type": "verified"}
    return out
