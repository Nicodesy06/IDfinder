"""ShazamIO adapter (EXPERIMENTAL, opt-in, disabled by default).

ShazamIO is MIT but queries an unofficial endpoint; no authorisation is guaranteed. It is only
enabled when the user explicitly opts in after reading PROVIDER_LIMITATIONS.md. Two Shazam
wrappers are the same catalog, never independent confirmations. Default window: 12 s.
"""

from __future__ import annotations

import asyncio
import random
import time
from typing import Any

from app.audio.ffmpeg import encode_wav_bytes
from app.recognition.base import Candidate, Capabilities, RecognitionResult, Sample, Status

SHAZAM_WINDOW_MS = 12_000
SHAZAM_SR = 16_000


REQUEST_TIMEOUT_S = 25.0


def parse_shazam_response(data: Any) -> RecognitionResult:
    """Robust parsing: tolerate missing track / matches / offset."""
    if not isinstance(data, dict):
        return RecognitionResult(Status.TRANSIENT_ERROR, "shazam", error="non-dict response")
    track = data.get("track")
    matches = data.get("matches") or []
    if not track or not isinstance(track, dict):
        return RecognitionResult(Status.NO_MATCH, "shazam")
    title = (track.get("title") or "").strip()
    artist = (track.get("subtitle") or "").strip()
    if not title:
        return RecognitionResult(Status.NO_MATCH, "shazam", error="match without title")
    offset_ms = None
    if matches and isinstance(matches[0], dict) and isinstance(matches[0].get("offset"), (int, float)):
        offset_ms = int(round(float(matches[0]["offset"]) * 1000))
    isrc = track.get("isrc")
    label = year = None
    for sec in track.get("sections") or []:
        for md in (sec or {}).get("metadata") or []:
            t = (md.get("title") or "").lower()
            if t == "label":
                label = md.get("text")
            elif t == "released":
                try:
                    year = int(str(md.get("text"))[:4])
                except ValueError:
                    year = None
    links: dict[str, str] = {}
    if track.get("url"):
        links["shazam"] = track["url"]
    art = (track.get("images") or {}).get("coverart")
    cand = Candidate(artist=artist or "Unknown Artist", title=title, external_ids={"shazam": str(track.get("key"))},
                     track_offset_ms=offset_ms, isrc=isrc, label=label, year=year, artwork_url=art, links=links,
                     strength="strong")
    return RecognitionResult(Status.MATCH, "shazam", [cand], provenance="shazamio (unofficial endpoint)")


class ShazamIOProvider:
    def __init__(self, min_interval_s: float = 6.0, client_factory: Any = None):
        self.min_interval_s = min_interval_s
        self._last = 0.0
        self._client_factory = client_factory
        self._client: Any = None
        self._lock = asyncio.Lock()

    @staticmethod
    def available() -> tuple[bool, str]:
        try:
            import shazamio  # noqa: F401
        except Exception as e:  # pragma: no cover - depends on optional install
            return False, f"shazamio not installed ({e.__class__.__name__})"
        return True, "installed"

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(name="shazam", version="shazamio-0.9", external=True, returns_offset=True,
                            sample_rate=SHAZAM_SR, preferred_window_ms=SHAZAM_WINDOW_MS, catalog="shazam",
                            experimental=True)

    async def _get_client(self) -> Any:
        if self._client is None:
            if self._client_factory is not None:
                self._client = self._client_factory()
            else:
                from shazamio import Shazam  # type: ignore[import-not-found]

                self._client = Shazam()
        return self._client

    async def recognize(self, sample: Sample, context: dict[str, Any] | None = None) -> RecognitionResult:
        async with self._lock:
            wait = self.min_interval_s - (time.monotonic() - self._last)
            if wait > 0:
                await asyncio.sleep(wait + random.uniform(0, 0.5))  # noqa: S311 - jitter only
            self._last = time.monotonic()
            try:
                client = await self._get_client()
                # hard per-request limit: aiohttp's default (5 min + internal retries) could stall a scan
                data = await asyncio.wait_for(client.recognize(encode_wav_bytes(sample.pcm, sample.sr)),
                                              timeout=REQUEST_TIMEOUT_S)
            except TimeoutError:
                return RecognitionResult(Status.TRANSIENT_ERROR, "shazam",
                                         error=f"no answer within {REQUEST_TIMEOUT_S:.0f} s (timeout)")
            except Exception as e:
                msg = str(e)
                if "429" in msg or "rate" in msg.lower():
                    return RecognitionResult(Status.RATE_LIMITED, "shazam", error=msg[:300], retry_after_s=60)
                return RecognitionResult(Status.TRANSIENT_ERROR, "shazam", error=msg[:300])
        return parse_shazam_response(data)

    async def health(self) -> dict[str, Any]:
        ok, why = self.available()
        return {"ok": ok, "detail": why, "experimental": True}

    async def close(self) -> None:
        c = self._client
        self._client = None
        if c is not None and hasattr(c, "close"):
            res = c.close()
            if asyncio.iscoroutine(res):
                await res
