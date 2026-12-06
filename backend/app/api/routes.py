from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, select
from sse_starlette.sse import EventSourceResponse

from app import __version__
from app.api import schemas
from app.api.security import classify_url
from app.audio.ffmpeg import FFmpegError, tool_version
from app.core.context import AppContext
from app.core.ingest import ALLOWED_EXTS, import_file
from app.db.models import (
    AudioAsset,
    DJSet,
    MusicLibraryEntry,
    RecognitionAttempt,
    RecognitionEvidence,
    Recording,
    ScanJob,
    ScanWindow,
    Source,
    TrackOccurrence,
    UnknownRegion,
    UserCorrection,
)
from app.library.export import FORMATS, export_set, tracklist_rows
from app.library.recordings import get_or_create_recording
from app.recognition import planner
from app.recognition.shazam_provider import ShazamIOProvider
from app.workers.scan_engine import count_windows, create_job, pending_by_provider, persist_fusion

router = APIRouter()


def C(request: Request) -> AppContext:
    return request.app.state.ctx


def err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def job_dict(j: ScanJob, windows: dict[str, int] | None = None, pending: dict[str, int] | None = None) -> dict:
    c = {k: v for k, v in (j.counters or {}).items() if not k.startswith("tries_")}
    return {"id": j.id, "set_id": j.set_id, "mode": j.mode, "status": j.status, "phase": j.phase,
            "pass_index": j.pass_index, "providers": j.providers, "counters": c, "windows": windows or {},
            "external_budget": j.external_budget, "external_used": j.external_used, "error": j.error,
            "retry_at": (j.options or {}).get("retry_at"), "requested_action": j.requested_action,
            "last_error": (j.options or {}).get("last_error"),
            "pending_by_provider": pending or {},
            "passes": planner.MODES.get(j.mode, {}).get("passes", []),
            "pass_planned": (j.counters or {}).get(f"pass_{j.pass_index}_{j.phase}_windows"),
            "created_at": j.created_at.isoformat() + "Z", "updated_at": j.updated_at.isoformat() + "Z",
            "finished_at": j.finished_at.isoformat() + "Z" if j.finished_at else None}


def set_dict(st: DJSet, a: AudioAsset | None, src: Source | None, latest: ScanJob | None = None,
             windows: dict[str, int] | None = None, pending: dict[str, int] | None = None) -> dict:
    return {"id": st.id, "title": st.title, "dj": st.dj, "notes": st.notes, "created_at": st.created_at.isoformat() + "Z",
            "duration_ms": a.duration_ms if a else None, "asset_id": a.id if a else None,
            "codec": a.codec if a else None, "peaks_ready": a.peaks_ready if a else False,
            "source": {"kind": src.kind, "url": src.url, "platform": src.platform} if src else None,
            "latest_job": job_dict(latest, windows, pending) if latest else None}


# ---------------------------------------------------------------- status / settings
@router.get("/status")
def status(request: Request):
    ctx = C(request)
    sh_ok, sh_why = ShazamIOProvider.available()
    ps = ctx.provider_settings()
    with ctx.session() as s:
        lib = s.scalar(select(func.count()).select_from(MusicLibraryEntry)) or 0
    return {"version": __version__, "ffmpeg": tool_version("ffmpeg"), "data_dir": str(ctx.settings.data_dir),
            "library_tracks": lib, "index_entries": ctx.index.size(), "enabled_providers": ctx.enabled_providers(),
            "providers": [
                {"name": "local", "label": "Local fingerprint (your library)", "state": "ready" if lib else "empty",
                 "external": False, "enabled": ps["local"]["enabled"],
                 "detail": f"{lib} tracks indexed" if lib else "Index your music folder to enable recognition"},
                {"name": "shazam", "label": "ShazamIO (experimental)", "external": True,
                 "state": ("ready" if sh_ok and ps["shazam"]["enabled"] and ps["shazam"]["accepted_terms"]
                           else "experimental" if sh_ok else "not_installed"),
                 "enabled": ps["shazam"]["enabled"], "accepted_terms": ps["shazam"]["accepted_terms"],
                 "min_interval_s": float(ps["shazam"].get("min_interval_s", 6.0)),
                 "detail": "Unofficial endpoint: no authorisation guaranteed; opt-in only. " + sh_why},
                {"name": "musicbrainz", "label": "MusicBrainz metadata", "external": True,
                 "state": "ready" if ps["musicbrainz"]["enabled"] else "disabled", "enabled": ps["musicbrainz"]["enabled"],
                 "detail": "Label/year/ISRC enrichment on demand. Sends artist/title text only (1 req/s, cached)."},
            ]}


