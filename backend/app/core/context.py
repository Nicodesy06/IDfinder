"""Application context: settings, DB, fingerprint index and provider registry."""

from __future__ import annotations

import threading
from typing import Any

from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.db.models import MusicLibraryEntry, SettingKV
from app.db.session import get_sessionmaker, migrate, session_scope
from app.recognition.base import RecognitionProvider
from app.recognition.fingerprint import LandmarkIndex
from app.recognition.local_provider import LocalFingerprintProvider
from app.recognition.shazam_provider import ShazamIOProvider

DEFAULT_PROVIDER_SETTINGS: dict[str, Any] = {
    "local": {"enabled": True},
    # Experimental external providers are OFF until the user explicitly opts in.
    "shazam": {"enabled": False, "accepted_terms": False, "min_interval_s": 6.0},
    # Metadata only (artist/title/ISRC text). Off by default so local-only mode makes no network calls.
    "musicbrainz": {"enabled": False},
}


class AppContext:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.settings.ensure_dirs()
        migrate(self.settings.db_url)
        self.index = LandmarkIndex(self.settings.index_dir)
        self._meta_cache: dict[int, dict[str, Any]] = {}
        self._lock = threading.RLock()
        self._providers: dict[str, RecognitionProvider] = {}

    # --- DB helpers -------------------------------------------------------------
    def session(self):
        return session_scope(self.settings.db_url)

    @property
    def sessionmaker(self):
        return get_sessionmaker(self.settings.db_url)

    def get_kv(self, key: str, default: Any = None) -> Any:
        with self.session() as s:
            row = s.get(SettingKV, key)
            return row.value if row else default

    def set_kv(self, key: str, value: Any) -> None:
        with self.session() as s:
            row = s.get(SettingKV, key)
            if row:
                row.value = value
            else:
                s.add(SettingKV(key=key, value=value))

    def provider_settings(self) -> dict[str, Any]:
        stored = self.get_kv("providers", {}) or {}
        out = {}
        for k, v in DEFAULT_PROVIDER_SETTINGS.items():
            out[k] = {**v, **(stored.get(k) or {})}
        return out

    # --- library metadata lookup for the local index ---------------------------------
    def library_lookup(self, fp_idx: int) -> dict[str, Any] | None:
        with self._lock:
            if fp_idx in self._meta_cache:
                return self._meta_cache[fp_idx]
        with self.session() as s:
            e = s.scalar(select(MusicLibraryEntry).where(MusicLibraryEntry.fp_idx == fp_idx))
            if e is None:
                return None
            meta = {"id": e.id, "artist": e.artist, "title": e.title, "version": e.version,
                    "duration_ms": e.duration_ms, "recording_id": e.recording_id}
        with self._lock:
            self._meta_cache[fp_idx] = meta
        return meta

    def invalidate_library_cache(self) -> None:
        with self._lock:
            self._meta_cache.clear()

    # --- providers -----------------------------------------------------------------
    def enabled_providers(self) -> list[str]:
        ps = self.provider_settings()
        out = []
        if ps["local"]["enabled"]:
            out.append("local")
        sh = ps["shazam"]
        if sh["enabled"] and sh["accepted_terms"] and ShazamIOProvider.available()[0]:
            out.append("shazam")
        return out

    def get_provider(self, name: str) -> RecognitionProvider:
        with self._lock:
            if name not in self._providers:
                if name == "local":
                    self._providers[name] = LocalFingerprintProvider(self.index, self.library_lookup)
                elif name == "shazam":
                    interval = float(self.provider_settings()["shazam"].get("min_interval_s", 6.0))
                    self._providers[name] = ShazamIOProvider(min_interval_s=max(3.0, interval))
                else:
                    raise KeyError(name)
            return self._providers[name]

    def apply_provider_interval(self, name: str, seconds: float) -> None:
        with self._lock:
            p = self._providers.get(name)
            if p is not None and hasattr(p, "min_interval_s"):
                p.min_interval_s = max(3.0, float(seconds))

    def musicbrainz(self):
        from app.metadata.musicbrainz import MusicBrainzClient

        with self._lock:
            if getattr(self, "_mb", None) is None:
                self._mb = MusicBrainzClient(self.settings.data_dir / "cache" / "musicbrainz")
            return self._mb

    def register_provider(self, name: str, provider: RecognitionProvider) -> None:
        """Used by tests to inject mocks."""
        with self._lock:
            self._providers[name] = provider
