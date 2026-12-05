"""Persistent playlist push jobs (separate queue from scans). Checkpoint per item; verify remote state before
retrying an uncertain insert so retries never create duplicates; pause on quota / auth problems."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select

from app.catalog.youtube_resolver import classify, score
from app.core.context import AppContext
from app.db.models import CatalogMapping, Playlist, PlaylistJob, PlaylistJobItem, Recording, utcnow
from app.playlists import service
from app.playlists.quota import COST, QuotaExhausted, YouTubeQuota, next_reset
from app.playlists.youtube import AuthExpired, YouTubeClient, YouTubeQuotaError, YouTubeTransient

log = logging.getLogger(__name__)
MAX_TRIES = 3


def quota_for(ctx: AppContext) -> YouTubeQuota:
    return YouTubeQuota(lambda: ctx.get_kv("yt_quota"), lambda v: ctx.set_kv("yt_quota", v))


def create_push_job(ctx: AppContext, playlist_id: str, provider: str = "youtube", target: str | None = None,
                    privacy: str = "private", accept_likely: bool = True, title: str | None = None) -> str:
    if provider != "youtube":
        raise ValueError("only the youtube destination is implemented")
    if privacy not in ("private", "unlisted", "public"):
        raise ValueError("bad privacy")
    with ctx.session() as s:
        pl = s.get(Playlist, playlist_id)
        if pl is None:
            raise KeyError(playlist_id)
        items = [i for i in service.all_items(s, pl) if i["kind"] == "track"]
        job = PlaylistJob(playlist_id=playlist_id, provider=provider, external_playlist_id=target,
                          options={"privacy": privacy, "accept_likely": accept_likely, "title": title or pl.name,
                                   "append_existing": bool(target)}, counters={"total": len(items)})
        s.add(job)
        s.flush()
        s.add_all([PlaylistJobItem(job_id=job.id, position=n, recording_id=i["recording_id"])
                   for n, i in enumerate(items, 1)])
        return job.id


class PlaylistPusher:
    def __init__(self, ctx: AppContext, client: Any = None, quota: YouTubeQuota | None = None):
        self.ctx = ctx
        self.client = client or YouTubeClient()
        self.quota = quota or quota_for(ctx)

    def _bump(self, job: PlaylistJob, key: str, n: int = 1) -> None:
        c = dict(job.counters or {})
        c[key] = c.get(key, 0) + n
        job.counters = c

    def _pause(self, job_id: str, status: str, error: str, retry_at: datetime | None = None) -> str:
        with self.ctx.session() as s:
            j = s.get(PlaylistJob, job_id)
            j.status, j.error = status, error
            j.retry_at = retry_at.astimezone().replace(tzinfo=None) if retry_at else None
        return status

    def resolve(self, s, rec: Recording, accept_likely: bool) -> CatalogMapping:
        m = s.scalar(select(CatalogMapping).where(CatalogMapping.recording_id == rec.id,
                                                  CatalogMapping.provider == "youtube"))
        if m and m.match in ("exact", "likely", "manual", "missing"):
            return m
        self.quota.check("search")
        q = f"{rec.artist} {rec.title}" + (f" {rec.version}" if rec.version else "")
        results = self.client.search_videos(q)
        self.quota.spend("search")
        ids = [r["id"]["videoId"] for r in results if isinstance(r.get("id"), dict) and r["id"].get("videoId")]
        details = {}
        if ids:
            self.quota.check("videos.list")
            for v in self.client.videos(ids):
                details[v["id"]] = v
            self.quota.spend("videos.list")
        scored = []
        for r in results:
            vid = (r.get("id") or {}).get("videoId")
            if not vid:
                continue
            d = details.get(vid, {})
            if (d.get("status") or {}).get("privacyStatus") == "private":
                continue
            sc, why = score({**r, **d, "snippet": r.get("snippet", {})}, rec.artist, rec.title, rec.version, rec.duration_ms)
            scored.append({"video_id": vid, "title": (r.get("snippet") or {}).get("title"), "score": sc, "why": why})
        scored.sort(key=lambda x: -x["score"])
        best = scored[0] if scored else None
        match = classify(best["score"] if best else 0, scored[1]["score"] if len(scored) > 1 else 0)
        if m is None:
            m = CatalogMapping(recording_id=rec.id, provider="youtube", match=match)
            s.add(m)
        m.match = match
        m.external_id = best["video_id"] if best and match != "missing" else None
        m.score = best["score"] if best else None
        m.title = best["title"] if best else None
        m.reason = ", ".join(best["why"]) if best else "no results"
        m.candidates = scored[:5]
        m.checked_at = utcnow()
        s.flush()
        return m

    def run(self, job_id: str, max_items: int | None = None) -> str:
        with self.ctx.session() as s:
            job = s.get(PlaylistJob, job_id)
            if job.status in ("completed", "cancelled", "failed"):
                return job.status
            job.status, job.error, job.retry_at = "running", None, None
        done = 0
        try:
            while True:
                with self.ctx.session() as s:
                    job = s.get(PlaylistJob, job_id)
                    if job.requested_action in ("pause", "cancel"):
                        job.status = "paused" if job.requested_action == "pause" else "cancelled"
                        job.requested_action = None
                        return job.status
                    it = s.scalar(select(PlaylistJobItem).where(
                        PlaylistJobItem.job_id == job_id,
                        or_(PlaylistJobItem.status == "pending", PlaylistJobItem.status == "resolved",
                            PlaylistJobItem.status == "uncertain"))
                        .order_by(PlaylistJobItem.position).limit(1))
                    if it is None:
                        return self._finish(s, job)
                    if max_items is not None and done >= max_items:
                        return "interrupted"
                    opts = job.options or {}
                    if it.status == "pending":
                        rec = s.get(Recording, it.recording_id)
                        m = self.resolve(s, rec, opts.get("accept_likely", True))
                        if m.match == "exact" or (m.match == "likely" and opts.get("accept_likely", True)) or m.match == "manual":
                            it.external_id, it.status = m.external_id, "resolved"
                        elif m.match == "missing":
                            it.status, it.note = "missing", m.reason
                            self._bump(job, "missing")
                        else:
                            it.status, it.note = "needs_review", f"{m.match}: {m.title}"
                            self._bump(job, "needs_review")
                        continue
                    # ensure the destination playlist exists (created once, private by default)
                    if not job.external_playlist_id:
                        self.quota.check("playlists.insert")
                        job.external_playlist_id = self.client.create_playlist(
                            opts.get("title", "DJ ID Hunter"), "Created with DJ ID Hunter", opts.get("privacy", "private"))
                        self.quota.spend("playlists.insert")
                        s.commit()
                    if it.status == "uncertain":
                        # a previous insert may have succeeded remotely: verify before retrying
                        self.quota.check("playlistItems.list", reserve=False)
                        remote = self.client.list_items(job.external_playlist_id)
                        self.quota.spend("playlistItems.list", max(1, -(-len(remote) // 50)))
                        hit = next((r for r in remote if (r.get("snippet", {}).get("resourceId") or {}).get("videoId")
                                    == it.external_id), None)
                        if hit:
                            it.status, it.remote_item_id = "added", hit["id"]
                            self._bump(job, "added")
                            self._bump(job, "verified_after_uncertain")
                            continue
                        it.status = "resolved"
                    if (job.options or {}).get("append_existing") and not (job.counters or {}).get("existing_checked"):
                        # avoid duplicates when appending to an existing playlist
                        self.quota.check("playlistItems.list", reserve=False)
                        remote = self.client.list_items(job.external_playlist_id)
                        self.quota.spend("playlistItems.list", max(1, -(-len(remote) // 50)))
                        c = dict(job.counters or {})
                        c["existing_checked"] = 1
                        c["existing_ids"] = [(r.get("snippet", {}).get("resourceId") or {}).get("videoId") for r in remote]
                        job.counters = c
                    if it.external_id in ((job.counters or {}).get("existing_ids") or []):
                        it.status, it.note = "skipped", "already in destination playlist"
                        self._bump(job, "skipped_existing")
                        continue
                    self.quota.check("playlistItems.insert")
                    it.tries += 1
                    item_id, ext_pl, vid = it.id, job.external_playlist_id, it.external_id
                # network call outside the transaction; mark uncertain if the outcome is unknown
                try:
                    remote_id = self.client.insert_item(ext_pl, vid)
                except YouTubeTransient:
                    with self.ctx.session() as s:
                        it = s.get(PlaylistJobItem, item_id)
                        it.status = "uncertain" if it.tries < MAX_TRIES else "error"
                        self._bump(s.get(PlaylistJob, job_id), "transient_errors")
                    continue
                self.quota.spend("playlistItems.insert")
                with self.ctx.session() as s:
                    it = s.get(PlaylistJobItem, item_id)
                    it.status, it.remote_item_id = "added", remote_id
                    self._bump(s.get(PlaylistJob, job_id), "added")
                done += 1
        except QuotaExhausted as e:
            return self._pause(job_id, "quota_exhausted", str(e), e.reset_at)
        except YouTubeQuotaError as e:
            self.quota.mark_exhausted("units")
            return self._pause(job_id, "quota_exhausted", f"YouTube reported {e}", next_reset())
        except AuthExpired as e:
            return self._pause(job_id, "auth_expired", f"Reconnect YouTube: {e}")
        except YouTubeTransient as e:
            return self._pause(job_id, "paused", f"temporary YouTube error: {e}")

    def _finish(self, s, job: PlaylistJob) -> str:
        rows = s.scalars(select(PlaylistJobItem.status).where(PlaylistJobItem.job_id == job.id)).all()
        c = dict(job.counters or {})
        for k in ("added", "missing", "needs_review", "skipped", "error"):
            c[f"final_{k}"] = sum(1 for r in rows if r == k)
        c.pop("existing_ids", None)
        job.counters = c
        job.status = "needs_review" if c["final_needs_review"] else (
            "completed" if c["final_added"] + c["final_skipped"] == len(rows) else "partial")
        return job.status


def estimate_job(ctx: AppContext, playlist_id: str, create: bool = True) -> dict:
    with ctx.session() as s:
        pl = s.get(Playlist, playlist_id)
        its = [i for i in service.all_items(s, pl) if i["kind"] == "track"]
        mapped = set(s.scalars(select(CatalogMapping.recording_id).where(
            CatalogMapping.provider == "youtube", CatalogMapping.match.in_(["exact", "likely", "manual"]))))
        new = sum(1 for i in its if i["recording_id"] not in mapped)
    est = YouTubeQuota.estimate(new, len(its), create)
    return {**est, "tracks": len(its), "already_mapped": len(its) - new, "cost_insert_units": COST["playlistItems.insert"],
            "quota": quota_for(ctx).summary()}