@router.put("/settings/providers")
def patch_provider(body: schemas.ProviderSettingsPatch, request: Request):
    ctx = C(request)
    stored = ctx.get_kv("providers", {}) or {}
    cur = dict(stored.get(body.name) or {})
    for k in ("enabled", "accepted_terms", "min_interval_s"):
        v = getattr(body, k)
        if v is not None:
            cur[k] = v
    if body.name == "shazam" and cur.get("enabled") and not cur.get("accepted_terms"):
        raise err(400, "terms_required", "Read PROVIDER_LIMITATIONS and accept the conditions before enabling")
    stored[body.name] = cur
    ctx.set_kv("providers", stored)
    if body.name == "shazam" and body.min_interval_s is not None:
        ctx.apply_provider_interval("shazam", body.min_interval_s)  # running scans pick it up immediately
    return ctx.provider_settings()


@router.post("/settings/providers/shazam/test")
async def shazam_connection_test(request: Request):
    """Where does the connection to Shazam stall? Only after opt-in (it contacts the service)."""
    ctx = C(request)
    ps = ctx.provider_settings()["shazam"]
    if not (ps["enabled"] and ps["accepted_terms"]):
        raise err(400, "not_enabled", "enable ShazamIO (opt-in) first")
    from app.recognition.shazam_provider import connection_test
    return await connection_test()


# ---------------------------------------------------------------- sets
@router.get("/sets")
def list_sets(request: Request, q: str | None = None, limit: int = Query(200, le=1000), offset: int = 0):
    ctx = C(request)
    with ctx.session() as s:
        stmt = select(DJSet).order_by(DJSet.created_at.desc())
        if q:
            stmt = stmt.where(DJSet.title.ilike(f"%{q}%") | DJSet.dj.ilike(f"%{q}%"))
        out = []
        for st in s.scalars(stmt.limit(limit).offset(offset)):
            latest = s.scalar(select(ScanJob).where(ScanJob.set_id == st.id).order_by(ScanJob.created_at.desc()).limit(1))
            n = s.scalar(select(func.count()).select_from(TrackOccurrence).where(
                TrackOccurrence.set_id == st.id, TrackOccurrence.status.in_(["confirmed", "likely", "manual"])))
            d = set_dict(st, s.get(AudioAsset, st.asset_id) if st.asset_id else None,
                         s.get(Source, st.source_id) if st.source_id else None, latest)
            d["identified"] = n
            out.append(d)
        return out


@router.get("/sets/{set_id}")
def get_set(set_id: str, request: Request):
    ctx = C(request)
    with ctx.session() as s:
        st = s.get(DJSet, set_id)
        if not st:
            raise err(404, "not_found", "set not found")
        latest = s.scalar(select(ScanJob).where(ScanJob.set_id == st.id).order_by(ScanJob.created_at.desc()).limit(1))
        return set_dict(st, s.get(AudioAsset, st.asset_id) if st.asset_id else None,
                        s.get(Source, st.source_id) if st.source_id else None, latest,
                        count_windows(s, latest.id) if latest else None,
                        pending_by_provider(s, latest.id) if latest else None)


@router.get("/sets/{set_id}/scan-map")
def scan_map(set_id: str, request: Request):
    """Where the latest job has looked so far: one entry per window [start_ms, duration_ms, state].
    state: pending | match | no_match | error | skipped. Real data only (drives the waveform overlay)."""
    ctx = C(request)
    with ctx.session() as s:
        latest = s.scalar(select(ScanJob).where(ScanJob.set_id == set_id).order_by(ScanJob.created_at.desc()).limit(1))
        if latest is None:
            return {"job_id": None, "windows": []}
        rows = s.execute(select(ScanWindow.start_ms, ScanWindow.duration_ms, ScanWindow.status, ScanWindow.result_status)
                         .where(ScanWindow.job_id == latest.id).order_by(ScanWindow.start_ms).limit(5000)).all()
        out = []
        for a, d, st, rs in rows:
            state = st if st in ("pending", "error", "skipped") else ("match" if rs == "MATCH" else "no_match")
            out.append([a, d, state])
        return {"job_id": latest.id, "status": latest.status, "windows": out}


