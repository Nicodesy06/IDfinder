"""SQLAlchemy 2 models. Times are integer milliseconds on the original asset timeline; UTC datetimes."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def new_id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON}


class AudioAsset(Base):
    __tablename__ = "audio_assets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    path: Mapped[str] = mapped_column(Text)
    is_copy: Mapped[bool] = mapped_column(Boolean, default=True)  # False = user-owned reference, never deleted
    original_name: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)
    codec: Mapped[str | None] = mapped_column(String(64))
    sample_rate: Mapped[int | None] = mapped_column(Integer)
    channels: Mapped[int | None] = mapped_column(Integer)
    format_name: Mapped[str | None] = mapped_column(String(128))
    tags: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    peaks_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(32))  # file | url
    url: Mapped[str | None] = mapped_column(Text)
    canonical_url: Mapped[str | None] = mapped_column(Text, index=True)
    platform: Mapped[str | None] = mapped_column(String(32))
    title: Mapped[str | None] = mapped_column(Text)
    uploader: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # untrusted data, never instructions
    asset_id: Mapped[str | None] = mapped_column(ForeignKey("audio_assets.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DJSet(Base):
    __tablename__ = "dj_sets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(Text)
    dj: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.id"))
    asset_id: Mapped[str | None] = mapped_column(ForeignKey("audio_assets.id"), index=True)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    asset: Mapped[AudioAsset | None] = relationship()
    source: Mapped[Source | None] = relationship()


class ScanJob(Base):
    __tablename__ = "scan_jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    set_id: Mapped[str] = mapped_column(ForeignKey("dj_sets.id"), index=True)
    mode: Mapped[str] = mapped_column(String(16))  # fast | deep | hunter
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    # queued | running | paused | rate_limited | completed | failed | cancelled
    phase: Mapped[str] = mapped_column(String(32), default="pending")
    pass_index: Mapped[int] = mapped_column(Integer, default=0)
    providers: Mapped[list[Any]] = mapped_column(JSON, default=list)
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    counters: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    external_budget: Mapped[int] = mapped_column(Integer, default=0)
    external_used: Mapped[int] = mapped_column(Integer, default=0)
    pipeline_version: Mapped[str] = mapped_column(String(16))
    requested_action: Mapped[str | None] = mapped_column(String(16))  # pause | cancel
    lease_owner: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    dj_set: Mapped[DJSet] = relationship()


class ScanWindow(Base):
    __tablename__ = "scan_windows"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("scan_jobs.id", ondelete="CASCADE"), index=True)
    pass_name: Mapped[str] = mapped_column(String(24))
    start_ms: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)
    transform: Mapped[str] = mapped_column(String(64), default="none")
    provider: Mapped[str] = mapped_column(String(32))
    priority: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|done|error|skipped
    result_status: Mapped[str | None] = mapped_column(String(24))
    attempt_id: Mapped[str | None] = mapped_column(ForeignKey("recognition_attempts.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (
        UniqueConstraint("job_id", "start_ms", "duration_ms", "transform", "provider", name="uq_window"),
        Index("ix_window_pending", "job_id", "status", "priority"),
    )


class RecognitionAttempt(Base):
    """Immutable record of one provider query; doubles as cache."""

    __tablename__ = "recognition_attempts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    asset_sha256: Mapped[str] = mapped_column(String(64))
    start_ms: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)
    transform: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(32))
    provider_version: Mapped[str] = mapped_column(String(32))
    pipeline_version: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(24))  # MATCH|NO_MATCH|RATE_LIMITED|TRANSIENT_ERROR|UNSUPPORTED
    candidates: Mapped[list[Any]] = mapped_column(JSON, default=list)
    raw_score: Mapped[float | None] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    __table_args__ = (
        Index("ix_attempt_cache", "asset_sha256", "start_ms", "duration_ms", "transform", "provider",
              "provider_version", "pipeline_version"),
    )


class Recording(Base):
    __tablename__ = "recordings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    artist: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    version: Mapped[str | None] = mapped_column(Text)
    norm_key: Mapped[str] = mapped_column(Text, index=True)
    isrc: Mapped[str | None] = mapped_column(String(16), index=True)
    mbid: Mapped[str | None] = mapped_column(String(36))
    label: Mapped[str | None] = mapped_column(Text)
    year: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    bpm: Mapped[float | None] = mapped_column(Float)
    key: Mapped[str | None] = mapped_column(String(8))
    genre: Mapped[str | None] = mapped_column(Text)
    artwork_url: Mapped[str | None] = mapped_column(Text)
    external_ids: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # provider -> id
    links: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    provenance: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # field -> source
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    prepool: Mapped[bool] = mapped_column(Boolean, default=False)  # non-destructive blacklist
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    tags: Mapped[list[Any]] = mapped_column(JSON, default=list)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class TrackOccurrence(Base):
    __tablename__ = "track_occurrences"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    set_id: Mapped[str] = mapped_column(ForeignKey("dj_sets.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("scan_jobs.id"))
    recording_id: Mapped[str] = mapped_column(ForeignKey("recordings.id"), index=True)
    first_evidence_ms: Mapped[int] = mapped_column(Integer)
    last_evidence_ms: Mapped[int] = mapped_column(Integer)
    est_start_ms: Mapped[int] = mapped_column(Integer)
    est_end_ms: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))  # confirmed|likely|possible|conflict|manual|rejected
    evidence_count: Mapped[int] = mapped_column(Integer, default=0)
    independent_evidence: Mapped[int] = mapped_column(Integer, default=0)
    providers: Mapped[list[Any]] = mapped_column(JSON, default=list)
    explanation: Mapped[str | None] = mapped_column(Text)
    version_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    alternatives: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    recording: Mapped[Recording] = relationship()


class RecognitionEvidence(Base):
    __tablename__ = "recognition_evidence"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("scan_jobs.id", ondelete="CASCADE"), index=True)
    set_id: Mapped[str] = mapped_column(ForeignKey("dj_sets.id"), index=True)
    attempt_id: Mapped[str] = mapped_column(ForeignKey("recognition_attempts.id"))
    occurrence_id: Mapped[str | None] = mapped_column(ForeignKey("track_occurrences.id"), index=True)
    recording_id: Mapped[str] = mapped_column(ForeignKey("recordings.id"))
    provider: Mapped[str] = mapped_column(String(32))
    window_start_ms: Mapped[int] = mapped_column(Integer)
    window_duration_ms: Mapped[int] = mapped_column(Integer)
    transform: Mapped[str] = mapped_column(String(64), default="none")
    track_offset_ms: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[float | None] = mapped_column(Float)
    strength: Mapped[str] = mapped_column(String(8), default="strong")  # strong | weak
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class UnknownRegion(Base):
    __tablename__ = "unknown_regions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    set_id: Mapped[str] = mapped_column(ForeignKey("dj_sets.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("scan_jobs.id"))
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), default="unresolved")
    # unresolved | possible_alternate_version | possible_unreleased | verified_unreleased | identified
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    transforms_tried: Mapped[list[Any]] = mapped_column(JSON, default=list)
    best_fragment_ms: Mapped[int | None] = mapped_column(Integer)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    watchlist: Mapped[bool] = mapped_column(Boolean, default=False)
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text)
    identified_recording_id: Mapped[str | None] = mapped_column(ForeignKey("recordings.id"))
    first_attempt_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    cluster_id: Mapped[str | None] = mapped_column(String(32), index=True)  # cross-set "same unknown" hint
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class UserCorrection(Base):
    __tablename__ = "user_corrections"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    set_id: Mapped[str] = mapped_column(ForeignKey("dj_sets.id"), index=True)
    occurrence_id: Mapped[str | None] = mapped_column(ForeignKey("track_occurrences.id"))
    action: Mapped[str] = mapped_column(String(32))  # confirm|reject|edit|add
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MusicLibraryEntry(Base):
    """User's own music files. Indexed into the local fingerprint catalog. Never modified."""

    __tablename__ = "library_entries"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    fp_idx: Mapped[int | None] = mapped_column(Integer, unique=True)
    path: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    artist: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    version: Mapped[str | None] = mapped_column(Text)
    album: Mapped[str | None] = mapped_column(Text)
    label: Mapped[str | None] = mapped_column(Text)
    year: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    bpm: Mapped[float | None] = mapped_column(Float)
    key: Mapped[str | None] = mapped_column(String(8))
    recording_id: Mapped[str | None] = mapped_column(ForeignKey("recordings.id"))
    fingerprinted: Mapped[bool] = mapped_column(Boolean, default=False)
    hash_count: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(32), default="folder")  # folder|rekordbox|m3u|csv
    status: Mapped[str] = mapped_column(String(24), default="owned")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SettingKV(Base):
    __tablename__ = "settings_kv"
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Playlist(Base):
    """Universal Playlist (platform independent) or Smart Collection (kind='smart', rules evaluated live)."""

    __tablename__ = "playlists"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16), default="manual")  # manual | smart
    rules: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class PlaylistItem(Base):
    __tablename__ = "playlist_items"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    playlist_id: Mapped[str] = mapped_column(ForeignKey("playlists.id", ondelete="CASCADE"))
    position: Mapped[float] = mapped_column(Float)  # sparse ordering; renumbered on demand
    recording_id: Mapped[str | None] = mapped_column(ForeignKey("recordings.id"))
    unknown_id: Mapped[str | None] = mapped_column(ForeignKey("unknown_regions.id"))
    set_id: Mapped[str | None] = mapped_column(ForeignKey("dj_sets.id"))
    timestamp_ms: Mapped[int | None] = mapped_column(Integer)
    preferred_version: Mapped[str | None] = mapped_column(Text)  # e.g. prefer Extended for playlists
    note: Mapped[str | None] = mapped_column(Text)
    mappings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # provider -> {id, status, checked_at}
    added_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (Index("ix_pli_order", "playlist_id", "position"),)


