"""Index the user's legitimately owned music files into the local fingerprint catalog.
Files are only read, never modified."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select

from app.audio.ffmpeg import FFmpegError, probe, stream_pcm
from app.audio.hashing import sha256_file
from app.core.context import AppContext
from app.db.models import MusicLibraryEntry
from app.library.recordings import get_or_create_recording
from app.metadata.normalize import parse_artist_title, split_version
from app.recognition.fingerprint import SR, fingerprint_stream

log = logging.getLogger(__name__)
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".aiff", ".aif", ".ogg", ".opus", ".wma", ".alac"}


@dataclass
class IndexReport:
    added: int = 0
    skipped: int = 0
    failed: int = 0
    errors: list[str] | None = None


def iter_audio_files(paths: Iterable[str | Path]) -> Iterable[Path]:
    for p in paths:
        p = Path(p)
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and f.suffix.lower() in AUDIO_EXTS and not f.name.startswith("."):
                    yield f
        elif p.is_file() and p.suffix.lower() in AUDIO_EXTS:
            yield p


def _meta_from(path: Path, tags: dict[str, str]) -> dict:
    artist = tags.get("artist") or tags.get("album_artist")
    title = tags.get("title")
    if not title:
        a, t = parse_artist_title(path.stem)
        artist = artist or a
        title = t
    base, version = split_version(title or path.stem)
    year = None
    for k in ("date", "year", "originaldate"):
        if tags.get(k) and tags[k][:4].isdigit():
            year = int(tags[k][:4])
            break
    bpm = None
    for k in ("tbpm", "bpm"):
        try:
            bpm = float(tags[k]) if tags.get(k) else None
        except ValueError:
            bpm = None
        if bpm:
            break
    return {"artist": artist, "title": base, "version": version, "album": tags.get("album"),
            "label": tags.get("publisher") or tags.get("label") or tags.get("organization"), "year": year,
            "bpm": bpm, "key": tags.get("initialkey") or tags.get("tkey") or tags.get("key")}


def index_files(ctx: AppContext, paths: Iterable[str | Path], progress: Callable[[int, Path], None] | None = None
                ) -> IndexReport:
    rep = IndexReport(errors=[])
    for i, f in enumerate(iter_audio_files(paths)):
        if progress:
            progress(i, f)
        try:
            digest = sha256_file(f)
            with ctx.session() as s:
                if s.scalar(select(MusicLibraryEntry.id).where(MusicLibraryEntry.sha256 == digest)):
                    rep.skipped += 1
                    continue
            info = probe(f)
            meta = _meta_from(f, info.tags)
            h, t = fingerprint_stream(stream_pcm(f, sr=SR, block_s=30.0))
            with ctx.session() as s:
                next_idx = (s.scalar(select(func.max(MusicLibraryEntry.fp_idx))) or 0) + 1
                rec = get_or_create_recording(
                    s, artist=meta["artist"] or "Unknown Artist", title=meta["title"] or f.stem,
                    version=meta["version"], provider_ids={}, extra={
                        "label": meta["label"], "year": meta["year"], "duration_ms": info.duration_ms,
                        "bpm": meta["bpm"], "key": meta["key"]}, provenance_source="file tags")
                e = MusicLibraryEntry(fp_idx=next_idx, path=str(f.resolve()), sha256=digest,
                                      duration_ms=info.duration_ms, recording_id=rec.id, fingerprinted=True,
                                      hash_count=int(len(h)), **meta)
                s.add(e)
                s.flush()
                ctx.index.add(next_idx, h, t)
                ctx.index.flush()
            rep.added += 1
        except (FFmpegError, OSError, ValueError) as ex:
            rep.failed += 1
            rep.errors.append(f"{f.name}: {ex}")
            log.warning("index failed for %s: %s", f, ex)
    ctx.invalidate_library_cache()
    return rep
