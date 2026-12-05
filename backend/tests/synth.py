"""Deterministic synthetic music + DJ-mix builder for tests and benchmarks (no copyrighted audio)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.audio.ffmpeg import find_tool

SR = 22050


def synth_track(seed: int, dur_s: float = 75.0, sr: int = SR) -> np.ndarray:
    r = np.random.default_rng(seed)
    n = int(dur_s * sr)
    x = np.zeros(n)
    bpm = r.uniform(118, 130)
    beat = 60 / bpm
    t = 0.0
    while t < dur_s - 0.1:
        d = beat * r.choice([0.25, 0.5, 0.75, 1, 1.5])
        s = int(t * sr)
        e = min(n, s + int(d * sr * 1.3))
        tt = np.arange(e - s) / sr
        for _ in range(r.integers(1, 4)):
            f = r.uniform(80, 3500)
            for h in range(1, r.integers(2, 6)):
                x[s:e] += np.sin(2 * np.pi * f * h * tt + r.uniform(0, 6)) * r.uniform(0.2, 1) / h * np.exp(
                    -r.uniform(1, 8) * tt)
        t += d
    for k in range(int(dur_s / beat)):  # shared 4/4 kick, like real house music
        s = int(k * beat * sr)
        m = min(n - s, int(0.15 * sr))
        tt = np.arange(m) / sr
        x[s:s + m] += 0.8 * np.sin(2 * np.pi * (50 + 80 * np.exp(-30 * tt)) * tt) * np.exp(-12 * tt)
    return (x / np.abs(x).max() * 0.8).astype(np.float32)


def write_audio(path: Path, x: np.ndarray, sr: int = SR, tags: dict[str, str] | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [find_tool("ffmpeg"), "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "1",
           "-i", "pipe:0"]
    for k, v in (tags or {}).items():
        cmd += ["-metadata", f"{k}={v}"]
    if path.suffix == ".mp3":
        cmd += ["-b:a", "128k"]
    cmd.append(str(path))
    subprocess.run(cmd, input=x.astype(np.float32).tobytes(), check=True)  # noqa: S603
    return path


def speed_change(x: np.ndarray, factor: float) -> np.ndarray:
    """Play `factor` times faster (resampling = pitch follows, no key lock)."""
    from fractions import Fraction

    from scipy.signal import resample_poly

    fr = Fraction(factor).limit_denominator(200)
    return resample_poly(x, fr.denominator, fr.numerator).astype(np.float32)


@dataclass
class MixEntry:
    seed: int
    start_s: float  # position in mix where the track starts
    end_s: float
    known: bool
    speed: float


def build_mix(entries: list[tuple[int, bool, float]], seg_s: float = 60.0, xfade_s: float = 8.0,
              dur_s: float = 75.0, noise: float = 0.01, seed: int = 1, sr: int = SR
              ) -> tuple[np.ndarray, list[MixEntry]]:
    """entries: (seed, known_in_library, speed). Each track contributes seg_s seconds, crossfaded.
    Applies gain changes, a lowpass 'EQ' on alternating tracks and light noise."""
    from scipy.signal import butter, sosfilt

    rng = np.random.default_rng(seed)
    out = np.zeros(int((len(entries) * seg_s + xfade_s + 5) * sr), dtype=np.float32)
    truth: list[MixEntry] = []
    pos = 0
    for i, (sd, known, speed) in enumerate(entries):
        tr = synth_track(sd, dur_s, sr)
        tr = tr[int(5 * sr):]  # DJ starts 5 s into the track
        if speed != 1.0:
            tr = speed_change(tr, speed)
        seg = tr[: int((seg_s + xfade_s) * sr)].copy()
        if i % 2 == 1:
            sos = butter(2, 6000, "low", fs=sr, output="sos")
            seg = sosfilt(sos, seg).astype(np.float32)
        seg *= rng.uniform(0.6, 1.0)
        fade = int(xfade_s * sr)
        seg[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
        seg[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
        out[pos: pos + len(seg)] += seg
        truth.append(MixEntry(sd, pos / sr, (pos + len(seg)) / sr, known, speed))
        pos += int(seg_s * sr)
    out = out[: pos + int(xfade_s * sr)]
    out += rng.normal(0, noise, len(out)).astype(np.float32)
    return np.clip(out, -1, 1), truth
