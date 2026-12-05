"""Tracklist exports. CSV cells are neutralised against formula injection."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import asdict, dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import DJSet, MusicLibraryEntry, Recording, TrackOccurrence, UnknownRegion

FORMATS = {"txt", "csv", "json", "md", "cue", "m3u8", "soundiiz", "youtube"}
SHOWN = ("confirmed", "likely", "manual", "possible", "conflict")


@dataclass
class Row:
    kind: str  # track | unknown
    start_ms: int
    end_ms: int
    status: str
    artist: str
    title: str
    version: str | None
    label: str | None
    year: int | None
    bpm: float | None
    key: str | None
    isrc: str | None
    first_evidence_ms: int | None
    last_evidence_ms: int | None
    evidence: int
    providers: str
    explanation: str
    occurrence_id: str | None = None
    unknown_id: str | None = None
    recording_id: str | None = None
    version_note: str | None = None


def fmt_ts(ms: int) -> str:
    s = max(0, ms) // 1000
    h, m, sec = s // 3600, (s % 3600) // 60, s % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def tracklist_rows(s: Session, set_id: str, include_possible: bool = True) -> list[Row]:
    rows: list[Row] = []
    q = select(TrackOccurrence, Recording).join(Recording).where(TrackOccurrence.set_id == set_id)
    for o, r in s.execute(q).all():
        if o.status == "rejected" or (o.status not in SHOWN):
            continue
        if not include_possible and o.status in ("possible", "conflict"):
            continue
        rows.append(Row("track", o.est_start_ms, o.est_end_ms, o.status, r.artist, r.title, r.version, r.label,
                        r.year, r.bpm, r.key, r.isrc, o.first_evidence_ms, o.last_evidence_ms, o.evidence_count,
                        ",".join(o.providers or []), o.explanation or "", occurrence_id=o.id, recording_id=r.id,
                        version_note=None if o.version_verified else "exact played version unverified"))
    for u in s.scalars(select(UnknownRegion).where(UnknownRegion.set_id == set_id,
                                                   UnknownRegion.status != "identified")):
        rows.append(Row("unknown", u.start_ms, u.end_ms, "unknown", "ID", "ID", None, None, None, None, None, None,
                        None, None, u.attempts, "", f"{u.attempts} attempt(s); status {u.status}", unknown_id=u.id))
    rows.sort(key=lambda x: (x.start_ms, x.kind != "track"))
    return rows


def _safe_cell(v: object) -> str:
    s = "" if v is None else str(v)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def _name(r: Row) -> str:
    t = r.title + (f" ({r.version})" if r.version else "")
    return f"{r.artist} - {t}"


def export_set(s: Session, set_id: str, fmt: str) -> tuple[str, str, str]:
    """Returns (content, mime, filename)."""
    if fmt not in FORMATS:
        raise ValueError(f"unknown format {fmt}")
    st = s.get(DJSet, set_id)
    if st is None:
        raise KeyError(set_id)
    rows = tracklist_rows(s, set_id)
    base = "".join(c if c.isalnum() or c in " -_" else "_" for c in (st.title or "set"))[:80].strip() or "set"
    head = f"{st.dj + ' - ' if st.dj else ''}{st.title}"
    if fmt in ("txt", "youtube"):
        lines = [head, ""] if fmt == "txt" else []
        for r in rows:
            mark = "" if r.status in ("confirmed", "manual") else f" [{r.status}]"
            lines.append(f"{fmt_ts(r.start_ms)} {_name(r) if r.kind == 'track' else 'ID - ID'}{mark if fmt == 'txt' else ''}")
        return "\n".join(lines) + "\n", "text/plain", f"{base}.txt"
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        cols = ["start", "end", "status", "artist", "title", "version", "label", "year", "bpm", "key", "isrc",
                "evidence", "providers", "explanation", "version_note"]
        w.writerow(cols)
        for r in rows:
            w.writerow([_safe_cell(x) for x in (fmt_ts(r.start_ms), fmt_ts(r.end_ms), r.status, r.artist, r.title,
                                                r.version, r.label, r.year, r.bpm, r.key, r.isrc, r.evidence,
                                                r.providers, r.explanation, r.version_note)])
        return buf.getvalue(), "text/csv", f"{base}.csv"
    if fmt == "json":
        return json.dumps({"set": {"id": st.id, "title": st.title, "dj": st.dj},
                           "tracklist": [asdict(r) for r in rows]}, indent=2), "application/json", f"{base}.json"
    if fmt == "md":
        out = [f"# {head}", "", "| Time | Track | Status |", "|---|---|---|"]
        for r in rows:
            name = _name(r) if r.kind == "track" else "ID - ID"
            out.append(f"| {fmt_ts(r.start_ms)} | {name.replace('|', '/')} | {r.status} |")
        return "\n".join(out) + "\n", "text/markdown", f"{base}.md"
    if fmt == "cue":
        out = [f'PERFORMER "{(st.dj or "").replace(chr(34), "")}"', f'TITLE "{st.title.replace(chr(34), "")}"',
               'FILE "set" MP3']
        for i, r in enumerate([r for r in rows], 1):
            ms = r.start_ms
            frames = (ms % 1000) * 75 // 1000
            out += [f"  TRACK {i:02d} AUDIO", f'    TITLE "{(r.title if r.kind == "track" else "ID").replace(chr(34), "")}"',
                    f'    PERFORMER "{(r.artist if r.kind == "track" else "ID").replace(chr(34), "")}"',
                    f"    INDEX 01 {ms // 60000:02d}:{(ms // 1000) % 60:02d}:{frames:02d}"]
        return "\n".join(out) + "\n", "application/x-cue", f"{base}.cue"
    if fmt == "m3u8":
        # only files really present in the user's library; nothing is downloaded
        out = ["#EXTM3U"]
        for r in rows:
            if r.kind != "track" or not r.recording_id:
                continue
            e = s.scalar(select(MusicLibraryEntry).where(MusicLibraryEntry.recording_id == r.recording_id))
            if e:
                out += [f"#EXTINF:{(e.duration_ms or 0) // 1000},{_name(r)}", e.path]
        return "\n".join(out) + "\n", "audio/x-mpegurl", f"{base}.m3u8"
    # soundiiz: plain "Artist - Title (Version)" lines, max 200 per block
    tracks = [_name(r) for r in rows if r.kind == "track" and r.status in ("confirmed", "likely", "manual")]
    blocks = [tracks[i:i + 200] for i in range(0, len(tracks), 200)] or [[]]
    out = []
    for i, b in enumerate(blocks, 1):
        if len(blocks) > 1:
            out.append(f"# block {i}/{len(blocks)} ({len(b)} tracks)")
        out += b
    return "\n".join(out) + "\n", "text/plain", f"{base}-soundiiz.txt"
