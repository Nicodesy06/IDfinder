"""Import audio into the app: hash, probe, dedupe, register as DJ set."""

from __future__ import annotations

import shutil
from pathlib import Path

from sqlalchemy import select

from app.audio.ffmpeg import probe
from app.audio.hashing import sha256_file
from app.core.context import AppContext
from app.db.models import AudioAsset, DJSet, Source
from app.metadata.normalize import parse_artist_title

ALLOWED_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".aiff", ".aif", ".ogg", ".opus", ".webm", ".mp4"}


def import_file(ctx: AppContext, path: str | Path, copy: bool = True, title: str | None = None,
                dj: str | None = None, source_url: str | None = None, original_name: str | None = None) -> str:
    """Register a local file as a DJ set. Originals are never modified. Returns set id."""
    p = Path(path)
    name = original_name or p.name
    if Path(name).suffix.lower() not in ALLOWED_EXTS:
        raise ValueError(f"unsupported file type: {Path(name).suffix}")
    info = probe(p)  # validates it is real audio before anything is stored
    digest = sha256_file(p)
    with ctx.session() as s:
        asset = s.scalar(select(AudioAsset).where(AudioAsset.sha256 == digest))
        if asset is None:
            if copy:
                dest = ctx.settings.assets_dir / digest[:2] / f"{digest}{Path(name).suffix.lower()}"
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    tmp = dest.with_suffix(dest.suffix + ".part")
                    shutil.copyfile(p, tmp)
                    tmp.replace(dest)
                stored = str(dest)
            else:
                stored = str(p.resolve())
            asset = AudioAsset(sha256=digest, path=stored, is_copy=copy, original_name=name,
                               size_bytes=p.stat().st_size, duration_ms=info.duration_ms, codec=info.codec,
                               sample_rate=info.sample_rate, channels=info.channels, format_name=info.format_name,
                               tags=info.tags)
            s.add(asset)
            s.flush()
        src = Source(kind="url" if source_url else "file", url=source_url, canonical_url=source_url,
                     title=title or info.tags.get("title"), uploader=dj or info.tags.get("artist"),
                     meta={"original_name": name}, asset_id=asset.id)
        s.add(src)
        s.flush()
        if not title:
            a, t = parse_artist_title(Path(name).stem)
            title = info.tags.get("title") or t
            dj = dj or info.tags.get("artist") or a
        st = DJSet(title=title, dj=dj, source_id=src.id, asset_id=asset.id)
        s.add(st)
        s.flush()
        return st.id
