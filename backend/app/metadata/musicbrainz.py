"""MusicBrainz metadata (opt-in; sends artist/title/ISRC text only, never audio).
Policy: <= 1 request/s, identifying User-Agent, responses cached on disk. Only unambiguous matches are applied,
only into empty fields, with per-field provenance. Manual values are never overwritten."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from app import __version__
from app.metadata.normalize import fold, norm_key

API = "https://musicbrainz.org/ws/2"
USER_AGENT = f"DJIDHunter/{__version__} ( https://github.com/nicodesy06/idfinder )"
CACHE_TTL_S = 30 * 86400


class MusicBrainzClient:
    def __init__(self, cache_dir: Path, transport: httpx.BaseTransport | None = None, min_interval_s: float = 1.1):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.min_interval_s = min_interval_s
        self._last = 0.0
        self._lock = threading.Lock()
        self.http = httpx.Client(base_url=API, headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                                 timeout=20, transport=transport)
        self.requests = 0

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any] | None:
        params = {**params, "fmt": "json"}
        key = hashlib.sha256(json.dumps([path, sorted(params.items())]).encode()).hexdigest()
        cf = self.cache_dir / f"{key}.json"
        if cf.exists() and time.time() - cf.stat().st_mtime < CACHE_TTL_S:
            return json.loads(cf.read_text())
        with self._lock:
            wait = self.min_interval_s - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            for attempt in range(3):
                self._last = time.monotonic()
                self.requests += 1
                r = self.http.get(path, params=params)
                if r.status_code == 503 or r.status_code == 429:  # rate limited: back off, never hammer
                    time.sleep(min(30, float(r.headers.get("Retry-After", 2 * (attempt + 1)))))
                    continue
                if r.status_code == 404:
                    return None
                r.raise_for_status()
                data = r.json()
                cf.write_text(json.dumps(data))
                return data
        return None

    def by_isrc(self, isrc: str) -> list[dict[str, Any]]:
        d = self._get(f"/isrc/{isrc}", {"inc": "artist-credits+releases+isrcs"})
        return (d or {}).get("recordings", [])

    def search(self, artist: str, title: str, limit: int = 5) -> list[dict[str, Any]]:
        q = f'recording:"{_esc(title)}" AND artist:"{_esc(artist)}"'
        d = self._get("/recording", {"query": q, "limit": limit})
        return (d or {}).get("recordings", [])

    def recording(self, mbid: str) -> dict[str, Any] | None:
        return self._get(f"/recording/{mbid}", {"inc": "artist-credits+releases+labels+isrcs+release-groups"})


def _esc(s: str) -> str:
    return "".join("\\" + c if c in '+-&|!(){}[]^"~*?:\\/' else c for c in s)


def _artist_credit(rec: dict[str, Any]) -> str:
    return "".join((c.get("name") or "") + (c.get("joinphrase") or "") for c in rec.get("artist-credit") or [])


def pick(candidates: list[dict[str, Any]], artist: str, title: str, version: str | None) -> dict[str, Any] | None:
    """Unambiguous match only: same normalized artist|title|version and a single such candidate."""
    want = norm_key(artist, title, version)
    good = []
    for c in candidates:
        ct = c.get("title") or ""
        cv = c.get("disambiguation") or None
        if norm_key(_artist_credit(c), ct, None) == want or norm_key(_artist_credit(c), ct, cv) == want:
            good.append(c)
    ids = {c["id"] for c in good}
    return good[0] if len(ids) == 1 else None


def extract_fields(rec: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"mbid": rec.get("id")}
    if rec.get("length"):
        out["duration_ms"] = int(rec["length"])
    isrcs = rec.get("isrcs") or []
    if len(isrcs) == 1:
        out["isrc"] = isrcs[0]
    rels = sorted(rec.get("releases") or [], key=lambda r: r.get("date") or "9999")
    if rels:
        r0 = rels[0]
        if (r0.get("date") or "")[:4].isdigit():
            out["year"] = int(r0["date"][:4])
        labels = [li.get("label", {}).get("name") for li in r0.get("label-info") or [] if li.get("label")]
        if labels:
            out["label"] = labels[0]
        cats = [li.get("catalog-number") for li in r0.get("label-info") or [] if li.get("catalog-number")]
        if cats:
            out["catalog_number"] = cats[0]
        out["release_title"] = r0.get("title")
    return out


def enrich(client: MusicBrainzClient, artist: str, title: str, version: str | None, isrc: str | None
           ) -> dict[str, Any] | None:
    cands: list[dict[str, Any]] = []
    if isrc:
        cands = client.by_isrc(isrc)
        if len({c["id"] for c in cands}) == 1:
            full = client.recording(cands[0]["id"]) or cands[0]
            return extract_fields(full)
    cands = client.search(artist, title)
    hit = pick(cands, artist, title, version)
    if hit is None:
        return None
    full = client.recording(hit["id"]) or hit
    return extract_fields(full)


__all__ = ["MusicBrainzClient", "enrich", "pick", "extract_fields", "fold"]
