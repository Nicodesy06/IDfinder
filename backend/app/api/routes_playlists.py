from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select

from app.api import schemas
from app.api.routes import C, err
from app.db.models import Playlist, PlaylistItem, Recording
from app.library import importers
from app.playlists import service, smart
from app.playlists.service import track_facts

router = APIRouter()


def pl_dict(s, p: Playlist) -> dict:
    n = (s.scalar(select(func.count()).select_from(PlaylistItem).where(PlaylistItem.playlist_id == p.id))
         if p.kind == "manual" else None)
    return {"id": p.id, "name": p.name, "description": p.description, "kind": p.kind, "rules": p.rules,
            "items": n, "created_at": p.created_at.isoformat() + "Z", "updated_at": p.updated_at.isoformat() + "Z"}


def _get(s, pid: str) -> Playlist:
    p = s.get(Playlist, pid)
    if p is None:
        raise err(404, "not_found", "playlist not found")
    return p


@router.get("/playlists")
def list_playlists(request: Request, kind: str | None = None):
    with C(request).session() as s:
        q = select(Playlist).order_by(Playlist.updated_at.desc())
        if kind:
            q = q.where(Playlist.kind == kind)
        return [pl_dict(s, p) for p in s.scalars(q)]


@router.post("/playlists")
def create_playlist(body: schemas.PlaylistCreate, request: Request):
    if body.kind == "smart":
        try:
            smart.validate(body.rules or {})
        except ValueError as e:
            raise err(400, "bad_rules", str(e)) from e
    with C(request).session() as s:
        p = Playlist(name=body.name, description=body.description, kind=body.kind, rules=body.rules or {})
        s.add(p)
        s.flush()
        return pl_dict(s, p)


@router.patch("/playlists/{pid}")
def patch_playlist(pid: str, body: schemas.PlaylistPatch, request: Request):
    with C(request).session() as s:
        p = _get(s, pid)
        if body.rules is not None:
            try:
                smart.validate(body.rules)
            except ValueError as e:
                raise err(400, "bad_rules", str(e)) from e
            p.rules = body.rules
        if body.name is not None:
            p.name = body.name
        if body.description is not None:
            p.description = body.description
        return pl_dict(s, p)


@router.delete("/playlists/{pid}")
def delete_playlist(pid: str, request: Request):
    """Deletes only the internal playlist (never anything on external platforms or user files)."""
    with C(request).session() as s:
        p = _get(s, pid)
        s.execute(PlaylistItem.__table__.delete().where(PlaylistItem.playlist_id == pid))
        s.delete(p)
        return {"ok": True}


@router.get("/playlists/{pid}/items")
def playlist_items(pid: str, request: Request, offset: int = Query(0, ge=0), limit: int = Query(500, ge=1, le=2000)):
    with C(request).session() as s:
        total, its = service.items(s, _get(s, pid), offset, limit)
        return {"total": total, "offset": offset, "items": its}


@router.post("/playlists/{pid}/items")
def playlist_add(pid: str, body: schemas.PlaylistAdd, request: Request):
    with C(request).session() as s:
        p = _get(s, pid)
        if p.kind != "manual":
            raise err(400, "smart_playlist", "smart collections are rule-based; freeze it to edit items")
        return service.add_items(s, pid, body.recording_ids, body.unknown_ids, body.set_id, body.statuses, body.dedupe)


@router.post("/playlists/{pid}/move")
def playlist_move(pid: str, body: schemas.PlaylistMove, request: Request):
    with C(request).session() as s:
        _get(s, pid)
        try:
            service.move_item(s, pid, body.item_id, body.after_item_id)
        except KeyError as e:
            raise err(404, "not_found", "item not found") from e
        return {"ok": True}


@router.delete("/playlists/{pid}/items/{item_id}")
def playlist_remove(pid: str, item_id: str, request: Request):
    with C(request).session() as s:
        it = s.get(PlaylistItem, item_id)
        if not it or it.playlist_id != pid:
            raise err(404, "not_found", "item not found")
        s.delete(it)
        return {"ok": True}


@router.post("/playlists/{pid}/dedupe")
def playlist_dedupe(pid: str, request: Request):
    with C(request).session() as s:
        _get(s, pid)
        return {"removed": service.dedupe(s, pid)}


@router.post("/playlists/{pid}/freeze")
def playlist_freeze(pid: str, request: Request):
    """Snapshot a smart collection into a new static Universal Playlist."""
    with C(request).session() as s:
        p = _get(s, pid)
        ids = service.evaluate_smart(s, p.rules or {}) if p.kind == "smart" else []
        np_ = Playlist(name=f"{p.name} (snapshot)", kind="manual", description=f"Frozen from smart collection {p.name}")
        s.add(np_)
        s.flush()
        service.add_items(s, np_.id, recording_ids=ids)
        return pl_dict(s, np_)


