"""Scan planner: decides which windows to query next. Pure functions over timeline state."""

from __future__ import annotations

from dataclasses import dataclass

MODES = {
    # step = coarse spacing; gap_spacing = deep spacing; passes in order. Initial experimental values.
    # ext_step_ms: coarse spacing for rate-limited external providers (one probe per ~track; later passes refine
    # only where needed). Local fingerprinting is cheap and keeps the dense step.
    "fast": {"step_ms": 50_000, "ext_step_ms": 60_000, "gap_spacing_ms": 15_000, "passes": ["coarse"],
             "ext_budget_per_hour": 90},
    "deep": {"step_ms": 30_000, "ext_step_ms": 60_000, "gap_spacing_ms": 10_000,
             "passes": ["coarse", "gap", "boundary", "gap"], "ext_budget_per_hour": 240},
    "hunter": {"step_ms": 20_000, "ext_step_ms": 45_000, "gap_spacing_ms": 7_000,
               "passes": ["coarse", "gap", "boundary", "recovery", "extend", "gap", "recheck"],
               "ext_budget_per_hour": 420},
}

SPEED_FACTORS = (1.02, 0.98, 1.04, 0.96, 1.06, 0.94, 1.08, 0.92)


@dataclass(frozen=True)
class WindowSpec:
    start_ms: int
    duration_ms: int
    transform: str
    priority: float


def coarse_windows(duration_ms: int, win_ms: int, step_ms: int) -> list[WindowSpec]:
    if duration_ms <= win_ms:
        return [WindowSpec(0, max(1000, duration_ms), "none", 100.0)]
    last = duration_ms - win_ms
    starts = list(range(0, last + 1, step_ms))
    if last - starts[-1] > step_ms / 3:
        starts.append(last)  # always cover the end
    return [WindowSpec(s, win_ms, "none", 100.0 - i * 1e-4) for i, s in enumerate(starts)]


def _near(pos: int, queried: list[int], tol: int) -> bool:
    import bisect

    i = bisect.bisect_left(queried, pos)
    for j in (i - 1, i):
        if 0 <= j < len(queried) and abs(queried[j] - pos) < tol:
            return True
    return False


def gap_windows(regions: list[tuple[int, int]], queried_starts: list[int], win_ms: int, spacing_ms: int,
                duration_ms: int, budget: int) -> list[WindowSpec]:
    """New windows inside unexplained regions, at positions not yet queried. Longest gaps first."""
    q = sorted(queried_starts)
    out: list[WindowSpec] = []
    for a, b in sorted(regions, key=lambda r: -(r[1] - r[0])):
        length = b - a
        pos = a + spacing_ms // 2
        cands = []
        while pos + win_ms <= min(b + win_ms // 2, duration_ms):
            if not _near(pos, q, spacing_ms // 2):
                cands.append(pos)
            pos += spacing_ms
        # interleave: centre first, then outward -> spreads coverage if budget is short
        cands.sort(key=lambda p: abs(p - (a + b) / 2))
        for p in cands:
            out.append(WindowSpec(int(p), win_ms, "none", 50.0 + length / 60_000))
    out.sort(key=lambda w: -w.priority)
    return out[:budget]


def boundary_windows(pairs: list[tuple[int, int]], queried_starts: list[int], win_ms: int, duration_ms: int,
                     budget: int) -> list[WindowSpec]:
    """pairs: (last evidence end of A, first evidence start of B). Probe the middle of wide transitions."""
    q = sorted(queried_starts)
    out = []
    for a_end, b_start in pairs:
        if b_start - a_end < win_ms:
            continue
        mid = int((a_end + b_start) / 2 - win_ms / 2)
        mid = max(0, min(mid, duration_ms - win_ms))
        if not _near(mid, q, win_ms // 3):
            out.append(WindowSpec(mid, win_ms, "none", 40.0 + (b_start - a_end) / 60_000))
    out.sort(key=lambda w: -w.priority)
    return out[:budget]


def recovery_windows(regions: list[tuple[int, int]], win_ms: int, duration_ms: int, budget: int,
                     external: bool) -> list[WindowSpec]:
    """Selective transforms on a few windows per unknown region (not an exhaustive grid)."""
    transforms = [f"speed:{f}" for f in SPEED_FACTORS]
    if external:
        transforms = ["speed:1.04", "speed:0.96", "mid"]
    else:
        transforms += ["side"]
    out = []
    for a, b in sorted(regions, key=lambda r: -(r[1] - r[0])):
        n_pos = max(1, min(3, (b - a) // 40_000))
        for k in range(n_pos):
            p = int(a + (b - a) * (k + 1) / (n_pos + 1) - win_ms / 2)
            p = max(0, min(p, duration_ms - win_ms))
            for t in transforms:
                out.append(WindowSpec(p, win_ms, t, 30.0 + (b - a) / 60_000))
    out.sort(key=lambda w: -w.priority)
    return out[:budget]


def recheck_windows(segs_spans: list[tuple[int, int]], queried_starts: list[int], win_ms: int,
                    duration_ms: int, budget: int) -> list[WindowSpec]:
    """Occasionally re-probe long 'covered' spans to catch short/overlapped hidden tracks."""
    q = sorted(queried_starts)
    out = []
    for a, b in segs_spans:
        if b - a < 4 * win_ms:
            continue
        for frac in (0.35, 0.65):
            p = int(a + (b - a) * frac)
            p = max(0, min(p, duration_ms - win_ms))
            if not _near(p, q, win_ms):
                out.append(WindowSpec(p, win_ms, "none", 20.0))
    return out[:budget]


def extend_windows(segs: list[tuple[int, int, str]], queried: set[tuple[int, str]], win_ms: int, spacing_ms: int,
                   duration_ms: int, budget: int) -> list[WindowSpec]:
    """For segments found only through a transform (e.g. speed:1.04), confirm them with more windows
    using the same transform. segs: (est_start, est_end, transform)."""
    out = []
    for a, b, t in segs:
        p = a + spacing_ms // 2
        while p + win_ms <= min(b, duration_ms):
            if not any(abs(p - q) < spacing_ms // 2 for q, qt in queried if qt == t):
                out.append(WindowSpec(int(p), win_ms, t, 35.0))
            p += spacing_ms
    return out[:budget]
