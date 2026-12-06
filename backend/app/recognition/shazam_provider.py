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
CONNECT_TIMEOUT_S = 8.0
READ_TIMEOUT_S = 15.0
MAX_CONSECUTIVE_FAILURES = 3  # then pause the scan instead of burning time on an unreachable service
UNREACHABLE_PAUSE_S = 300


def _make_client() -> Any:
    """ShazamIO client with explicit network limits: one attempt per request (we retry/back off ourselves),
    connect/read timeouts instead of aiohttp's 5-minute default."""
    import aiohttp
    from aiohttp_retry import ExponentialRetry, RetryClient
    from shazamio import HTTPClient, Shazam  # type: ignore[import-not-found]

    class _LimitedHTTPClient(HTTPClient):
        def _ensure_client(self):  # noqa: ANN202 - mirrors the library hook
            loop = asyncio.get_running_loop()
            if self._retry_client is None or (self._loop is not loop and not self._closed):
                self._retry_client = RetryClient(
                    retry_options=self.retry_options, raise_for_status=False, trace_configs=[self.trace_config],
                    timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_S, connect=CONNECT_TIMEOUT_S,
                                                  sock_read=READ_TIMEOUT_S))
                self._loop = loop
            return self._retry_client

    return Shazam(http_client=_LimitedHTTPClient(retry_options=ExponentialRetry(attempts=1)))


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
                self._client = _make_client()
        return self._client

    async def _reset_client(self) -> None:
        """Drop pooled connections: a silently dead keep-alive socket (laptop sleep, Wi-Fi change)
        would otherwise make every following request hang until the timeout."""
        c, self._client = self._client, None
        if c is not None and hasattr(c, "http_client") and hasattr(c.http_client, "close"):
            try:
                await c.http_client.close()
            except Exception:  # noqa: BLE001 - best effort
                pass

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
                return await self._failure(f"no answer within {REQUEST_TIMEOUT_S:.0f} s (timeout)")
            except Exception as e:
                msg = f"{e.__class__.__name__}: {e}"
                if "429" in msg or "rate" in msg.lower():
                    self._failures = 0
                    return RecognitionResult(Status.RATE_LIMITED, "shazam", error=msg[:300], retry_after_s=60)
                return await self._failure(msg)
        self._failures = 0
        return parse_shazam_response(data)

    async def _failure(self, msg: str) -> RecognitionResult:
        await self._reset_client()
        self._failures = getattr(self, "_failures", 0) + 1
        if self._failures >= MAX_CONSECUTIVE_FAILURES:
            self._failures = 0
            # not a quota bypass: we stop asking and resume later (job shows when)
            return RecognitionResult(Status.RATE_LIMITED, "shazam", retry_after_s=UNREACHABLE_PAUSE_S,
                                     error=f"Shazam not answering ({MAX_CONSECUTIVE_FAILURES} failures in a row: "
                                           f"{msg[:200]}); paused {UNREACHABLE_PAUSE_S // 60} min")
        return RecognitionResult(Status.TRANSIENT_ERROR, "shazam", error=msg[:300])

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


SHAZAM_HOST = "amp.shazam.com"


async def connection_test() -> dict[str, Any]:
    """Step-by-step check (DNS, TLS, real request with a synthetic tone) to see where a slow/blocked
    connection stalls. Sends no user audio."""
    import socket
    import ssl

    import numpy as np

    steps: list[dict[str, Any]] = []

    async def step(name: str, coro_fn):  # noqa: ANN001
        t0 = time.monotonic()
        try:
            detail = await coro_fn()
            steps.append({"step": name, "ok": True, "ms": int((time.monotonic() - t0) * 1000), "detail": detail})
            return True
        except Exception as e:  # noqa: BLE001
            steps.append({"step": name, "ok": False, "ms": int((time.monotonic() - t0) * 1000),
                          "detail": f"{e.__class__.__name__}: {e}"[:300]})
            return False

    loop = asyncio.get_running_loop()

    async def dns():
        infos = await asyncio.wait_for(loop.getaddrinfo(SHAZAM_HOST, 443, type=socket.SOCK_STREAM), 10)
        return ", ".join(sorted({i[4][0] for i in infos})[:4])

    async def tls():
        ctx = ssl.create_default_context()
        _r, w = await asyncio.wait_for(asyncio.open_connection(SHAZAM_HOST, 443, ssl=ctx), CONNECT_TIMEOUT_S + 5)
        ver = w.get_extra_info("ssl_object").version()
        w.close()
        return ver

    async def request():
        sr = 16000
        t = np.arange(sr * 12) / sr
        tone = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        client = _make_client()
        try:
            data = await asyncio.wait_for(client.recognize(encode_wav_bytes(tone, sr)), REQUEST_TIMEOUT_S)
        finally:
            await client.http_client.close()
        res = parse_shazam_response(data)
        return f"service answered ({res.status.value.lower()}, expected for a test tone)"

    if await step("dns", dns) and await step("tls", tls):
        await step("request", request)
    return {"ok": all(x["ok"] for x in steps) and len(steps) == 3, "steps": steps}
