"""Universal Playlists (internal, platform independent, 10k+ items) and Smart Collections."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    DJSet,
    MusicLibraryEntry,
    Playlist,
    PlaylistItem,
    Recording,
    TrackOccurrence,
    UnknownRegion,
)
from app.metadata.normalize import fold
from app.playlists import smart

STATUS_RANK = {"manual": 4, "confirmed": 3, "likely": 2, "possible": 1, "conflict": 0}
SOUNDIIZ_BLOCK = 200


def track_facts(s: Session, recording_ids: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """Facts per recording used by smart rules, library status and previews."""
    q = select(Recording)
    if recording_ids is not None:
        q = q.where(Recording.id.in_(recording_ids))
    recs = {r.id: r for r in s.scalars(q)}
    owned = set(s.scalars(select(MusicLibraryEntry.recording_id).where(MusicLibraryEntry.recording_id.is_not(None))))
    owned_titles: dict[str, set[str]] = {}
    for r_id in owned:
        r = recs.get(r_id) or s.get(Recording, r_id)
        if r:
            owned_titles.setdefault(fold(r.artist) + "|" + fold(r.title), set()).add(r_id)
    facts: dict[str, dict[str, Any]] = {}
    for r in recs.values():
        facts[r.id] = {"id": r.id, "artist": r.artist, "title": r.title, "version": r.version, "label": r.label,
                       "year": r.year, "bpm": r.bpm, "key": r.key, "genre": r.genre, "favorite": r.favorite,
                       "prepool": r.prepool, "reviewed": r.reviewed, "tags": r.tags or [], "plays": 0, "djs": 0,
                       "status": None, "set_id": [], "dj": [], "first_seen": None, "last_seen": None,
                       "owned": r.id in owned, "has_version": bool(r.version),
                       "extended": bool(r.version and "extended" in r.version.lower())}
        same = owned_titles.get(fold(r.artist) + "|" + fold(r.title), set()) - {r.id}
        facts[r.id]["library_status"] = ("prepool" if r.prepool else "owned" if r.id in owned
                                         else "different_version" if same else "reviewed" if r.reviewed
                                         else "new_discovery")
    rows = s.execute(select(TrackOccurrence.recording_id, TrackOccurrence.status, TrackOccurrence.set_id,
                            TrackOccurrence.created_at, DJSet.dj).join(DJSet, DJSet.id == TrackOccurrence.set_id)
                     .where(TrackOccurrence.status.in_(list(STATUS_RANK)))).all()
    for rid, st, set_id, created, dj in rows:
        f = facts.get(rid)
        if f is None:
            continue
        if st in ("confirmed", "likely", "manual"):
            f["plays"] += 1
            if dj and dj not in f["dj"]:
                f["dj"].append(dj)
        if set_id not in f["set_id"]:
            f["set_id"].append(set_id)
        if f["status"] is None or STATUS_RANK[st] > STATUS_RANK[f["status"]]:
            f["status"] = st
        ts = created.isoformat()
        f["first_seen"] = min(f["first_seen"] or ts, ts)
        f["last_seen"] = max(f["last_seen"] or ts, ts)
    for f in facts.values():
        f["djs"] = len(f["dj"])
    return facts


def evaluate_smart(s: Session, rules: dict[str, Any]) -> list[str]:
    smart.validate(rules) if rules else None
    facts = track_facts(s)
    hits = [f for f in facts.values() if f["status"] is not None and smart.matches(rules, f)]
    hits.sort(key=lambda f: (-(f["plays"] or 0), fold(f["artist"]), fold(f["title"])))
    return [f["id"] for f in hits]


def _max_pos(s: Session, pid: str) -> float:
    return s.scalar(select(func.max(PlaylistItem.position)).where(PlaylistItem.playlist_id == pid)) or 0.0


def add_items(s: Session, pid: str, recording_ids: list[str] | None = None, unknown_ids: list[str] | None = None,
              set_id: str | None = None, statuses: list[str] | None = None, dedupe: bool = True) -> dict[str, int]:
    pos = _max_pos(s, pid)
    existing = set(s.scalars(select(PlaylistItem.recording_id).where(PlaylistItem.playlist_id == pid,
                                                                     PlaylistItem.recording_id.is_not(None))))
    added = dup = 0
    entries: list[tuple[str | None, str | None, str | None, int | None]] = []
    if set_id:
        st = statuses or ["confirmed", "likely", "manual"]
        for o in s.scalars(select(TrackOccurrence).where(TrackOccurrence.set_id == set_id,
                                                         TrackOccurrence.status.in_(st))
                           .order_by(TrackOccurrence.est_start_ms)):
            entries.append((o.recording_id, None, set_id, o.est_start_ms))
        if "unknown" in st:
            for u in s.scalars(select(UnknownRegion).where(UnknownRegion.set_id == set_id,
                                                           UnknownRegion.status != "identified")):
                entries.append((None, u.id, set_id, u.start_ms))
            entries.sort(key=lambda e: e[3] or 0)
    for rid in recording_ids or []:
        entries.append((rid, None, None, None))
    for uid in unknown_ids or []:
        u = s.get(UnknownRegion, uid)
        if u:
            entries.append((None, uid, u.set_id, u.start_ms))
    batch = []
    for rid, uid, sid, ts in entries:
        if rid and dedupe and rid in existing:
            dup += 1
            continue
        if rid:
            existing.add(rid)
        pos += 1.0
        batch.append(PlaylistItem(playlist_id=pid, position=pos, recording_id=rid, unknown_id=uid, set_id=sid,
                                  timestamp_ms=ts))
        added += 1
    s.add_all(batch)
    s.flush()
    return {"added": added, "duplicates_skipped": dup}


def move_item(s: Session, pid: str, item_id: str, after_item_id: str | None) -> None:
    it = s.get(PlaylistItem, item_id)
    if it is None or it.playlist_id != pid:
        raise KeyError(item_id)
    if after_item_id is None:
        first = s.scalar(select(func.min(PlaylistItem.position)).where(PlaylistItem.playlist_id == pid)) or 1.0
        it.position = first - 1.0
        return
    after = s.get(PlaylistItem, after_item_id)
    if after is None or after.playlist_id != pid:
        raise KeyError(after_item_id)
    nxt = s.scalar(select(func.min(PlaylistItem.position)).where(PlaylistItem.playlist_id == pid,
                                                                  PlaylistItem.position > after.position,
                                                                  PlaylistItem.id != it.id))
    new = after.position + 1.0 if nxt is None else (after.position + nxt) / 2
    if nxt is not None and nxt - after.position < 1e-6:
        renumber(s, pid)
        return move_item(s, pid, item_id, after_item_id)
    it.position = new


def renumber(s: Session, pid: str) -> None:
    for i, it in enumerate(s.scalars(select(PlaylistItem).where(PlaylistItem.playlist_id == pid)
                                     .order_by(PlaylistItem.position)), 1):
        it.position = float(i)
    s.flush()


def dedupe(s: Session, pid: str) -> int:
    seen: set[str] = set()
    removed = 0
    for it in s.scalars(select(PlaylistItem).where(PlaylistItem.playlist_id == pid).order_by(PlaylistItem.position)):
        if it.recording_id:
            if it.recording_id in seen:
                s.delete(it)
                removed += 1
            seen.add(it.recording_id)
    return removed


def items(s: Session, pl: Playlist, offset: int = 0, limit: int = 500) -> tuple[int, list[dict[str, Any]]]:
    if pl.kind == "smart":
        ids = evaluate_smart(s, pl.rules or {})
        total = len(ids)
        page = ids[offset: offset + limit]
        facts = track_facts(s, page)
        return total, [{**facts[r], "id": None, "set_id": None, "position": offset + i + 1, "kind": "track", "recording_id": r}
                       for i, r in enumerate(page) if r in facts]
    total = s.scalar(select(func.count()).select_from(PlaylistItem).where(PlaylistItem.playlist_id == pl.id)) or 0
    rows = list(s.scalars(select(PlaylistItem).where(PlaylistItem.playlist_id == pl.id)
                          .order_by(PlaylistItem.position).offset(offset).limit(limit)))
    facts = track_facts(s, [r.recording_id for r in rows if r.recording_id])
    out = []
    for i, it in enumerate(rows):
        base = {"id": it.id, "position": offset + i + 1, "set_id": it.set_id, "timestamp_ms": it.timestamp_ms,
                "note": it.note, "preferred_version": it.preferred_version, "mappings": it.mappings}
        if it.recording_id and it.recording_id in facts:
            out.append({**facts[it.recording_id], **base, "kind": "track", "recording_id": it.recording_id})
            out[-1]["set_id"] = it.set_id
        else:
            out.append({**base, "kind": "unknown", "artist": "ID", "title": "ID", "unknown_id": it.unknown_id})
    return total, out


def all_items(s: Session, pl: Playlist) -> list[dict[str, Any]]:
    total, first = items(s, pl, 0, 1000)
    out = list(first)
    off = 1000
    while off < total:
        out += items(s, pl, off, 1000)[1]
        off += 1000
    return out


def _line(it: dict[str, Any]) -> str:
    v = it.get("preferred_version") or it.get("version")
    return f"{it['artist']} - {it['title']}" + (f" ({v})" if v else "")


def export_playlist(s: Session, pl: Playlist, fmt: str) -> tuple[str, str, str]:
    from app.library.export import _safe_cell

    its = all_items(s, pl)
    safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in pl.name)[:80].strip() or "playlist"
    tracks = [i for i in its if i["kind"] == "track"]
    if fmt == "txt":
        return "\n".join(_line(i) for i in tracks) + "\n", "text/plain", f"{safe}.txt"
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["position", "artist", "title", "version", "label", "year", "bpm", "key", "status", "owned", "plays"])
        for i in its:
            w.writerow([_safe_cell(x) for x in (i["position"], i.get("artist"), i.get("title"), i.get("version"),
                                                i.get("label"), i.get("year"), i.get("bpm"), i.get("key"),
                                                i.get("status"), i.get("owned"), i.get("plays"))])
        return buf.getvalue(), "text/csv", f"{safe}.csv"
    if fmt == "json":
        return json.dumps({"playlist": {"id": pl.id, "name": pl.name, "kind": pl.kind}, "items": its}, indent=1,
                          default=str), "application/json", f"{safe}.json"
    if fmt == "m3u8":
        out = ["#EXTM3U"]
        for i in tracks:
            e = s.scalar(select(MusicLibraryEntry).where(MusicLibraryEntry.recording_id == i["recording_id"],
                                                         MusicLibraryEntry.path != ""))
            if e:
                out += [f"#EXTINF:{(e.duration_ms or 0) // 1000},{_line(i)}", e.path]
        return "\n".join(out) + "\n", "audio/x-mpegurl", f"{safe}.m3u8"
    if fmt == "soundiiz":
        # Soundiiz free plan: one transfer at a time, max 200 selected tracks -> blocks with a manifest.
        usable = [i for i in tracks if i.get("status") in ("confirmed", "likely", "manual") or pl.kind == "manual"]
        missing = [i for i in its if i["kind"] != "track"]
        blocks = [usable[k:k + SOUNDIIZ_BLOCK] for k in range(0, len(usable), SOUNDIIZ_BLOCK)]
        out = [f"# {pl.name} — Soundiiz import manifest",
               f"# {len(usable)} tracks in {len(blocks)} block(s) of max {SOUNDIIZ_BLOCK}; {len(missing)} unknown IDs excluded.",
               "# Import each block separately on soundiiz.com (Import > Text). Merging blocks into one playlist is manual.", ""]
        for n, b in enumerate(blocks, 1):
            out.append(f"## BLOCK {n}/{len(blocks)} ({len(b)} tracks)")
            out += [_line(i) for i in b]
            out.append("")
        return "\n".join(out), "text/plain", f"{safe}-soundiiz.txt"
    raise ValueError(f"unknown format {fmt}")


def preview(s: Session, pl: Playlist) -> dict[str, int]:
    its = all_items(s, pl)
    tr = [i for i in its if i["kind"] == "track"]
    ids = [i["recording_id"] for i in tr]
    return {"total": len(its), "tracks": len(tr), "unknown": len(its) - len(tr),
            "duplicates": len(ids) - len(set(ids)), "owned": sum(1 for i in tr if i.get("owned")),
            "confirmed_or_manual": sum(1 for i in tr if i.get("status") in ("confirmed", "manual")),
            "possible_or_conflict": sum(1 for i in tr if i.get("status") in ("possible", "conflict")),
            "soundiiz_blocks": -(-len(tr) // SOUNDIIZ_BLOCK) if tr else 0}
