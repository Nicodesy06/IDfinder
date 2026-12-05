"""Import track lists from Rekordbox XML, M3U/M3U8 and CSV. Read-only: never touches Rekordbox's DB or user files.
Entries whose audio file exists can optionally be fingerprinted into the local catalog."""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse
from xml.etree import ElementTree as ET  # noqa: S405 - parsed with forbidden DTD/entities below

from sqlalchemy import select

from app.core.context import AppContext
from app.db.models import MusicLibraryEntry
from app.library.recordings import get_or_create_recording
from app.metadata.normalize import parse_artist_title, split_version


@dataclass
class ListTrack:
    artist: str | None
    title: str
    version: str | None = None
    album: str | None = None
    label: str | None = None
    year: int | None = None
    bpm: float | None = None
    key: str | None = None
    duration_ms: int | None = None
    path: str | None = None
    extra: dict = field(default_factory=dict)


def _int(v) -> int | None:
    try:
        return int(str(v)[:4]) if v not in (None, "") else None
    except ValueError:
        return None


def _float(v) -> float | None:
    try:
        f = float(v)
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


def parse_rekordbox_xml(data: bytes) -> list[ListTrack]:
    if b"<!DOCTYPE" in data[:2048] or b"<!ENTITY" in data:
        raise ValueError("DTD/entities are not allowed in Rekordbox XML")
    root = ET.fromstring(data)  # noqa: S314 - DTD/entities rejected above
    out = []
    for t in root.iter("TRACK"):
        name = t.get("Name")
        if not name:  # playlist node references have only Key
            continue
        base, version = split_version(name)
        mix = t.get("Mix")
        loc = t.get("Location")
        path = None
        if loc and loc.startswith("file://"):
            u = urlparse(loc)
            path = unquote(u.path)
            if len(path) > 2 and path[0] == "/" and path[2] == ":":  # file://localhost/C:/...
                path = path[1:]
        out.append(ListTrack(artist=t.get("Artist") or None, title=base, version=version or mix or None,
                             album=t.get("Album") or None, label=t.get("Label") or None, year=_int(t.get("Year")),
                             bpm=_float(t.get("AverageBpm")), key=t.get("Tonality") or None,
                             duration_ms=int(float(t.get("TotalTime") or 0) * 1000) or None, path=path))
    return out


def parse_m3u(text: str, base_dir: Path | None = None) -> list[ListTrack]:
    out = []
    pending: tuple[int | None, str | None] = (None, None)
    for line in text.splitlines():
        line = line.strip().lstrip("\ufeff")
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            info = line[8:]
            dur, _, label = info.partition(",")
            pending = (_int(dur.split()[0]) if dur.strip().lstrip("-").isdigit() else None, label.strip() or None)
            continue
        if line.startswith("#"):
            continue
        p = Path(line)
        if base_dir and not p.is_absolute():
            p = base_dir / p
        label = pending[1] or p.stem
        artist, title = parse_artist_title(label)
        base, version = split_version(title)
        out.append(ListTrack(artist=artist, title=base, version=version,
                             duration_ms=pending[0] * 1000 if pending[0] and pending[0] > 0 else None, path=str(p)))
        pending = (None, None)
    return out


def parse_csv(text: str) -> list[ListTrack]:
    rd = csv.DictReader(io.StringIO(text))
    cols = {c.lower().strip(): c for c in (rd.fieldnames or [])}

    def g(row, *names):
        for n in names:
            if n in cols and row.get(cols[n]):
                return row[cols[n]].strip()
        return None

    out = []
    for row in rd:
        title = g(row, "title", "track", "name", "track name")
        artist = g(row, "artist", "artists", "artist name")
        if not title:
            full = g(row, "track", "song")
            if not full:
                continue
            artist, title = parse_artist_title(full)
        base, version = split_version(title)
        out.append(ListTrack(artist=artist, title=base, version=g(row, "version", "mix") or version,
                             label=g(row, "label"), year=_int(g(row, "year", "release date")),
                             bpm=_float(g(row, "bpm", "tempo")), key=g(row, "key"), album=g(row, "album")))
    return out


def import_list(ctx: AppContext, tracks: list[ListTrack], source: str, fingerprint_existing: bool = False) -> dict:
    added = skipped = fingerprinted = 0
    to_fp: list[Path] = []
    with ctx.session() as s:
        for t in tracks:
            key = "list:" + hashlib.sha256(
                f"{source}|{t.artist}|{t.title}|{t.version}|{t.path}".encode()).hexdigest()[:56]
            if s.scalar(select(MusicLibraryEntry.id).where(MusicLibraryEntry.sha256 == key)):
                skipped += 1
                continue
            rec = get_or_create_recording(s, t.artist or "Unknown Artist", t.title, t.version, {}, extra={
                "label": t.label, "year": t.year, "bpm": t.bpm, "key": t.key, "duration_ms": t.duration_ms},
                provenance_source=source)
            s.add(MusicLibraryEntry(path=t.path or "", sha256=key, artist=t.artist, title=t.title, version=t.version,
                                    album=t.album, label=t.label, year=t.year, bpm=t.bpm, key=t.key,
                                    duration_ms=t.duration_ms, recording_id=rec.id, source=source))
            added += 1
            if fingerprint_existing and t.path and Path(t.path).is_file():
                to_fp.append(Path(t.path))
    if to_fp:
        from app.library.indexer import index_files

        fingerprinted = index_files(ctx, to_fp).added
    return {"added": added, "skipped": skipped, "fingerprinted": fingerprinted, "total": len(tracks)}