@router.get("/playlists/{pid}/preview")
def playlist_preview(pid: str, request: Request):
    with C(request).session() as s:
        return service.preview(s, _get(s, pid))


@router.get("/playlists/{pid}/export")
def playlist_export(pid: str, request: Request, format: str = "txt"):
    with C(request).session() as s:
        try:
            content, mime, fname = service.export_playlist(s, _get(s, pid), format)
        except ValueError as e:
            raise err(400, "bad_format", str(e)) from e
    return Response(content, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@router.post("/smart/preview")
def smart_preview(body: schemas.SmartPreview, request: Request, limit: int = Query(200, le=2000)):
    try:
        smart.validate(body.rules)
    except ValueError as e:
        raise err(400, "bad_rules", str(e)) from e
    with C(request).session() as s:
        ids = service.evaluate_smart(s, body.rules)
        facts = track_facts(s, ids[:limit])
        return {"total": len(ids), "items": [facts[i] for i in ids[:limit] if i in facts]}


@router.patch("/tracks/{rid}")
def patch_track(rid: str, body: schemas.TrackPatch, request: Request):
    with C(request).session() as s:
        r = s.get(Recording, rid)
        if not r:
            raise err(404, "not_found", "recording not found")
        for k, v in body.model_dump(exclude_none=True).items():
            setattr(r, k, v)
        return track_facts(s, [rid])[rid]


@router.post("/library/import-list")
async def import_list(request: Request, file: UploadFile, fingerprint: bool = False):
    """Rekordbox XML, M3U/M3U8 or CSV. Read-only import; Rekordbox's own database is never touched."""
    ctx = C(request)
    name = Path(file.filename or "list").name.lower()
    data = await file.read(50 * 1024 * 1024 + 1)
    if len(data) > 50 * 1024 * 1024:
        raise err(413, "too_large", "list file too large")
    try:
        if name.endswith(".xml"):
            tracks, src = importers.parse_rekordbox_xml(data), "rekordbox"
        elif name.endswith((".m3u", ".m3u8")):
            tracks, src = importers.parse_m3u(data.decode("utf-8", errors="replace")), "m3u"
        elif name.endswith((".csv", ".txt")):
            tracks, src = importers.parse_csv(data.decode("utf-8-sig", errors="replace")), "csv"
        else:
            raise err(415, "unsupported_type", "use .xml (Rekordbox), .m3u/.m3u8 or .csv")
    except ValueError as e:
        raise err(400, "parse_error", str(e)) from e
    return await asyncio.to_thread(importers.import_list, ctx, tracks, src, fingerprint)


@router.post("/tracks/{rid}/enrich")
def enrich_track(rid: str, request: Request):
    """On-demand MusicBrainz enrichment (opt-in provider). Fills empty fields only; provenance recorded."""
    from app.metadata.musicbrainz import enrich

    ctx = C(request)
    if not ctx.provider_settings()["musicbrainz"]["enabled"]:
        raise err(400, "provider_disabled", "Enable MusicBrainz in Settings first (sends artist/title text only)")
    with ctx.session() as s:
        r = s.get(Recording, rid)
        if not r:
            raise err(404, "not_found", "recording not found")
        artist, title, version, isrc = r.artist, r.title, r.version, r.isrc
    try:
        found = enrich(ctx.musicbrainz(), artist, title, version, isrc)
    except Exception as e:  # network errors are reported, never turned into fake data
        raise err(502, "provider_error", f"MusicBrainz unavailable: {e.__class__.__name__}") from e
    with ctx.session() as s:
        r = s.get(Recording, rid)
        if not found:
            return {"matched": False, "message": "no unambiguous MusicBrainz match"}
        prov = dict(r.provenance or {})
        changed = []
        src = f"musicbrainz:{found['mbid']}"
        for f in ("isrc", "label", "year", "duration_ms"):
            if found.get(f) is not None and getattr(r, f) in (None, "") and prov.get(f) != "manual":
                setattr(r, f, found[f])
                prov[f] = src
                changed.append(f)
        if not r.mbid:
            r.mbid = found["mbid"]
            prov["mbid"] = src
        extra = {k: found[k] for k in ("catalog_number", "release_title") if found.get(k)}
        if extra:
            r.links = {**(r.links or {}), **{f"_mb_{k}": v for k, v in extra.items()}}
        r.provenance = prov
        return {"matched": True, "mbid": found["mbid"], "updated": changed, "release": extra}


@router.get("/tracks/{rid}/links")
def track_links(rid: str, request: Request):
    from app.catalog.links import all_links

    with C(request).session() as s:
        r = s.get(Recording, rid)
        if not r:
            raise err(404, "not_found", "recording not found")
        verified = {k: v for k, v in (r.links or {}).items() if not k.startswith("_") and str(v).startswith("https://")}
        return all_links(r.artist, r.title, r.version, verified, r.mbid)
