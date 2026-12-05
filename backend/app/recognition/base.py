"""Provider contracts. Every recognizer returns a RecognitionResult; no provider fakes results."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

import numpy as np


class Status(StrEnum):
    MATCH = "MATCH"
    NO_MATCH = "NO_MATCH"
    RATE_LIMITED = "RATE_LIMITED"
    TRANSIENT_ERROR = "TRANSIENT_ERROR"
    UNSUPPORTED = "UNSUPPORTED"


@dataclass
class Candidate:
    artist: str
    title: str
    version: str | None = None
    external_ids: dict[str, str] = field(default_factory=dict)
    track_offset_ms: int | None = None  # position inside the original track, only if really provided
    score: float | None = None  # raw provider score (not a probability)
    strength: str = "strong"  # strong | weak  (provider-specific decision rule)
    isrc: str | None = None
    label: str | None = None
    year: int | None = None
    duration_ms: int | None = None
    artwork_url: str | None = None
    links: dict[str, str] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items()}

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Candidate:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class RecognitionResult:
    status: Status
    provider: str
    candidates: list[Candidate] = field(default_factory=list)
    raw_score: float | None = None
    error: str | None = None
    retry_after_s: float | None = None
    provenance: str = ""


@dataclass
class Sample:
    """A PCM excerpt already mapped to the original timeline."""

    pcm: np.ndarray  # float32 mono
    sr: int
    start_ms: int  # on original asset timeline
    duration_ms: int
    transform: str = "none"
    asset_sha256: str = ""


@dataclass
class Capabilities:
    name: str
    version: str
    external: bool  # sends data over network
    returns_offset: bool
    sample_rate: int
    preferred_window_ms: int
    catalog: str  # "local" | "shazam" | "acoustid"...
    experimental: bool = False


@runtime_checkable
class RecognitionProvider(Protocol):
    @property
    def capabilities(self) -> Capabilities: ...

    async def recognize(self, sample: Sample, context: dict[str, Any] | None = None) -> RecognitionResult: ...

    async def health(self) -> dict[str, Any]: ...

    async def close(self) -> None: ...
