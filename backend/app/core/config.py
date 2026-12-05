"""Runtime configuration. Data lives in the OS app-data dir, never next to the executable."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from platformdirs import user_data_dir

APP_NAME = "DJIDHunter"


def _env_bool(name: str, default: bool = False) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 8765
    auth_token: str | None = None
    cors_origins: list[str] = field(default_factory=list)
    max_upload_bytes: int = 4 * 1024**3  # 4 GiB: long sets in WAV/FLAC
    run_worker: bool = True

    @property
    def db_path(self) -> Path:
        return self.data_dir / "djih.sqlite3"

    @property
    def db_url(self) -> str:
        return f"sqlite:///{self.db_path}"

    @property
    def assets_dir(self) -> Path:
        return self.data_dir / "assets"

    @property
    def peaks_dir(self) -> Path:
        return self.data_dir / "peaks"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "fpindex"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.assets_dir, self.peaks_dir, self.index_dir, self.tmp_dir,
                  self.exports_dir, self.backups_dir):
            d.mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    data_dir = Path(os.environ.get("DJIH_DATA_DIR") or user_data_dir(APP_NAME, appauthor=False))
    origins = [o.strip() for o in os.environ.get("DJIH_CORS_ORIGINS", "").split(",") if o.strip()]
    s = Settings(
        data_dir=data_dir,
        host=os.environ.get("DJIH_HOST", "127.0.0.1"),
        port=int(os.environ.get("DJIH_PORT", "8765")),
        auth_token=os.environ.get("DJIH_AUTH_TOKEN") or None,
        cors_origins=origins,
        run_worker=_env_bool("DJIH_RUN_WORKER", True),
    )
    s.ensure_dirs()
    return s


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