@router.post("/sets/upload")
async def upload_set(request: Request, file: UploadFile, title: str | None = None, dj: str | None = None,
                     scan_mode: str | None = None):
    ctx = C(request)
    name = Path(file.filename or "upload").name
    if Path(name).suffix.lower() not in ALLOWED_EXTS:
        raise err(415, "unsupported_type", f"unsupported file type {Path(name).suffix}")
    fd, tmp_name = tempfile.mkstemp(dir=ctx.settings.tmp_dir, suffix=Path(name).suffix.lower())
    os.close(fd)  # reopened below; an open handle blocks rename/unlink on Windows
    tmp = Path(tmp_name)
    size = 0
    try:
        with tmp.open("wb") as f:
            while chunk := await file.read(4 * 1024 * 1024):
                size += len(chunk)
                if size > ctx.settings.max_upload_bytes:
                    raise err(413, "too_large", "file exceeds upload limit")
                f.write(chunk)
        try:
            set_id = await asyncio.to_thread(import_file, ctx, tmp, True, title, dj, None, name)
        except (FFmpegError, ValueError) as e:
            raise err(400, "invalid_audio", str(e)) from e
    finally:
        tmp.unlink(missing_ok=True)
    job_id = None
    if scan_mode:
        try:
            job_id = create_job(ctx, set_id, scan_mode)
        except ValueError as e:
            raise err(400, "cannot_scan", str(e)) from e
    return {"set_id": set_id, "job_id": job_id}


@router.post("/sets/import-path")
def import_path(body: schemas.ImportPathRequest, request: Request):
    """Local mode: reference or copy a file the user selected with the native picker."""
    ctx = C(request)
    p = Path(body.path).expanduser()
    if not p.is_file():
        raise err(400, "not_found", "file not found")
    try:
        set_id = import_file(ctx, p, copy=body.copy_file, title=body.title, dj=body.dj)
    except (FFmpegError, ValueError) as e:
        raise err(400, "invalid_audio", str(e)) from e
    return {"set_id": set_id}


@router.post("/sets/import-url")
def import_url(body: schemas.ImportUrlRequest, request: Request):
    """Registers the link as source metadata. Audio is NOT downloaded: the user attaches a legitimately
    obtained file (e.g. an official SoundCloud download) to this source."""
    ctx = C(request)
    try:
        platform, canonical = classify_url(body.url)
    except ValueError as e:
        raise err(400, "invalid_url", str(e)) from e
    with ctx.session() as s:
        existing = s.scalar(select(Source).where(Source.canonical_url == canonical).limit(1))
        if existing:
            return {"source_id": existing.id, "platform": platform, "canonical_url": canonical,
                    "needs_file": existing.asset_id is None}
        src = Source(kind="url", url=body.url, canonical_url=canonical, platform=platform, meta={})
        s.add(src)
        s.flush()
        return {"source_id": src.id, "platform": platform, "canonical_url": canonical, "needs_file": True,
                "message": "Link saved. Attach the audio file you obtained legitimately to analyse it."}


@router.get("/sets/{set_id}/audio")
def set_audio(set_id: str, request: Request):
    ctx = C(request)
    with ctx.session() as s:
        st = s.get(DJSet, set_id)
        a = s.get(AudioAsset, st.asset_id) if st and st.asset_id else None
        if not a or not Path(a.path).is_file():
            raise err(404, "not_found", "audio not available")
        mime = {"mp3": "audio/mpeg", "flac": "audio/flac", "wav": "audio/wav", "ogg": "audio/ogg", "opus": "audio/ogg",
                "m4a": "audio/mp4", "aac": "audio/aac", "aiff": "audio/aiff", "aif": "audio/aiff",
                "webm": "audio/webm", "mp4": "audio/mp4"}.get(Path(a.path).suffix.lstrip(".").lower(),
                                                             "application/octet-stream")
        return FileResponse(a.path, media_type=mime)  # Starlette handles HTTP Range


