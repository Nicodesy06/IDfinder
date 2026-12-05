"""Background worker: claims persistent jobs with a lease; restart-safe; one job at a time by default."""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import threading
import time
import uuid
from datetime import datetime

from sqlalchemy import or_, select

from app.core.context import AppContext
from app.db.models import AudioAsset, ScanJob, utcnow
from app.workers.scan_engine import ScanEngine

log = logging.getLogger(__name__)


def claim_next(ctx: AppContext, worker_id: str) -> str | None:
    now = utcnow()
    with ctx.session() as s:
        cands = s.scalars(select(ScanJob).where(
            or_(ScanJob.status == "queued",
                (ScanJob.status == "running") & (or_(ScanJob.lease_until.is_(None), ScanJob.lease_until < now)),
                ScanJob.status == "rate_limited")).order_by(ScanJob.created_at)).all()
        for j in cands:
            if j.status == "rate_limited":
                ra = (j.options or {}).get("retry_at")
                if ra and datetime.fromisoformat(ra) > now:
                    continue
            j.lease_owner = worker_id
            j.lease_until = now
            j.status = "running"
            return j.id
    return None


def ensure_peaks(ctx: AppContext) -> None:
    from app.audio.peaks import compute_peaks

    with ctx.session() as s:
        todo = s.scalars(select(AudioAsset).where(AudioAsset.peaks_ready.is_(False)).limit(3)).all()
        for a in todo:
            try:
                compute_peaks(a.path, ctx.settings.peaks_dir / f"{a.sha256}.npy")
                a.peaks_ready = True
            except Exception as e:  # noqa: BLE001 - keep worker alive, peaks are optional
                log.warning("peaks failed for %s: %s", a.id, e)
                a.peaks_ready = True  # don't retry forever; UI falls back to no waveform


class Worker:
    def __init__(self, ctx: AppContext, poll_s: float = 1.0):
        self.ctx = ctx
        self.poll_s = poll_s
        self.worker_id = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="djih-worker", daemon=True)
        self._thread.start()
        self._pthread = threading.Thread(target=self._ploop, name="djih-playlist-worker", daemon=True)
        self._pthread.start()

    def stop(self, timeout: float = 10) -> None:
        self._stop.set()
        for t in (self._thread, getattr(self, "_pthread", None)):
            if t:
                t.join(timeout)

    def _ploop(self) -> None:
        while not self._stop.is_set():
            try:
                busy = self.run_playlist_once()
            except Exception:  # noqa: BLE001
                log.exception("playlist job failed")
                busy = False
            if not busy:
                self._stop.wait(self.poll_s * 2)

    def run_playlist_once(self) -> bool:
        """Playlist queue is separate from the scan queue."""
        from app.db.models import PlaylistJob
        from app.workers.playlist_jobs import PlaylistPusher

        now = utcnow()
        with self.ctx.session() as s:
            j = s.scalar(select(PlaylistJob).where(or_(
                PlaylistJob.status == "queued",
                (PlaylistJob.status == "quota_exhausted") & (PlaylistJob.retry_at.is_not(None)) & (PlaylistJob.retry_at < now)))
                .order_by(PlaylistJob.created_at).limit(1))
            if j is None:
                return False
            jid = j.id
        PlaylistPusher(self.ctx).run(jid)
        return True

    def run_once(self) -> bool:
        ensure_peaks(self.ctx)
        job_id = claim_next(self.ctx, self.worker_id)
        if not job_id:
            return False
        asyncio.run(ScanEngine(self.ctx, self.worker_id).run_job(job_id, should_stop=self._stop.is_set))
        return True

    WATCHLIST_EVERY_S = 900

    def _maybe_watchlist(self) -> None:
        now = time.monotonic()
        if now - getattr(self, "_last_watch", -1e9) < self.WATCHLIST_EVERY_S:
            return
        self._last_watch = now
        from app.workers.watchlist import run_watchlist_once
        try:
            run_watchlist_once(self.ctx)
        except Exception:  # noqa: BLE001
            log.exception("watchlist scheduling failed")

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._maybe_watchlist()
            try:
                busy = self.run_once()
            except Exception:  # noqa: BLE001
                log.exception("worker iteration failed")
                busy = False
            if not busy:
                self._stop.wait(self.poll_s)
