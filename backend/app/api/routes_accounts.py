"""Connected accounts (YouTube) and playlist push jobs."""

from __future__ import annotations

import html
import webbrowser

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from app.api import schemas
from app.api.routes import C, err
from app.core import secrets as sec
from app.db.models import CatalogMapping, PlaylistJob, PlaylistJobItem, Recording
from app.playlists import youtube
from app.workers.playlist_jobs import create_push_job, estimate_job, quota_for

router = APIRouter()
public_router = APIRouter()  # OAuth redirect target (validated by state, no bearer token possible)


def _redirect_uri(request: Request) -> str:
    port = request.url.port or 80
    return f"http://127.0.0.1:{port}/oauth/youtube/callback"


@router.get("/accounts")
def accounts(request: Request):
    ctx = C(request)
    return {"secret_store": sec.backend_name(),
            "youtube": {"configured": youtube.configured(), "connected": youtube.connected(),
                        "state": "ready" if youtube.connected() else "auth_required" if youtube.configured()
                        else "not_configured", "quota": quota_for(ctx).summary(),
                        "note": "Uses your own Google Cloud OAuth client (Desktop app). Apps in Testing mode get "
                                "refresh tokens that expire after 7 days: reconnect when asked."},
            "spotify": {"state": "subscription_required", "note": "Development Mode requires the app owner's Premium."},
            "soundcloud": {"state": "not_available", "note": "New API credentials require Artist Pro."},
            "soundiiz": {"state": "export_only", "note": "TXT/CSV export, max 200 tracks per transfer."}}


@router.put("/accounts/youtube/client")
def set_client(body: schemas.YouTubeClientConfig):
    sec.set_secret(youtube.K_CLIENT_ID, body.client_id.strip())
    if body.client_secret:
        sec.set_secret(youtube.K_CLIENT_SECRET, body.client_secret.strip())
    return {"configured": True}


@router.post("/accounts/youtube/connect")
def connect(request: Request, open_browser: bool = True):
    try:
        url = youtube.start_auth(_redirect_uri(request))
    except ValueError as e:
        raise err(400, "not_configured", str(e)) from e
    opened = False
    host = request.client.host if request.client else ""
    if open_browser and host in ("127.0.0.1", "::1", "localhost"):
        try:
            opened = webbrowser.open(url)  # system browser, not an embedded webview
        except Exception:  # noqa: BLE001
            opened = False
    return {"auth_url": url, "opened_browser": opened}


@router.post("/accounts/youtube/disconnect")
def disconnect():
    youtube.disconnect()
    return {"connected": False}


@public_router.get("/oauth/youtube/callback", include_in_schema=False)
def callback(state: str = "", code: str = "", error: str = ""):
    if error:
        msg = f"Authorisation cancelled: {html.escape(error)}"
    else:
        try:
            youtube.finish_auth(state, code)
            msg = "YouTube connected. You can close this tab and return to DJ ID Hunter."
        except ValueError as e:
            msg = f"Connection failed: {html.escape(str(e))}"
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><body style='background:#0b0b0c;color:#ececef;"
                        f"font-family:system-ui;padding:40px'><h2>DJ ID Hunter</h2><p>{msg}</p></body>")


@router.get("/playlists/{pid}/push/estimate")
def push_estimate(pid: str, request: Request, existing: bool = False):
    return estimate_job(C(request), pid, create=not existing)


@router.post("/playlists/{pid}/push")
def push(pid: str, body: schemas.PushRequest, request: Request):
    ctx = C(request)
    if not youtube.connected():
        raise err(400, "auth_required", "Connect your YouTube account in Settings first")
    try:
        jid = create_push_job(ctx, pid, body.provider, body.target_playlist_id, body.privacy, body.accept_likely,
                              body.title)
    except KeyError as e:
        raise err(404, "not_found", "playlist not found") from e
    except ValueError as e:
        raise err(400, "bad_request", str(e)) from e
    return {"job_id": jid}


def pj_dict(j: PlaylistJob) -> dict:
    c = {k: v for k, v in (j.counters or {}).items() if k != "existing_ids"}
    return {"id": j.id, "playlist_id": j.playlist_id, "provider": j.provider, "status": j.status, "counters": c,
            "external_playlist_id": j.external_playlist_id, "error": j.error, "options": j.options,
            "external_url": f"https://www.youtube.com/playlist?list={j.external_playlist_id}" if j.external_playlist_id else None,
            "retry_at": j.retry_at.isoformat() + "Z" if j.retry_at else None, "created_at": j.created_at.isoformat() + "Z"}


@router.get("/playlist-jobs")
def list_pjobs(request: Request):
    with C(request).session() as s:
        return [pj_dict(j) for j in s.scalars(select(PlaylistJob).order_by(PlaylistJob.created_at.desc()).limit(100))]


@router.get("/playlist-jobs/{jid}")
def get_pjob(jid: str, request: Request):
    with C(request).session() as s:
        j = s.get(PlaylistJob, jid)
        if not j:
            raise err(404, "not_found", "job not found")
        items = s.execute(select(PlaylistJobItem, Recording).outerjoin(Recording, Recording.id == PlaylistJobItem.recording_id)
                          .where(PlaylistJobItem.job_id == jid).order_by(PlaylistJobItem.position)).all()
        maps = {m.recording_id: m for m in s.scalars(select(CatalogMapping).where(CatalogMapping.provider == "youtube",
                CatalogMapping.recording_id.in_([i.recording_id for i, _ in items])))}
        return {**pj_dict(j), "items": [
            {"id": i.id, "position": i.position, "status": i.status, "video_id": i.external_id, "note": i.note,
             "artist": r.artist if r else None, "title": r.title if r else None, "version": r.version if r else None,
             "candidates": (maps[i.recording_id].candidates if i.recording_id in maps else [])[:5]
             if i.status == "needs_review" else []} for i, r in items]}


@router.post("/playlist-jobs/{jid}/{action}")
def pjob_action(jid: str, action: str, request: Request):
    if action not in ("pause", "resume", "cancel"):
        raise err(400, "bad_action", "pause, resume or cancel")
    with C(request).session() as s:
        j = s.get(PlaylistJob, jid)
        if not j:
            raise err(404, "not_found", "job not found")
        if action == "resume":
            if j.status in ("paused", "quota_exhausted", "auth_expired", "needs_review", "partial", "failed"):
                j.status, j.retry_at, j.error = "queued", None, None
        elif j.status == "running":
            j.requested_action = action
        else:
            j.status = "paused" if action == "pause" else "cancelled"
        return pj_dict(j)


@router.post("/playlist-jobs/{jid}/items/{item_id}/choose")
def choose(jid: str, item_id: str, body: schemas.ReviewChoice, request: Request):
    """Resolve an ambiguous item: pick a candidate (stored as manual mapping) or skip it."""
    with C(request).session() as s:
        it = s.get(PlaylistJobItem, item_id)
        if not it or it.job_id != jid:
            raise err(404, "not_found", "item not found")
        if body.video_id is None:
            it.status, it.note = "skipped", "skipped by user"
            return {"status": it.status}
        m = s.scalar(select(CatalogMapping).where(CatalogMapping.recording_id == it.recording_id,
                                                  CatalogMapping.provider == "youtube"))
        if m is None or body.video_id not in [c.get("video_id") for c in (m.candidates or [])]:
            raise err(400, "bad_choice", "choose one of the proposed candidates")
        m.match, m.external_id, m.reason = "manual", body.video_id, "chosen by user"
        it.external_id, it.status = body.video_id, "resolved"
        return {"status": it.status}