class CatalogMapping(Base):
    """Recording -> external catalog item (e.g. YouTube video) with provenance; reused across playlists."""

    __tablename__ = "catalog_mappings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    recording_id: Mapped[str] = mapped_column(ForeignKey("recordings.id"), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str | None] = mapped_column(String(128))
    match: Mapped[str] = mapped_column(String(16))  # exact | likely | alternative | missing | manual
    score: Mapped[float | None] = mapped_column(Float)
    title: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    candidates: Mapped[list[Any]] = mapped_column(JSON, default=list)
    available: Mapped[bool | None] = mapped_column(Boolean)
    checked_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (UniqueConstraint("recording_id", "provider", name="uq_mapping"),)


class PlaylistJob(Base):
    __tablename__ = "playlist_jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    playlist_id: Mapped[str] = mapped_column(ForeignKey("playlists.id"))
    provider: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24), default="queued")
    # queued|running|paused|quota_exhausted|auth_expired|needs_review|completed|partial|failed|cancelled
    external_playlist_id: Mapped[str | None] = mapped_column(String(128))
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    counters: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    retry_at: Mapped[datetime | None] = mapped_column(DateTime)
    requested_action: Mapped[str | None] = mapped_column(String(16))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class PlaylistJobItem(Base):
    __tablename__ = "playlist_job_items"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("playlist_jobs.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    recording_id: Mapped[str | None] = mapped_column(ForeignKey("recordings.id"))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    # pending|resolved|added|missing|needs_review|skipped|error|uncertain
    external_id: Mapped[str | None] = mapped_column(String(128))
    remote_item_id: Mapped[str | None] = mapped_column(String(128))
    tries: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (Index("ix_pji_order", "job_id", "status", "position"),)
