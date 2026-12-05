"""Local fingerprint provider: matches against the user's own indexed music library."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.recognition.base import Candidate, Capabilities, RecognitionResult, Sample, Status
from app.recognition.fingerprint import SR, LandmarkIndex, fingerprint_pcm

# Decision thresholds calibrated on synthetic fixtures (see tests/test_fingerprint.py).
VERY_STRONG_MIN_ALIGNED = 30
VERY_STRONG_RATIO = 4.0
STRONG_MIN_ALIGNED = 15
STRONG_RATIO = 3.0
WEAK_MIN_ALIGNED = 8
WEAK_RATIO = 2.0
# aligned hashes must span several frequency bands: rhythm-only (kick) alignments are not identity
MIN_BANDS = 3


class LocalFingerprintProvider:
    def __init__(self, index: LandmarkIndex, lookup: Callable[[int], dict[str, Any] | None]):
        self.index = index
        self.lookup = lookup  # fp_idx -> metadata dict (artist, title, version, id, duration_ms)

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(name="local", version=f"fp1.g{self.index.generation}", external=False, returns_offset=True, sample_rate=SR,
                            preferred_window_ms=10_000, catalog="local")

    async def recognize(self, sample: Sample, context: dict[str, Any] | None = None) -> RecognitionResult:
        if sample.sr != SR:
            return RecognitionResult(Status.UNSUPPORTED, "local", error=f"expected sr {SR}")
        h, f = fingerprint_pcm(sample.pcm)
        matches = self.index.query(h, f, top=5)
        if not matches:
            return RecognitionResult(Status.NO_MATCH, "local", raw_score=0.0)
        best = matches[0]
        second = matches[1].aligned if len(matches) > 1 else 0
        ratio = best.aligned / max(1, second)
        if best.aligned >= VERY_STRONG_MIN_ALIGNED and ratio >= VERY_STRONG_RATIO and best.bands >= 4:
            strength = "verystrong"
        elif best.aligned >= STRONG_MIN_ALIGNED and ratio >= STRONG_RATIO and best.bands >= MIN_BANDS:
            strength = "strong"
        elif best.aligned >= WEAK_MIN_ALIGNED and ratio >= WEAK_RATIO and best.bands >= 2:
            strength = "weak"
        else:
            return RecognitionResult(Status.NO_MATCH, "local", raw_score=float(best.aligned))
        meta = self.lookup(best.track_idx)
        if meta is None:
            return RecognitionResult(Status.NO_MATCH, "local", raw_score=float(best.aligned),
                                     error="index entry without library metadata")
        cand = Candidate(
            artist=meta.get("artist") or "Unknown Artist",
            title=meta.get("title") or "Unknown Title",
            version=meta.get("version"),
            external_ids={"local": meta["id"]},
            track_offset_ms=best.offset_ms,
            score=float(best.aligned),
            strength=strength,
            duration_ms=meta.get("duration_ms"),
            extra={"aligned": best.aligned, "raw": best.raw, "second": second, "bands": best.bands,
                   "query_hashes": best.query_hashes},
        )
        return RecognitionResult(Status.MATCH, "local", [cand], raw_score=float(best.aligned),
                                 provenance="local fingerprint index")

    async def health(self) -> dict[str, Any]:
        return {"ok": True, "index_entries": self.index.size()}

    async def close(self) -> None:
        return None
