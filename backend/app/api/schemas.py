from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ScanRequest(BaseModel):
    mode: Literal["fast", "deep", "hunter"] = "deep"
    providers: list[str] | None = None


class ImportPathRequest(BaseModel):
    path: str = Field(min_length=1, max_length=4096)
    title: str | None = Field(default=None, max_length=500)
    dj: str | None = Field(default=None, max_length=300)
    copy_file: bool = True


class ImportUrlRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)


class IndexRequest(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=100)


class CorrectionRequest(BaseModel):
    action: Literal["confirm", "reject", "edit"]
    artist: str | None = Field(default=None, max_length=500)
    title: str | None = Field(default=None, max_length=500)
    version: str | None = Field(default=None, max_length=300)
    version_verified: bool | None = None


class ManualOccurrenceRequest(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    artist: str = Field(min_length=1, max_length=500)
    title: str = Field(min_length=1, max_length=500)
    version: str | None = Field(default=None, max_length=300)


class UnknownPatch(BaseModel):
    notes: str | None = Field(default=None, max_length=10_000)
    watchlist: bool | None = None
    favorite: bool | None = None
    status: Literal["unresolved", "possible_alternate_version", "possible_unreleased", "verified_unreleased"] | None = None


class ProviderSettingsPatch(BaseModel):
    name: Literal["local", "shazam", "musicbrainz"]
    enabled: bool | None = None
    accepted_terms: bool | None = None
    min_interval_s: float | None = Field(default=None, ge=3.0, le=120.0)


class PlaylistCreate(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    kind: Literal["manual", "smart"] = "manual"
    rules: dict | None = None


class PlaylistPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    rules: dict | None = None


class PlaylistAdd(BaseModel):
    recording_ids: list[str] | None = Field(default=None, max_length=20_000)
    unknown_ids: list[str] | None = Field(default=None, max_length=5_000)
    set_id: str | None = None
    statuses: list[Literal["confirmed", "likely", "manual", "possible", "conflict", "unknown"]] | None = None
    dedupe: bool = True


class PlaylistMove(BaseModel):
    item_id: str
    after_item_id: str | None = None


class SmartPreview(BaseModel):
    rules: dict


class TrackPatch(BaseModel):
    favorite: bool | None = None
    prepool: bool | None = None
    reviewed: bool | None = None
    tags: list[str] | None = Field(default=None, max_length=50)
    notes: str | None = Field(default=None, max_length=10_000)


class YouTubeClientConfig(BaseModel):
    client_id: str = Field(min_length=10, max_length=300)
    client_secret: str | None = Field(default=None, max_length=300)


class PushRequest(BaseModel):
    provider: Literal["youtube"] = "youtube"
    target_playlist_id: str | None = Field(default=None, max_length=128)
    privacy: Literal["private", "unlisted", "public"] = "private"
    accept_likely: bool = True
    title: str | None = Field(default=None, max_length=150)


class ReviewChoice(BaseModel):
    video_id: str | None = Field(default=None, max_length=64)  # None = skip


class WatchlistSettings(BaseModel):
    enabled: bool | None = None
    interval_hours: int | None = Field(default=None, ge=1, le=24 * 90)
    max_jobs_per_run: int | None = Field(default=None, ge=1, le=100)
    mode: Literal["fast", "deep", "hunter"] | None = None
