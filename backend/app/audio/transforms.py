"""Recovery transforms. 'speed:F' = the mix played the track F times faster (no key lock, i.e.
resampling). The inverse stretches the excerpt by F. Timestamps always stay on the original timeline."""

from __future__ import annotations

from fractions import Fraction

import numpy as np
from scipy.signal import resample_poly

CHANNEL_TRANSFORMS = {"mid", "side", "left", "right"}


def parse(transform: str) -> tuple[str, float]:
    """Return (channel_mode, speed_factor)."""
    if transform in ("none", ""):
        return "mono", 1.0
    if transform in CHANNEL_TRANSFORMS:
        return transform, 1.0
    if transform.startswith("speed:"):
        f = float(transform.split(":", 1)[1])
        if not 0.8 <= f <= 1.25:
            raise ValueError("speed factor out of range")
        return "mono", f
    raise ValueError(f"unknown transform {transform}")


def invert_speed(pcm: np.ndarray, factor: float) -> np.ndarray:
    if abs(factor - 1.0) < 1e-6:
        return pcm
    fr = Fraction(factor).limit_denominator(200)
    return resample_poly(pcm, fr.numerator, fr.denominator).astype(np.float32)


def timeline_offset(track_offset_ms: int | None, factor: float) -> int | None:
    """Track-time offset -> elapsed mix time since the track start."""
    if track_offset_ms is None:
        return None
    return int(round(track_offset_ms / factor))
