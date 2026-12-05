"""Cross-set clustering of unknown regions using local landmark fingerprints.

Two unknown regions (possibly in different sets) are linked when a fingerprint of one aligns
strongly with the other (same strong thresholds as recognition). Linked regions are grouped with
union-find. A cluster is a hint that the same unidentified track was played more than once; it is
never an identification.
"""

from __future__ import annotations

import hashlib
import logging
import tempfile
from pathlib import Path

import numpy as np
from sqlalchemy import select

from app.audio.ffmpeg import FFmpegError, decode_pcm
from app.db.models import DJSet, UnknownRegion
from app.recognition.fingerprint import FRAME_MS, SR, LandmarkIndex, fingerprint_pcm

log = logging.getLogger(__name__)

MAX_SAMPLE_MS = 90_000  # fingerprint at most 90 s from the middle of each region
MIN_REGION_MS = 15_000
MIN_ALIGNED = 15
MIN_BANDS = 3
FP_VERSION = "1"
CHUNK_FRAMES = int(round(10_000 / FRAME_MS))  # 10 s chunks for known-audio subtraction
LIB_ALIGNED, LIB_BANDS = 8, 2  # a chunk matching the library this well is known audio (e.g. a crossfade edge)


def _sample_range(start: int, end: int) -> tuple[int, int]:
    dur = end - start
    if dur <= MAX_SAMPLE_MS:
        return start, dur
    mid = start + dur // 2
    return mid - MAX_SAMPLE_MS // 2, MAX_SAMPLE_MS


def _fingerprint(cache: Path, path: str, sha: str, start: int, dur: int) -> tuple[np.ndarray, np.ndarray]:
    key = hashlib.sha1(f"{FP_VERSION}:{sha}:{start}:{dur}".encode()).hexdigest()
    f = cache / f"{key}.npz"
    if f.exists():
        try:
            d = np.load(f)
            return d["h"], d["t"]
        except (OSError, ValueError, KeyError):
            pass
    pcm = decode_pcm(path, start, dur, sr=SR)  # bounded: <= 90 s
    h, t = fingerprint_pcm(pcm)
    tmp = cache / f"{key}.tmp.npz"
    np.savez(tmp, h=h, t=t)
    tmp.replace(f)
    return h, t


def subtract_known(library: LandmarkIndex, h: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Drop 10 s chunks whose hashes match a library track: region edges often contain the tail/head
    of neighbouring identified tracks, which would otherwise link unrelated unknowns."""
    if library.size() == 0 or len(h) == 0:
        return h, t
    chunk = t // CHUNK_FRAMES
    keep = np.ones(len(h), dtype=bool)
    for c in np.unique(chunk):
        sel = chunk == c
        ms = library.query(h[sel], t[sel], top=1)
        if ms and ms[0].aligned >= LIB_ALIGNED and ms[0].bands >= LIB_BANDS:
            keep &= ~sel
    return h[keep], t[keep]


class _UF:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, a: int) -> int:
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def cluster_unknowns(ctx, max_regions: int = 1000) -> dict:
    """Recompute clusters for unresolved unknown regions. Returns summary counts."""
    cache = ctx.settings.data_dir / "cache" / "unknown_fp"
    cache.mkdir(parents=True, exist_ok=True)
    with ctx.session() as s:
        rows = s.execute(
            select(UnknownRegion.id, UnknownRegion.start_ms, UnknownRegion.end_ms, DJSet.asset_id)
            .join(DJSet, DJSet.id == UnknownRegion.set_id)
            .where(UnknownRegion.status != "identified", UnknownRegion.end_ms - UnknownRegion.start_ms >= MIN_REGION_MS)
            .order_by(UnknownRegion.priority.desc(), UnknownRegion.created_at).limit(max_regions)
        ).all()
        from app.db.models import AudioAsset
        assets = {a.id: (a.path, a.sha256) for a in s.scalars(select(AudioAsset).where(
            AudioAsset.id.in_({r.asset_id for r in rows if r.asset_id})))}
    regions: list[tuple[str, np.ndarray, np.ndarray]] = []
    failed = 0
    for r in rows:
        if r.asset_id not in assets:
            continue
        path, sha = assets[r.asset_id]
        st, dur = _sample_range(r.start_ms, r.end_ms)
        try:
            h, t = _fingerprint(cache, path, sha, st, dur)
        except (FFmpegError, OSError) as e:
            log.warning("cluster fingerprint failed for %s: %s", r.id, e)
            failed += 1
            continue
        h, t = subtract_known(ctx.index, h, t)
        if len(h) >= 50:
            regions.append((r.id, h, t))
    uf = _UF(len(regions))
    links = 0
    with tempfile.TemporaryDirectory(prefix="djih-uclust-") as td:
        idx = LandmarkIndex(Path(td))
        for i, (_, h, t) in enumerate(regions):
            idx.add(i, h, t)
        idx.flush()
        for i, (_, h, t) in enumerate(regions):
            for m in idx.query(h, t, top=12):
                if m.track_idx == i:
                    continue
                if m.aligned >= MIN_ALIGNED and m.bands >= MIN_BANDS:
                    uf.union(i, m.track_idx)
                    links += 1
    groups: dict[int, list[str]] = {}
    for i, (rid, _, _) in enumerate(regions):
        groups.setdefault(uf.find(i), []).append(rid)
    assign: dict[str, str | None] = {}
    for members in groups.values():
        cid = hashlib.sha1(min(members).encode()).hexdigest()[:16] if len(members) > 1 else None
        for rid in members:
            assign[rid] = cid
    with ctx.session() as s:
        for u in s.scalars(select(UnknownRegion)):
            u.cluster_id = assign.get(u.id)
    clusters = sum(1 for m in groups.values() if len(m) > 1)
    return {"regions": len(regions), "failed": failed, "links": links, "clusters": clusters,
            "clustered_regions": sum(len(m) for m in groups.values() if len(m) > 1)}
