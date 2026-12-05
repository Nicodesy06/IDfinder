"""Precomputed waveform peaks (multi-resolution) so the browser never decodes hours of audio."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from app.audio.ffmpeg import stream_pcm

PEAK_SR = 8000
BASE_PER_SEC = 20  # finest level: 20 peaks/s


def compute_peaks(src: str | Path, dest: Path) -> dict:
    spp = PEAK_SR // BASE_PER_SEC
    chunks: list[np.ndarray] = []
    rest = np.zeros(0, np.float32)
    for blk in stream_pcm(src, sr=PEAK_SR, block_s=60):
        buf = np.concatenate([rest, blk])
        n = len(buf) // spp
        if n:
            chunks.append(np.abs(buf[: n * spp]).reshape(n, spp).max(axis=1))
        rest = buf[n * spp:]
    if len(rest):
        chunks.append(np.array([np.abs(rest).max()], np.float32))
    peaks = np.concatenate(chunks) if chunks else np.zeros(1, np.float32)
    mx = float(peaks.max()) or 1.0
    peaks = (peaks / mx).astype(np.float32)
    dest.parent.mkdir(parents=True, exist_ok=True)
    np.save(dest, peaks)
    return {"per_sec": BASE_PER_SEC, "count": int(len(peaks))}


def load_peaks(path: Path, max_points: int = 4000) -> dict:
    peaks = np.load(path)
    per_sec = float(BASE_PER_SEC)
    if len(peaks) > max_points:
        f = int(np.ceil(len(peaks) / max_points))
        pad = (-len(peaks)) % f
        peaks = np.pad(peaks, (0, pad)).reshape(-1, f).max(axis=1)
        per_sec = BASE_PER_SEC / f
    return {"per_sec": per_sec, "peaks": [round(float(x), 3) for x in peaks]}


def peaks_json(path: Path, max_points: int) -> str:
    return json.dumps(load_peaks(path, max_points))
