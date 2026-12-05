"""Landmark (constellation-pair) audio fingerprinting, independent implementation of the
classic Wang/audfprint idea (MIT-compatible; no code copied).

Hash layout (20 bits): f1 (8 bits) | df+32 (6 bits) | dt (6 bits).
Index entry (uint64): hash << 44 | track_idx << 20 | frame (20 bits ~ 6.7 h at 23.2 ms/frame).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter, uniform_filter1d

SR = 11025
N_FFT = 512
HOP = 256
FRAME_MS = HOP / SR * 1000.0  # ~23.22 ms
N_BINS = 256

PEAKS_PER_SEC = 18
FAN_OUT = 4
DT_MAX = 63
DF_MAX = 31
MAX_FRAME = (1 << 20) - 1
MAX_TRACKS = (1 << 24) - 1


def spectrogram(x: np.ndarray) -> np.ndarray:
    """Log-magnitude STFT, shape (frames, 256)."""
    x = np.asarray(x, dtype=np.float32)
    if len(x) < N_FFT:
        x = np.pad(x, (0, N_FFT - len(x)))
    n_frames = 1 + (len(x) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n_frames)[:, None]
    frames = x[idx] * np.hanning(N_FFT).astype(np.float32)
    mag = np.abs(np.fft.rfft(frames, axis=1))[:, 1 : N_BINS + 1]
    return np.log(mag + 1e-6).astype(np.float32)


def find_peaks(logS: np.ndarray, peaks_per_sec: int = PEAKS_PER_SEC) -> np.ndarray:
    """Return array (n, 2) of (frame, bin) peaks, sorted by frame."""
    if logS.shape[0] < 3:
        return np.zeros((0, 2), dtype=np.int64)
    # local contrast: remove smooth spectral envelope (robust to EQ / gain)
    contrast = logS - uniform_filter1d(logS, size=31, axis=1, mode="nearest")
    contrast = contrast - uniform_filter1d(contrast, size=64, axis=0, mode="nearest") * 0.5
    local_max = maximum_filter(logS, size=(13, 17), mode="constant", cval=-np.inf) == logS
    energy_floor = np.percentile(logS, 40)
    cand = local_max & (contrast > 0.3) & (logS > energy_floor)
    fr, bn = np.nonzero(cand)
    if len(fr) == 0:
        return np.zeros((0, 2), dtype=np.int64)
    strength = logS[fr, bn] + 0.5 * contrast[fr, bn]
    # density control: keep strongest peaks per ~1s block
    block = max(1, int(round(1000.0 / FRAME_MS)))
    keep_mask = np.zeros(len(fr), dtype=bool)
    blk = fr // block
    order = np.lexsort((-strength, blk))
    blk_sorted = blk[order]
    starts = np.r_[0, np.nonzero(np.diff(blk_sorted))[0] + 1]
    rank = np.arange(len(order)) - np.repeat(starts, np.diff(np.r_[starts, len(order)]))
    keep_mask[order[rank < peaks_per_sec]] = True
    pk = np.stack([fr[keep_mask], bn[keep_mask]], axis=1).astype(np.int64)
    return pk[np.lexsort((pk[:, 1], pk[:, 0]))]


def landmarks(peaks: np.ndarray, fan_out: int = FAN_OUT) -> tuple[np.ndarray, np.ndarray]:
    """Pair peaks into hashes. Returns (hashes uint32, anchor_frames int64)."""
    n = len(peaks)
    if n < 2:
        return np.zeros(0, np.uint32), np.zeros(0, np.int64)
    hs: list[np.ndarray] = []
    ts: list[np.ndarray] = []
    t = peaks[:, 0]
    f = peaks[:, 1]
    # For each anchor, scan the next K peaks (vectorised over offsets)
    count = np.zeros(n, dtype=np.int64)
    for k in range(1, 40):
        if k >= n:
            break
        a = np.arange(n - k)
        b = a + k
        dt = t[b] - t[a]
        df = f[b] - f[a]
        ok = (dt >= 1) & (dt <= DT_MAX) & (np.abs(df) <= DF_MAX) & (count[a] < fan_out)
        if not ok.any():
            if (dt > DT_MAX).all():
                break
            continue
        a_ok = a[ok]
        count[a_ok] += 1
        h = (f[a_ok].astype(np.uint32) << 12) | ((df[ok] + 32).astype(np.uint32) << 6) | dt[ok].astype(np.uint32)
        hs.append(h)
        ts.append(t[a_ok])
    if not hs:
        return np.zeros(0, np.uint32), np.zeros(0, np.int64)
    return np.concatenate(hs).astype(np.uint32), np.concatenate(ts).astype(np.int64)


def fingerprint_pcm(x: np.ndarray, frame_offset: int = 0) -> tuple[np.ndarray, np.ndarray]:
    pk = find_peaks(spectrogram(x))
    h, t = landmarks(pk)
    return h, t + frame_offset


def fingerprint_stream(blocks, block_overlap_s: float = 3.0) -> tuple[np.ndarray, np.ndarray]:
    """Fingerprint a long stream block by block (bounded memory). Hashes whose anchor lies in
    the overlap of the previous block are dropped to avoid duplicates."""
    ov = int(block_overlap_s * SR)
    carry = np.zeros(0, np.float32)
    carry_start = 0  # sample index of carry[0]
    all_h: list[np.ndarray] = []
    all_t: list[np.ndarray] = []
    emitted_until = 0  # frame index below which hashes were already emitted
    for blk in blocks:
        buf = np.concatenate([carry, blk])
        start_frame = carry_start // HOP
        # align buffer to hop boundary
        h, t = fingerprint_pcm(buf, frame_offset=start_frame)
        limit = start_frame + max(0, (len(buf) - ov)) // HOP
        sel = (t >= emitted_until) & (t < limit)
        all_h.append(h[sel])
        all_t.append(t[sel])
        emitted_until = limit
        keep_from = (limit - start_frame) * HOP
        keep_from = max(0, min(keep_from - DT_MAX * HOP - 20 * HOP, len(buf)))
        keep_from -= keep_from % HOP
        carry = buf[keep_from:]
        carry_start = carry_start + keep_from
    if len(carry):
        start_frame = carry_start // HOP
        h, t = fingerprint_pcm(carry, frame_offset=start_frame)
        sel = t >= emitted_until
        all_h.append(h[sel])
        all_t.append(t[sel])
    if not all_h:
        return np.zeros(0, np.uint32), np.zeros(0, np.int64)
    return np.concatenate(all_h), np.concatenate(all_t)


@dataclass
class IndexMatch:
    track_idx: int
    aligned: int  # hashes agreeing on the best time offset (+-1 frame)
    raw: int  # all hash hits for this track
    offset_frames: int  # track_frame - query_frame
    query_hashes: int
    bands: int = 0  # distinct 16-bin frequency bands among aligned hashes (kick-only matches score 1)

    @property
    def offset_ms(self) -> int:
        return int(round(self.offset_frames * FRAME_MS))


class LandmarkIndex:
    """Inverted index stored as sorted uint64 keys in .npy segments (mmap-friendly)."""

    def __init__(self, directory: Path):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._keys: np.ndarray | None = None
        self._pending: list[np.ndarray] = []

    @property
    def _main(self) -> Path:
        return self.dir / "index.npy"

    def _load(self) -> np.ndarray:
        if self._keys is None:
            self._keys = np.load(self._main) if self._main.exists() else np.zeros(0, np.uint64)
        return self._keys

    @staticmethod
    def make_keys(track_idx: int, hashes: np.ndarray, frames: np.ndarray) -> np.ndarray:
        if not (0 <= track_idx <= MAX_TRACKS):
            raise ValueError("track index out of range")
        fr = np.clip(frames, 0, MAX_FRAME).astype(np.uint64)
        return (hashes.astype(np.uint64) << np.uint64(44)) | (np.uint64(track_idx) << np.uint64(20)) | fr

    def add(self, track_idx: int, hashes: np.ndarray, frames: np.ndarray) -> int:
        with self._lock:
            self._pending.append(self.make_keys(track_idx, hashes, frames))
            return len(hashes)

    def remove(self, track_idx: int) -> None:
        with self._lock:
            self.flush()
            keys = self._load()
            tid = (keys >> np.uint64(20)) & np.uint64(MAX_TRACKS)
            self._keys = keys[tid != np.uint64(track_idx)]
            self._save()

    def flush(self) -> None:
        with self._lock:
            if not self._pending:
                return
            keys = np.concatenate([self._load(), *self._pending])
            keys.sort(kind="stable")
            self._keys = keys
            self._pending = []
            self._save()

    def _save(self) -> None:
        tmp = self.dir / "index.tmp.npy"
        np.save(tmp, self._keys)
        tmp.replace(self._main)
        (self.dir / "generation").write_text(str(self.generation + 1))

    @property
    def generation(self) -> int:
        """Bumped on every change; part of the local provider version so stale no-match cache is ignored."""
        g = self.dir / "generation"
        try:
            return int(g.read_text().strip())
        except (OSError, ValueError):
            return 0

    def size(self) -> int:
        with self._lock:
            return int(len(self._load()) + sum(len(p) for p in self._pending))

    def query(self, hashes: np.ndarray, frames: np.ndarray, top: int = 5, max_hits_per_hash: int | None = None
              ) -> list[IndexMatch]:
        with self._lock:
            self.flush()
            keys = self._load()
        if len(keys) == 0 or len(hashes) == 0:
            return []
        h64 = hashes.astype(np.uint64) << np.uint64(44)
        if max_hits_per_hash is None:
            max_hits_per_hash = max(48, int(8 * len(keys) / (1 << 20)))
        lo = np.searchsorted(keys, h64, side="left")
        hi = np.searchsorted(keys, h64 + (np.uint64(1) << np.uint64(44)), side="left")
        cnt = hi - lo
        ok = (cnt > 0) & (cnt <= max_hits_per_hash)
        if not ok.any():
            return []
        lo, cnt, qf, qh = lo[ok], cnt[ok], frames[ok], hashes[ok]
        total = int(cnt.sum())
        rep_q = np.repeat(qf, cnt)
        rep_band = np.repeat((qh >> 16).astype(np.int64), cnt)  # f1 >> 4
        idx = np.repeat(lo - np.r_[0, np.cumsum(cnt)[:-1]], cnt) + np.arange(total)
        hits = keys[idx]
        tid = ((hits >> np.uint64(20)) & np.uint64(MAX_TRACKS)).astype(np.int64)
        tdb = (hits & np.uint64(MAX_FRAME)).astype(np.int64)
        off = tdb - rep_q
        # raw hits per track
        utr, raw_counts = np.unique(tid, return_counts=True)
        raw_map = dict(zip(utr.tolist(), raw_counts.tolist(), strict=True))
        # histogram on (track, offset)
        comb = tid * (1 << 22) + (off + (1 << 21))
        uc, cc = np.unique(comb, return_counts=True)
        # +-1 frame tolerance: sum neighbours
        pos = {int(k): int(v) for k, v in zip(uc.tolist(), cc.tolist(), strict=True)}
        best: dict[int, tuple[int, int]] = {}
        # Consider only strongest bins to bound work
        order = np.argsort(-cc)[: max(200, top * 50)]
        for i in order:
            k = int(uc[i])
            s = pos.get(k, 0) + pos.get(k - 1, 0) + pos.get(k + 1, 0)
            t = k >> 22
            o = (k & ((1 << 22) - 1)) - (1 << 21)
            if t not in best or s > best[t][0]:
                best[t] = (s, o)
        res = [IndexMatch(track_idx=t, aligned=s, raw=raw_map.get(t, 0), offset_frames=o,
                          query_hashes=len(hashes)) for t, (s, o) in best.items()]
        res.sort(key=lambda m: (-m.aligned, -m.raw))
        res = res[:top]
        for m in res:
            sel = (tid == m.track_idx) & (np.abs(off - m.offset_frames) <= 1)
            m.bands = int(len(np.unique(rep_band[sel])))
        return res
