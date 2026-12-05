"""FFmpeg / FFprobe discovery and safe subprocess wrappers (never shell=True)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess  # noqa: S404
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np


class FFmpegError(RuntimeError):
    pass


def _candidates(name: str) -> list[Path]:
    exe = name + (".exe" if os.name == "nt" else "")
    out: list[Path] = []
    env = os.environ.get(f"DJIH_{name.upper()}")
    if env:
        out.append(Path(env))
    # bundled next to frozen executable (PyInstaller / Tauri resources)
    base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    for d in (base, base / "bin", Path(sys.executable).parent, Path(sys.executable).parent / "bin"):
        out.append(d / exe)
    found = shutil.which(name)
    if found:
        out.append(Path(found))
    if sys.platform == "darwin":  # GUI apps get a minimal PATH without Homebrew/MacPorts
        out += [Path(d) / exe for d in ("/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin")]
    return out


@lru_cache(maxsize=4)
def find_tool(name: str) -> str:
    for c in _candidates(name):
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    raise FFmpegError(f"{name} not found. Install FFmpeg or set DJIH_{name.upper()}.")


def tool_version(name: str) -> str:
    try:
        out = subprocess.run([find_tool(name), "-version"], capture_output=True, text=True, timeout=15)  # noqa: S603
        return out.stdout.splitlines()[0] if out.stdout else "unknown"
    except (FFmpegError, OSError, subprocess.SubprocessError) as e:
        return f"unavailable: {e}"


@dataclass
class AudioInfo:
    duration_ms: int
    codec: str | None
    sample_rate: int | None
    channels: int | None
    format_name: str | None
    bit_rate: int | None
    tags: dict[str, str] = field(default_factory=dict)


def probe(path: str | Path, timeout: float = 60) -> AudioInfo:
    cmd = [find_tool("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
           "--", str(path)]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=timeout)  # noqa: S603
    except subprocess.TimeoutExpired as e:
        raise FFmpegError("ffprobe timed out") from e
    if res.returncode != 0:
        raise FFmpegError(f"ffprobe failed: {res.stderr.decode(errors='replace')[:500]}")
    data = json.loads(res.stdout or b"{}")
    streams = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
    if not streams:
        raise FFmpegError("no audio stream found")
    st = streams[0]
    fmt = data.get("format", {})
    dur = st.get("duration") or fmt.get("duration")
    if dur is None:
        raise FFmpegError("unknown duration")
    tags: dict[str, str] = {}
    for src in (fmt.get("tags") or {}, st.get("tags") or {}):
        for k, v in src.items():
            tags.setdefault(k.lower(), str(v))
    return AudioInfo(
        duration_ms=int(round(float(dur) * 1000)),
        codec=st.get("codec_name"),
        sample_rate=int(st["sample_rate"]) if st.get("sample_rate") else None,
        channels=st.get("channels"),
        format_name=fmt.get("format_name"),
        bit_rate=int(fmt["bit_rate"]) if fmt.get("bit_rate") else None,
        tags=tags,
    )


# Channel layouts used by recovery passes. Values are ffmpeg pan filter expressions.
CHANNEL_MODES = {
    "mono": None,
    "left": "pan=mono|c0=c0",
    "right": "pan=mono|c0=c1",
    "mid": "pan=mono|c0=0.5*c0+0.5*c1",
    "side": "pan=mono|c0=0.5*c0-0.5*c1",
}


def decode_pcm(path: str | Path, start_ms: int = 0, duration_ms: int | None = None, sr: int = 11025,
               channel_mode: str = "mono", timeout: float = 120) -> np.ndarray:
    """Decode a time range to float32 mono PCM. Accurate seek: -ss after -i is slower but exact;
    we use input seeking (-ss before -i) which in modern ffmpeg is frame-accurate for decoding."""
    if channel_mode not in CHANNEL_MODES:
        raise ValueError(f"bad channel mode {channel_mode}")
    cmd = [find_tool("ffmpeg"), "-nostdin", "-v", "error"]
    if start_ms > 0:
        cmd += ["-ss", f"{start_ms / 1000:.3f}"]
    cmd += ["-i", str(path)]
    if duration_ms is not None:
        cmd += ["-t", f"{duration_ms / 1000:.3f}"]
    af = CHANNEL_MODES[channel_mode]
    cmd += ["-vn", "-sn", "-dn"]
    if af:
        cmd += ["-af", af]
    cmd += ["-ac", "1", "-ar", str(sr), "-f", "f32le", "-acodec", "pcm_f32le", "pipe:1"]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=timeout)  # noqa: S603
    except subprocess.TimeoutExpired as e:
        raise FFmpegError("ffmpeg decode timed out") from e
    if res.returncode != 0:
        raise FFmpegError(f"ffmpeg decode failed: {res.stderr.decode(errors='replace')[:500]}")
    return np.frombuffer(res.stdout, dtype=np.float32).copy()


def stream_pcm(path: str | Path, sr: int = 11025, block_s: float = 30.0) -> Iterator[np.ndarray]:
    """Stream a whole file as mono float32 blocks without loading it all in RAM."""
    cmd = [find_tool("ffmpeg"), "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr),
           "-f", "f32le", "-acodec", "pcm_f32le", "pipe:1"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)  # noqa: S603
    assert proc.stdout is not None
    nbytes = int(sr * block_s) * 4
    try:
        while True:
            buf = proc.stdout.read(nbytes)
            if not buf:
                break
            usable = len(buf) - (len(buf) % 4)
            yield np.frombuffer(buf[:usable], dtype=np.float32).copy()
    finally:
        proc.stdout.close()
        err = proc.stderr.read() if proc.stderr else b""
        rc = proc.wait()
        if proc.stderr:
            proc.stderr.close()
    if rc != 0:
        raise FFmpegError(f"ffmpeg stream failed: {err.decode(errors='replace')[:500]}")


def encode_wav_bytes(pcm: np.ndarray, sr: int) -> bytes:
    """Encode float32 mono PCM into 16-bit WAV bytes (no ffmpeg needed)."""
    import io
    import wave

    clipped = np.clip(pcm, -1.0, 1.0)
    data = (clipped * 32767).astype("<i2").tobytes()
    bio = io.BytesIO()
    with wave.open(bio, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(data)
    return bio.getvalue()