@router.get("/sets/{set_id}/peaks")
def set_peaks(set_id: str, request: Request, max_points: int = Query(4000, ge=100, le=200_000)):
    from app.audio.peaks import compute_peaks, peaks_json

    ctx = C(request)
    with ctx.session() as s:
        st = s.get(DJSet, set_id)
        a = s.get(AudioAsset, st.asset_id) if st and st.asset_id else None
        if not a:
            raise err(404, "not_found", "set not found")
        path = ctx.settings.peaks_dir / f"{a.sha256}.npy"
        if not path.exists():
            compute_peaks(a.path, path)
            a.peaks_ready = True
        return Response(peaks_json(path, max_points), media_type="application/json")


@router.get("/sets/{set_id}/tracklist")
def set_tracklist(set_id: str, request: Request, include_possible: bool = True):
    from dataclasses import asdict

    ctx = C(request)
    with ctx.session() as s:
        if not s.get(DJSet, set_id):
            raise err(404, "not_found", "set not found")
        return [asdict(r) for r in tracklist_rows(s, set_id, include_possible)]


@router.get("/sets/{set_id}/export")
def set_export(set_id: str, request: Request, format: str = "txt"):
    ctx = C(request)
    if format not in FORMATS:
        raise err(400, "bad_format", f"format must be one of {sorted(FORMATS)}")
    with ctx.session() as s:
        try:
            content, mime, fname = export_set(s, set_id, format)
        except KeyError as e:
            raise err(404, "not_found", "set not found") from e
    return Response(content, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@router.post("/sets/{set_id}/scan")
def start_scan(set_id: str, body: schemas.ScanRequest, request: Request):
    ctx = C(request)
    try:
        job_id = create_job(ctx, set_id, body.mode, body.providers)
    except ValueError as e:
        raise err(400, "cannot_scan", str(e)) from e
    return {"job_id": job_id}


@router.post("/sets/{set_id}/occurrences")
def add_manual(set_id: str, body: schemas.ManualOccurrenceRequest, request: Request):
    ctx = C(request)
    if body.end_ms <= body.start_ms:
        raise err(400, "bad_range", "end must be after start")
    with ctx.session() as s:
        if not s.get(DJSet, set_id):
            raise err(404, "not_found", "set not found")
        rec = get_or_create_recording(s, body.artist, body.title, body.version, {}, provenance_source="manual")
        o = TrackOccurrence(set_id=set_id, recording_id=rec.id, first_evidence_ms=body.start_ms,
                            last_evidence_ms=body.end_ms, est_start_ms=body.start_ms, est_end_ms=body.end_ms,
                            status="manual", is_manual=True, explanation="added manually")
        s.add(o)
        s.flush()
        s.add(UserCorrection(set_id=set_id, occurrence_id=o.id, action="add", payload=body.model_dump()))
        persist_fusion(ctx, s, set_id)
        return {"occurrence_id": o.id}


# ---------------------------------------------------------------- occurrences
@router.get("/occurrences/{occ_id}/evidence")
def occ_evidence(occ_id: str, request: Request):
    ctx = C(request)
    with ctx.session() as s:
        o = s.get(TrackOccurrence, occ_id)
        if not o:
            raise err(404, "not_found", "occurrence not found")
        rec = s.get(Recording, o.recording_id)
        evs = s.execute(select(RecognitionEvidence, RecognitionAttempt).join(
            RecognitionAttempt, RecognitionAttempt.id == RecognitionEvidence.attempt_id).where(
            RecognitionEvidence.occurrence_id == occ_id).order_by(RecognitionEvidence.window_start_ms)).all()
        alts = []
        for a in o.alternatives or []:
            r = s.get(Recording, a.get("recording_id"))
            alts.append({**a, "artist": r.artist if r else None, "title": r.title if r else None})
        return {"occurrence": {"id": o.id, "status": o.status, "explanation": o.explanation,
                               "first_evidence_ms": o.first_evidence_ms, "last_evidence_ms": o.last_evidence_ms,
                               "est_start_ms": o.est_start_ms, "est_end_ms": o.est_end_ms, "is_manual": o.is_manual,
                               "version_verified": o.version_verified, "alternatives": alts},
                "recording": {"id": rec.id, "artist": rec.artist, "title": rec.title, "version": rec.version,
                              "label": rec.label, "year": rec.year, "isrc": rec.isrc, "links": rec.links,
                              "provenance": rec.provenance, "external_ids": rec.external_ids},
                "evidence": [{"id": e.id, "provider": e.provider, "window_start_ms": e.window_start_ms,
                              "window_duration_ms": e.window_duration_ms, "transform": e.transform,
                              "track_offset_ms": e.track_offset_ms, "score": e.score, "strength": e.strength,
                              "attempt_created_at": a.created_at.isoformat() + "Z"} for e, a in evs]}


@router.post("/occurrences/{occ_id}/correct")
def correct(occ_id: str, body: schemas.CorrectionRequest, request: Request):
    ctx = C(request)
    with ctx.session() as s:
        o = s.get(TrackOccurrence, occ_id)
        if not o:
            raise err(404, "not_found", "occurrence not found")
        payload = body.model_dump(exclude_none=True)
        payload["previous_recording_id"] = o.recording_id
        payload["previous_status"] = o.status
        if body.action == "confirm":
            o.status = "manual"
        elif body.action == "reject":
            o.status = "rejected"
        else:
            if not (body.artist and body.title):
                raise err(400, "missing_fields", "artist and title required")
            rec = get_or_create_recording(s, body.artist, body.title, body.version, {}, provenance_source="manual")
            o.recording_id = rec.id
            o.status = "manual"
        if body.version_verified is not None:
            o.version_verified = body.version_verified
        o.is_manual = True
        o.explanation = (o.explanation or "") + f"; manual {body.action}"
        s.add(UserCorrection(set_id=o.set_id, occurrence_id=o.id, action=body.action, payload=payload))
        s.flush()
        persist_fusion(ctx, s, o.set_id)
        return {"ok": True, "status": o.status}


# ---------------------------------------------------------------- jobs
@router.get("/jobs")
def list_jobs(request: Request, status: str | None = None, limit: int = Query(100, le=500)):
    ctx = C(request)
    with ctx.session() as s:
        stmt = select(ScanJob).order_by(ScanJob.created_at.desc()).limit(limit)
        if status:
            stmt = stmt.where(ScanJob.status == status)
        out = []
        for j in s.scalars(stmt):
            d = job_dict(j, count_windows(s, j.id), pending_by_provider(s, j.id))
            st = s.get(DJSet, j.set_id)
            d["set_title"] = st.title if st else None
            out.append(d)
        return out


@router.get("/jobs/{job_id}")
def get_job(job_id: str, request: Request):
    ctx = C(request)
    with ctx.session() as s:
        j = s.get(ScanJob, job_id)
        if not j:
            raise err(404, "not_found", "job not found")
        return job_dict(j, count_windows(s, j.id), pending_by_provider(s, j.id))


@router.post("/jobs/{job_id}/{action}")
def job_action(job_id: str, action: str, request: Request):
    ctx = C(request)
    if action not in ("pause", "resume", "cancel"):
        raise err(400, "bad_action", "action must be pause, resume or cancel")
    with ctx.session() as s:
        j = s.get(ScanJob, job_id)
        if not j:
            raise err(404, "not_found", "job not found")
        if action == "resume":
            if j.status in ("paused", "failed", "rate_limited", "interrupted"):
                j.status = "queued"
                j.requested_action = None
                j.error = None
        elif j.status in ("queued", "paused", "rate_limited"):
            j.status = "paused" if action == "pause" else "cancelled"
            if action == "cancel":
                s.execute(ScanWindow.__table__.delete().where(ScanWindow.job_id == job_id,
                                                               ScanWindow.status == "pending"))
        elif j.status == "running":
            j.requested_action = action
        return job_dict(j)


@router.get("/jobs/{job_id}/events")
async def job_events(job_id: str, request: Request):
    ctx = C(request)

    async def gen():
        last = None
        while True:
            if await request.is_disconnected():
                break
            with ctx.session() as s:
                j = s.get(ScanJob, job_id)
                if not j:
                    yield {"event": "error", "data": json.dumps({"message": "job not found"})}
                    break
                d = job_dict(j, count_windows(s, j.id), pending_by_provider(s, j.id))
            payload = json.dumps(d)
            if payload != last:
                yield {"event": "progress", "data": payload}
                last = payload
            if d["status"] in ("completed", "failed", "cancelled"):
                yield {"event": "done", "data": payload}
                break
            await asyncio.sleep(1.0)

    return EventSourceResponse(gen())


# ---------------------------------------------------------------- unknowns
def unknown_dict(u: UnknownRegion, st: DJSet | None) -> dict:
    return {"id": u.id, "set_id": u.set_id, "set_title": st.title if st else None, "dj": st.dj if st else None,
            "start_ms": u.start_ms, "end_ms": u.end_ms, "status": u.status, "attempts": u.attempts,
            "transforms_tried": u.transforms_tried, "best_fragment_ms": u.best_fragment_ms, "priority": u.priority,
            "watchlist": u.watchlist, "favorite": u.favorite, "notes": u.notes,
            "last_attempt_at": u.last_attempt_at.isoformat() + "Z" if u.last_attempt_at else None,
            "cluster_id": u.cluster_id}


@router.get("/unknowns")
def list_unknowns(request: Request, set_id: str | None = None, watchlist: bool | None = None,
                  cluster_id: str | None = None, limit: int = Query(500, le=5000)):
    ctx = C(request)
    with ctx.session() as s:
        stmt = select(UnknownRegion).order_by(UnknownRegion.priority.desc()).limit(limit)
        if set_id:
            stmt = stmt.where(UnknownRegion.set_id == set_id)
        if watchlist is not None:
            stmt = stmt.where(UnknownRegion.watchlist.is_(watchlist))
        if cluster_id:
            stmt = stmt.where(UnknownRegion.cluster_id == cluster_id)
        rows = list(s.scalars(stmt))
        sizes = dict(s.execute(select(UnknownRegion.cluster_id, func.count()).where(
            UnknownRegion.cluster_id.is_not(None)).group_by(UnknownRegion.cluster_id)).all())
        out = []
        for u in rows:
            d = unknown_dict(u, s.get(DJSet, u.set_id))
            d["cluster_size"] = sizes.get(u.cluster_id, 1) if u.cluster_id else 1
            out.append(d)
        return out


@router.get("/watchlist")
def get_watchlist(request: Request):
    from app.workers.watchlist import watchlist_config
    return watchlist_config(C(request))


@router.put("/watchlist")
def put_watchlist(body: schemas.WatchlistSettings, request: Request):
    from app.workers.watchlist import watchlist_config
    ctx = C(request)
    cur = ctx.get_kv("watchlist", {}) or {}
    cur.update(body.model_dump(exclude_none=True))
    ctx.set_kv("watchlist", cur)
    return watchlist_config(ctx)


@router.post("/watchlist/run")
def run_watchlist(request: Request):
    """Queue due watchlist rescans now (same rules as the scheduler)."""
    from app.workers.watchlist import run_watchlist_once
    return {"job_ids": run_watchlist_once(C(request))}


@router.post("/unknowns/cluster")
def cluster_unknown_regions(request: Request):
    """Group unknown regions across sets that share the same (unidentified) audio. Hint only."""
    from app.library.clusters import cluster_unknowns
    return cluster_unknowns(C(request))


@router.patch("/unknowns/{uid}")
def patch_unknown(uid: str, body: schemas.UnknownPatch, request: Request):
    ctx = C(request)
    with ctx.session() as s:
        u = s.get(UnknownRegion, uid)
        if not u:
            raise err(404, "not_found", "unknown region not found")
        for k, v in body.model_dump(exclude_none=True).items():
            setattr(u, k, v)
        return unknown_dict(u, s.get(DJSet, u.set_id))


@router.post("/unknowns/{uid}/rescan")
def rescan_unknown(uid: str, request: Request, mode: str = "hunter"):
    ctx = C(request)
    with ctx.session() as s:
        u = s.get(UnknownRegion, uid)
        if not u:
            raise err(404, "not_found", "unknown region not found")
        set_id, region = u.set_id, (u.start_ms, u.end_ms)
    try:
        job_id = create_job(ctx, set_id, mode, options={"focus": list(region)})
    except ValueError as e:
        raise err(400, "cannot_scan", str(e)) from e
    return {"job_id": job_id}


# ---------------------------------------------------------------- library & discoveries
@router.post("/library/index")
async def library_index(body: schemas.IndexRequest, request: Request):
    from app.library.indexer import index_files

    ctx = C(request)
    paths = [Path(p).expanduser() for p in body.paths]
    missing = [str(p) for p in paths if not p.exists()]
    if missing:
        raise err(400, "not_found", f"paths not found: {missing[:5]}")
    rep = await asyncio.to_thread(index_files, ctx, paths)
    return {"added": rep.added, "skipped": rep.skipped, "failed": rep.failed, "errors": (rep.errors or [])[:50]}


@router.get("/library")
def library(request: Request, q: str | None = None, limit: int = Query(500, le=10_000), offset: int = 0):
    ctx = C(request)
    with ctx.session() as s:
        stmt = select(MusicLibraryEntry).order_by(MusicLibraryEntry.artist, MusicLibraryEntry.title)
        if q:
            stmt = stmt.where(MusicLibraryEntry.artist.ilike(f"%{q}%") | MusicLibraryEntry.title.ilike(f"%{q}%"))
        total = s.scalar(select(func.count()).select_from(MusicLibraryEntry))
        items = [{"id": e.id, "artist": e.artist, "title": e.title, "version": e.version, "album": e.album,
                  "label": e.label, "year": e.year, "bpm": e.bpm, "key": e.key, "duration_ms": e.duration_ms,
                  "path": e.path, "status": e.status} for e in s.scalars(stmt.limit(limit).offset(offset))]
        return {"total": total, "items": items}


@router.get("/tracks")
def tracks(request: Request, q: str | None = None, limit: int = Query(500, le=10_000), offset: int = 0):
    """Global Discovery Library: identified recordings with occurrence stats (analysed sets only)."""
    ctx = C(request)
    with ctx.session() as s:
        occ = (select(TrackOccurrence.recording_id, func.count().label("plays"),
                      func.count(func.distinct(DJSet.dj)).label("djs"),
                      func.min(TrackOccurrence.created_at).label("first_seen"),
                      func.max(TrackOccurrence.created_at).label("last_seen"))
               .join(DJSet, DJSet.id == TrackOccurrence.set_id)
               .where(TrackOccurrence.status.in_(["confirmed", "likely", "manual"]))
               .group_by(TrackOccurrence.recording_id).subquery())
        stmt = select(Recording, occ.c.plays, occ.c.djs, occ.c.first_seen, occ.c.last_seen).join(
            occ, occ.c.recording_id == Recording.id).order_by(occ.c.plays.desc(), Recording.artist)
        if q:
            stmt = stmt.where(Recording.artist.ilike(f"%{q}%") | Recording.title.ilike(f"%{q}%"))
        from app.playlists.service import track_facts

        page = s.execute(stmt.limit(limit).offset(offset)).all()
        facts = track_facts(s, [r.id for r, *_ in page])
        out = []
        for r, plays, djs, fs, ls in page:
            f = facts.get(r.id, {})
            out.append({"id": r.id, "artist": r.artist, "title": r.title, "version": r.version, "label": r.label,
                        "year": r.year, "bpm": r.bpm, "key": r.key, "plays": plays, "djs": djs,
                        "favorite": r.favorite, "owned": f.get("owned", False), "prepool": r.prepool,
                        "library_status": f.get("library_status"), "status": f.get("status"),
                        "first_seen": fs.isoformat() + "Z", "last_seen": ls.isoformat() + "Z"})
        return out


@router.post("/maintenance/backup")
def backup(request: Request):
    from datetime import UTC, datetime

    from app.db.session import backup_sqlite

    ctx = C(request)
    dest = ctx.settings.backups_dir / f"djih-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.sqlite3"
    backup_sqlite(ctx.settings.db_path, dest)
    return {"path": str(dest), "size": dest.stat().st_size}


@router.get("/maintenance/diagnostics")
def diagnostics(request: Request):
    import platform

    ctx = C(request)
    usage = shutil.disk_usage(ctx.settings.data_dir)
    return {"platform": platform.platform(), "python": platform.python_version(), "ffmpeg": tool_version("ffmpeg"),
            "ffprobe": tool_version("ffprobe"), "data_dir": str(ctx.settings.data_dir),
            "disk_free_gb": round(usage.free / 1e9, 1), "db_size_mb": round(ctx.settings.db_path.stat().st_size / 1e6, 2)}
