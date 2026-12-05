"""Evidence fusion: turns per-window matches into occurrences with explainable confidence.

Pure functions (no DB) so they are unit-testable. Confidence states, never fake probabilities:
confirmed / likely / possible / conflict. Repeated near-identical windows are NOT independent.
Same-catalog providers (e.g. two Shazam wrappers) are never counted as independent confirmations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median

STRENGTH_RANK = {"weak": 1, "strong": 2, "verystrong": 3}
MAX_GAP_NO_OFFSET_MS = 150_000
MAX_GAP_WITH_OFFSET_MS = 480_000
PAD_MS = 15_000
MIN_UNKNOWN_MS = 30_000
# Only these states count as audio coverage; possible/conflict regions stay unknown and get rescanned.
COVERING = {"confirmed", "likely", "manual"}


@dataclass
class Ev:
    start_ms: int
    dur_ms: int
    rec_id: str
    offset_ms: int | None
    score: float | None
    provider: str
    catalog: str
    strength: str = "strong"
    transform: str = "none"
    ref: str | None = None  # evidence row id

    @property
    def end_ms(self) -> int:
        return self.start_ms + self.dur_ms

    @property
    def implied_start(self) -> int | None:
        return None if self.offset_ms is None else self.start_ms - self.offset_ms


@dataclass
class Seg:
    rec_id: str
    evs: list[Ev]
    first_ms: int = 0
    last_end_ms: int = 0
    est_start_ms: int = 0
    est_end_ms: int = 0
    status: str = "possible"
    independent: int = 0
    catalogs: list[str] = field(default_factory=list)
    providers: list[str] = field(default_factory=list)
    explanation: str = ""
    implied_start: int | None = None
    alternatives: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _independent_windows(evs: list[Ev]) -> list[Ev]:
    """Collapse windows overlapping by more than half their length (same provider catalog)."""
    out: list[Ev] = []
    for e in sorted(evs, key=lambda x: (x.start_ms, -STRENGTH_RANK.get(x.strength, 0))):
        if out and out[-1].catalog == e.catalog and e.start_ms - out[-1].start_ms < max(e.dur_ms, out[-1].dur_ms) / 2:
            if STRENGTH_RANK.get(e.strength, 0) > STRENGTH_RANK.get(out[-1].strength, 0):
                out[-1] = e
            continue
        out.append(e)
    return out


def _coherent(implied: list[int], tol_ms: int) -> bool:
    if len(implied) < 2:
        return False
    m = median(implied)
    return all(abs(x - m) <= tol_ms for x in implied)


def _cluster(evs: list[Ev], rec_durations: dict[str, int]) -> list[list[Ev]]:
    evs = sorted(evs, key=lambda e: e.start_ms)
    clusters: list[list[Ev]] = []
    for e in evs:
        placed = False
        for c in reversed(clusters):
            gap = e.start_ms - c[-1].start_ms
            imps = [x.implied_start for x in c if x.implied_start is not None]
            if e.implied_start is not None and imps:
                m = median(imps)
                tol = 8_000 + 0.1 * abs(e.start_ms - c[0].start_ms)
                max_gap = max(MAX_GAP_WITH_OFFSET_MS, rec_durations.get(e.rec_id, 0))
                if abs(e.implied_start - m) <= tol and gap <= max_gap:
                    c.append(e)
                    placed = True
                    break
                continue  # incoherent offset: separate occurrence
            if gap <= MAX_GAP_NO_OFFSET_MS:
                c.append(e)
                placed = True
                break
        if not placed:
            clusters.append([e])
    return clusters


def _classify(seg: Seg) -> None:
    ind = _independent_windows(seg.evs)
    seg.independent = len(ind)
    n_very = sum(1 for e in ind if e.strength == "verystrong")
    n_strong = sum(1 for e in ind if STRENGTH_RANK.get(e.strength, 0) >= 2)
    n_weak = sum(1 for e in ind if e.strength == "weak")
    seg.catalogs = sorted({e.catalog for e in seg.evs})
    seg.providers = sorted({e.provider for e in seg.evs})
    imps = [e.implied_start for e in ind if e.implied_start is not None]
    coherent = _coherent(imps, 8_000 + int(0.05 * (seg.last_end_ms - seg.first_ms)))
    multi_catalog = len(seg.catalogs) >= 2
    why = [f"{n_strong} strong / {n_weak} weak independent window(s)"]
    if coherent:
        why.append("track offsets consistent across windows")
    if multi_catalog:
        why.append("matched by independent catalogs: " + ", ".join(seg.catalogs))
    if n_strong >= 3 or (n_strong >= 2 and (coherent or multi_catalog)) or n_very >= 2:
        seg.status = "confirmed"
    elif n_strong >= 2 or n_very >= 1 or (n_strong == 1 and n_weak >= 1 and (coherent or not imps)):
        seg.status = "likely"
    else:
        seg.status = "possible"
        why.append("single-window evidence: verify by listening")
    seg.explanation = "; ".join(why)


def consolidate(evs: list[Ev], duration_ms: int, rec_durations: dict[str, int] | None = None) -> list[Seg]:
    rec_durations = rec_durations or {}
    by_rec: dict[str, list[Ev]] = {}
    for e in evs:
        by_rec.setdefault(e.rec_id, []).append(e)
    segs: list[Seg] = []
    for rec, items in by_rec.items():
        for c in _cluster(items, rec_durations):
            s = Seg(rec_id=rec, evs=c, first_ms=min(e.start_ms for e in c), last_end_ms=max(e.end_ms for e in c))
            imps = [e.implied_start for e in c if e.implied_start is not None]
            s.implied_start = int(median(imps)) if imps else None
            _classify(s)
            segs.append(s)
    segs = _resolve_conflicts(segs)
    segs.sort(key=lambda s: (s.first_ms, s.last_end_ms))
    covering = [x for x in segs if x.status in COVERING]
    _estimate_bounds(covering, duration_ms, rec_durations)
    for x in segs:
        if x.status not in COVERING:  # candidates only: they never shape neighbours' boundaries
            _estimate_bounds([x], duration_ms, rec_durations)
    return segs


def _span_overlap(a: Seg, b: Seg) -> int:
    return max(0, min(a.last_end_ms, b.last_end_ms) - max(a.first_ms, b.first_ms))


def _resolve_conflicts(segs: list[Seg]) -> list[Seg]:
    rank = {"confirmed": 3, "likely": 2, "possible": 1, "conflict": 0}
    segs = sorted(segs, key=lambda s: (-rank[s.status], -s.independent, s.first_ms))
    kept: list[Seg] = []
    for s in segs:
        absorbed = False
        for k in kept:
            ov = _span_overlap(s, k)
            smaller = max(1, min(s.last_end_ms - s.first_ms, k.last_end_ms - k.first_ms))
            if ov / smaller < 0.5:
                continue
            if s.rec_id == k.rec_id and rank[k.status] > rank[s.status]:
                # stray incoherent window of the same recording inside its own occurrence: not a second play
                k.notes.append(f"{len(s.evs)} extra window(s) with incoherent offset ignored")
                absorbed = True
                break
            if rank[k.status] > rank[s.status] and s.status == "possible":
                k.alternatives.append({"recording_id": s.rec_id, "status": s.status, "windows": len(s.evs),
                                       "first_ms": s.first_ms})
                absorbed = True
                break
            if rank[k.status] <= 2 and rank[s.status] <= 2 and k.status != "conflict" and s.independent <= k.independent:
                # two weak-ish identities over the same audio: flag, don't pick arbitrarily
                k.status = s.status = "conflict"
                note = "overlaps another candidate over the same audio region"
                k.explanation += "; " + note
                s.explanation += "; " + note
        if not absorbed:
            kept.append(s)
    return kept


def _estimate_bounds(segs: list[Seg], duration_ms: int, rec_durations: dict[str, int]) -> None:
    for i, s in enumerate(segs):
        prev = segs[i - 1] if i > 0 else None
        nxt = segs[i + 1] if i + 1 < len(segs) else None
        lo = prev.first_ms if prev else 0
        if s.implied_start is not None:
            start = min(s.first_ms, max(lo, s.implied_start, 0))
        else:
            start = max(lo, s.first_ms - PAD_MS, 0)
            if prev and prev.last_end_ms <= s.first_ms:
                start = max(start, prev.last_end_ms)
        dur = rec_durations.get(s.rec_id)
        hi = nxt.last_end_ms if nxt else duration_ms
        if s.implied_start is not None and dur:
            end = max(s.last_end_ms, min(hi, s.implied_start + dur, duration_ms))
        else:
            end = min(s.last_end_ms + PAD_MS, duration_ms)
            if nxt and nxt.first_ms >= s.last_end_ms:
                end = min(end, nxt.first_ms)
            end = max(end, s.last_end_ms)
        s.est_start_ms, s.est_end_ms = int(start), int(min(end, duration_ms))
        if dur and (s.est_end_ms - s.est_start_ms) > dur * 1.15 + 10_000:
            s.notes.append("segment longer than known track duration (loop/re-edit/second play?)")


def unknown_regions(segs: list[Seg], duration_ms: int, min_ms: int = MIN_UNKNOWN_MS) -> list[tuple[int, int]]:
    spans = sorted((s.est_start_ms, s.est_end_ms) for s in segs if s.status in COVERING)
    out: list[tuple[int, int]] = []
    cur = 0
    for a, b in spans:
        if a - cur >= min_ms:
            out.append((cur, a))
        cur = max(cur, b)
    if duration_ms - cur >= min_ms:
        out.append((cur, duration_ms))
    return out


def union_ms(intervals: list[tuple[int, int]]) -> int:
    total = 0
    cur_a = cur_b = None
    for a, b in sorted(intervals):
        if cur_b is None or a > cur_b:
            if cur_b is not None:
                total += cur_b - cur_a
            cur_a, cur_b = a, b
        else:
            cur_b = max(cur_b, b)
    if cur_b is not None:
        total += cur_b - cur_a
    return total
