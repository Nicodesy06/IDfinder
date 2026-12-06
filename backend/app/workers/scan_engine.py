"""Scan engine: executes planner passes window by window with transactional checkpoints.

Resumable: every window is a DB row; pass progress lives on the job. Restart = continue where it stopped.
"""

from __future__ import annotations

import logging
import math
import time
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import PIPELINE_VERSION
from app.audio import transforms as tf
from app.audio.ffmpeg import FFmpegError, decode_pcm
from app.core.context import AppContext
from app.db.models import (
    AudioAsset,
    DJSet,
    RecognitionAttempt,
    RecognitionEvidence,
    Recording,
    ScanJob,
    ScanWindow,
    TrackOccurrence,
    UnknownRegion,
    utcnow,
)
from app.library.recordings import get_or_create_recording
from app.recognition import fusion, planner
from app.recognition.base import Candidate, Sample, Status

log = logging.getLogger(__name__)

NO_MATCH_TTL_EXTERNAL = timedelta(days=30)
MAX_TRIES = 3
LOCAL_FIRST_BONUS = 1000
LEASE = timedelta(seconds=60)


class JobInterrupted(Exception):
    pass


def create_job(ctx: AppContext, set_id: str, mode: str = "deep", providers: list[str] | None = None,
               options: dict[str, Any] | None = None) -> str:
    if mode not in planner.MODES:
        raise ValueError(f"unknown mode {mode}")
    enabled = ctx.enabled_providers()
    provs = [p for p in (providers or enabled) if p in enabled]
    if not provs:
        raise ValueError("no recognition provider enabled")
    with ctx.session() as s:
        st = s.get(DJSet, set_id)
        if st is None or st.asset_id is None:
            raise ValueError("set has no audio asset")
        asset = s.get(AudioAsset, st.asset_id)
        hours = asset.duration_ms / 3_600_000
        budget = math.ceil(hours * planner.MODES[mode]["ext_budget_per_hour"])
        job = ScanJob(set_id=set_id, mode=mode, providers=provs, options=options or {}, counters={},
                      external_budget=budget, pipeline_version=PIPELINE_VERSION)
        s.add(job)
        s.flush()
        return job.id


class ScanEngine:
    def __init__(self, ctx: AppContext, worker_id: str = "worker"):
        self.ctx = ctx
        self.worker_id = worker_id

    # ------------------------------------------------------------------ main loop
    async def run_job(self, job_id: str, max_windows: int | None = None, should_stop=None) -> str:
        processed = 0
        with self.ctx.session() as s:
            job = s.get(ScanJob, job_id)
            if job is None:
                raise KeyError(job_id)
            if job.status in ("completed", "cancelled", "failed"):
                return job.status
            job.status = "running"
            job.error = None
            job.started_at = job.started_at or utcnow()
            job.lease_owner = self.worker_id
            job.lease_until = utcnow() + LEASE
        try:
            while True:
                with self.ctx.session() as s:
                    job = s.get(ScanJob, job_id)
                    action = job.requested_action
                    if action in ("pause", "cancel"):
                        job.status = "paused" if action == "pause" else "cancelled"
                        job.requested_action = None
                        job.lease_owner = None
                        job.lease_until = None
                        if action == "cancel":
                            job.finished_at = utcnow()
                            s.execute(delete(ScanWindow).where(ScanWindow.job_id == job_id,
                                                               ScanWindow.status == "pending"))
                        return job.status
                    job.lease_until = utcnow() + LEASE
                    passes = planner.MODES[job.mode]["passes"]
                    counters = dict(job.counters or {})
                    if counters.get("generated_pass") != job.pass_index:
                        if job.pass_index >= len(passes):
                            self._finalize(s, job)
                            return job.status
                        n = self._generate_pass(s, job, passes[job.pass_index])
                        counters = dict(job.counters or {})
                        counters["generated_pass"] = job.pass_index
                        counters[f"pass_{job.pass_index}_{passes[job.pass_index]}_windows"] = n
                        counters["matches_at_pass_start"] = counters.get("matches", 0)
                        job.counters = counters
                        job.phase = passes[job.pass_index]
                        continue
                    w = s.scalar(select(ScanWindow).where(ScanWindow.job_id == job_id, ScanWindow.status == "pending")
                                 .order_by(ScanWindow.priority.desc(), ScanWindow.start_ms).limit(1))
                    if w is None:
                        self._persist_fusion(s, job)
                        job.pass_index += 1
                        continue
                    wid = w.id
                if (max_windows is not None and processed >= max_windows) or (should_stop and should_stop()):
                    raise JobInterrupted()
                outcome = await self._process_window(job_id, wid)
                processed += 1
                if outcome == "rate_limited":
                    return "rate_limited"
        except JobInterrupted:
            with self.ctx.session() as s:
                job = s.get(ScanJob, job_id)
                job.lease_owner = None
                job.lease_until = None
            return "interrupted"
        except Exception as e:  # unexpected: record and fail the job, keep checkpoints
            log.exception("job %s failed", job_id)
            with self.ctx.session() as s:
                job = s.get(ScanJob, job_id)
                job.status = "failed"
                job.error = f"{e.__class__.__name__}: {e}"[:2000]
                job.lease_owner = None
                job.lease_until = None
            return "failed"

    # ------------------------------------------------------------------ planning
    def _queried_starts(self, s: Session, job: ScanJob, provider: str) -> list[int]:
        rows = s.scalars(select(ScanWindow.start_ms).join(ScanJob, ScanJob.id == ScanWindow.job_id).where(
            ScanJob.set_id == job.set_id, ScanWindow.provider == provider, ScanWindow.transform == "none",
            ScanWindow.status.in_(["done", "pending"])))
        return sorted(rows)

    def _generate_pass(self, s: Session, job: ScanJob, pass_name: str) -> int:
        cfg = planner.MODES[job.mode]
        asset = s.get(AudioAsset, s.get(DJSet, job.set_id).asset_id)
        dur = asset.duration_ms
        counters = job.counters or {}
        if pass_name == "gap" and job.pass_index > 1:
            # stop repeating gap passes that bring no new information
            prev_gap = [k for k in counters if k.endswith("_gap_windows")]
            if prev_gap and counters.get("matches", 0) == counters.get("matches_at_pass_start", 0):
                return 0
        segs = self._segments(s, job.set_id, dur)
        regions = fusion.unknown_regions(segs, dur, min_ms=20_000)
        total = 0
        for pname in job.providers:
            try:
                caps = self.ctx.get_provider(pname).capabilities
            except KeyError:
                continue
            win = caps.preferred_window_ms
            ext_left = max(0, job.external_budget - job.external_used) if caps.external else 10_000
            queried = self._queried_starts(s, job, pname)
            focus = (job.options or {}).get("focus")
            if pass_name == "coarse":
                step = cfg["gap_spacing_ms"] if focus else (
                    max(cfg["step_ms"], cfg.get("ext_step_ms", 0)) if caps.external else cfg["step_ms"])
                specs = planner.coarse_windows(dur, win, step)
            elif pass_name == "gap":
                specs = planner.gap_windows(regions, queried, win, cfg["gap_spacing_ms"], dur,
                                            budget=min(ext_left, 400))
            elif pass_name == "boundary":
                pairs = [(a.last_end_ms, b.first_ms) for a, b in zip(segs, segs[1:], strict=False)]
                specs = planner.boundary_windows(pairs, queried, win, dur, budget=min(ext_left, 100))
            elif pass_name == "recovery":
                specs = planner.recovery_windows(regions, win, dur, budget=min(ext_left, 300), external=caps.external)
            elif pass_name == "extend":
                tsegs = []
                for x in segs:
                    ts = {e.transform for e in x.evs if e.provider == pname and e.transform.startswith("speed:")
                          and e.strength in ("strong", "verystrong")}
                    if ts and x.status != "manual":
                        tsegs += [(x.est_start_ms, x.est_end_ms, t) for t in ts]
                q2 = set(s.execute(select(ScanWindow.start_ms, ScanWindow.transform).where(
                    ScanWindow.job_id == job.id, ScanWindow.provider == pname)).all())
                specs = planner.extend_windows(tsegs, q2, win, cfg["gap_spacing_ms"] * 2, dur,
                                               budget=min(ext_left, 100))
            elif pass_name == "recheck":
                spans = [(x.first_ms, x.last_end_ms) for x in segs]
                specs = planner.recheck_windows(spans, queried, win, dur, budget=min(ext_left, 40))
            else:
                specs = []
            if focus:  # targeted rescan of one region (Unknown ID Library)
                fa, fb = int(focus[0]), int(focus[1])
                specs = [sp for sp in specs if fa - win <= sp.start_ms <= fb]
            existing = set(s.execute(select(ScanWindow.start_ms, ScanWindow.duration_ms, ScanWindow.transform)
                                     .where(ScanWindow.job_id == job.id, ScanWindow.provider == pname)).all())
            for sp in specs:
                if (sp.start_ms, sp.duration_ms, sp.transform) in existing:
                    continue
                existing.add((sp.start_ms, sp.duration_ms, sp.transform))
                # local (free, fast) windows first: external providers are then skipped where the
                # library already identified the audio
                prio = sp.priority + (0 if caps.external else LOCAL_FIRST_BONUS)
                s.add(ScanWindow(job_id=job.id, pass_name=pass_name, start_ms=sp.start_ms, duration_ms=sp.duration_ms,
                                 transform=sp.transform, provider=pname, priority=prio))
                total += 1
        s.flush()
        return total

    # ------------------------------------------------------------------ execution
    async def _process_window(self, job_id: str, window_id: str) -> str:
        with self.ctx.session() as s:
            w = s.get(ScanWindow, window_id)
            job = s.get(ScanJob, job_id)
            asset = s.get(AudioAsset, s.get(DJSet, job.set_id).asset_id)
            provider = self.ctx.get_provider(w.provider)
            caps = provider.capabilities
            key = dict(asset_sha256=asset.sha256, start_ms=w.start_ms, duration_ms=w.duration_ms,
                       transform=w.transform, provider=w.provider, provider_version=caps.version,
                       pipeline_version=PIPELINE_VERSION)
            cached = s.scalar(select(RecognitionAttempt).where(
                *[getattr(RecognitionAttempt, k) == v for k, v in key.items()],
                RecognitionAttempt.status.in_([Status.MATCH.value, Status.NO_MATCH.value]),
                (RecognitionAttempt.expires_at.is_(None)) | (RecognitionAttempt.expires_at > utcnow()),
            ).order_by(RecognitionAttempt.created_at.desc()).limit(1))
            if cached is None and caps.external and self._covered_locally(s, job, w.start_ms, w.duration_ms):
                w.status = "skipped"
                w.result_status = "COVERED_LOCAL"
                self._bump(job, "skipped_covered")
                return "skipped"
            if cached is None and caps.external and job.external_used >= job.external_budget:
                w.status = "skipped"
                w.result_status = "BUDGET_EXHAUSTED"
                self._bump(job, "skipped_budget")
                return "skipped"
            asset_path = asset.path
            win = (w.start_ms, w.duration_ms, w.transform)
        cache_hit = cached is not None
        if cache_hit:
            attempt_id, status = cached.id, Status(cached.status)
            err_text = None
            candidates = [Candidate.from_json(c) for c in cached.candidates or []]
            retry_after = None
            raw_score = cached.raw_score
        else:
            channel_mode, speed = tf.parse(win[2])
            t0 = time.monotonic()
            try:
                pcm = decode_pcm(asset_path, win[0], win[1], sr=caps.sample_rate, channel_mode=channel_mode)
                pcm = tf.invert_speed(pcm, speed)
                res = await provider.recognize(Sample(pcm=pcm, sr=caps.sample_rate, start_ms=win[0],
                                                      duration_ms=win[1], transform=win[2],
                                                      asset_sha256=key["asset_sha256"]))
            except FFmpegError as e:
                from app.recognition.base import RecognitionResult

                res = RecognitionResult(Status.UNSUPPORTED, w.provider, error=f"decode: {e}")
            status, candidates, retry_after, raw_score = res.status, res.candidates, res.retry_after_s, res.raw_score
            err_text = res.error
            elapsed_ms = int((time.monotonic() - t0) * 1000)  # includes provider pacing: real wall time
            with self.ctx.session() as s:
                expires = None
                if status == Status.NO_MATCH and caps.external:
                    expires = utcnow() + NO_MATCH_TTL_EXTERNAL
                att = RecognitionAttempt(**key, status=status.value, candidates=[c.to_json() for c in candidates],
                                         raw_score=raw_score, error=res.error, expires_at=expires)
                s.add(att)
                if caps.external:
                    s.get(ScanJob, job_id).external_used += 1
                s.flush()
                attempt_id = att.id
        with self.ctx.session() as s:
            w = s.get(ScanWindow, window_id)
            job = s.get(ScanJob, job_id)
            w.attempt_id = attempt_id
            w.result_status = status.value
            if cache_hit:
                self._bump(job, "cache_hits")
            else:
                self._bump(job, f"t_{w.provider}_ms", elapsed_ms)
                self._bump(job, f"n_{w.provider}")
            if status == Status.RATE_LIMITED:
                job.status = "rate_limited"
                opts = dict(job.options or {})
                opts["retry_at"] = (utcnow() + timedelta(seconds=retry_after or 120)).isoformat()
                job.options = opts
                job.lease_owner = None
                job.lease_until = None
                self._bump(job, "rate_limited")
                return "rate_limited"
            if status in (Status.TRANSIENT_ERROR, Status.UNSUPPORTED, Status.RATE_LIMITED) and err_text:
                opts = dict(job.options or {})
                opts["last_error"] = f"{w.provider}: {err_text}"[:300]
                job.options = opts
            if status == Status.TRANSIENT_ERROR:
                tries = int((job.counters or {}).get(f"tries_{window_id}", 0)) + 1
                self._bump(job, "errors")
                if tries >= MAX_TRIES:
                    w.status = "error"
                else:
                    w.priority -= 5
                    c = dict(job.counters)
                    c[f"tries_{window_id}"] = tries
                    job.counters = c
                return "error"
            w.status = "done" if status != Status.UNSUPPORTED else "error"
            self._bump(job, "windows_done")
            if status == Status.MATCH and candidates:
                self._record_evidence(s, job, w, attempt_id, candidates[0], provider.capabilities.catalog)
                self._bump(job, "matches")
                s.flush()
                self._maybe_live_fusion(s, job)
            elif status == Status.NO_MATCH:
                self._bump(job, "no_match")
                if getattr(self, "_live_dirty", False):
                    self._maybe_live_fusion(s, job)
            else:
                self._bump(job, "unsupported")
        return status.value

    def _covered_locally(self, s: Session, job: ScanJob, start_ms: int, dur_ms: int) -> bool:
        """True if confirmed/likely evidence from the local library already explains this window."""
        key = (job.id, job.pass_index, int((job.counters or {}).get("matches", 0)))
        if getattr(self, "_cov_key", None) != key:
            dur = s.get(AudioAsset, s.get(DJSet, job.set_id).asset_id).duration_ms
            segs = self._segments(s, job.set_id, dur)
            self._cov = [(x.first_ms, x.last_end_ms) for x in segs
                         if x.status == "manual" or (x.status in ("confirmed", "likely") and "local" in x.providers)]
            self._cov_key = key
        end = start_ms + dur_ms
        return any(a <= start_ms and end <= b + 2_000 for a, b in self._cov)

    @staticmethod
    def _bump(job: ScanJob, key: str, n: int = 1) -> None:
        c = dict(job.counters or {})
        c[key] = c.get(key, 0) + n
        job.counters = c

    def _record_evidence(self, s: Session, job: ScanJob, w: ScanWindow, attempt_id: str, cand: Candidate,
                         catalog: str) -> None:
        rec = None
        rid = (cand.extra or {}).get("recording_id")
        if rid:
            rec = s.get(Recording, rid)
        if rec is None and cand.external_ids.get("local"):
            meta = None
            from app.db.models import MusicLibraryEntry

            e = s.get(MusicLibraryEntry, cand.external_ids["local"])
            if e and e.recording_id:
                meta = s.get(Recording, e.recording_id)
            rec = meta
        if rec is None:
            rec = get_or_create_recording(
                s, cand.artist, cand.title, cand.version,
                {k: v for k, v in cand.external_ids.items() if k != "local"},
                extra={"isrc": cand.isrc, "label": cand.label, "year": cand.year, "duration_ms": cand.duration_ms,
                       "artwork_url": cand.artwork_url, "links": cand.links}, provenance_source=w.provider)
        _, speed = tf.parse(w.transform)
        s.add(RecognitionEvidence(job_id=job.id, set_id=job.set_id, attempt_id=attempt_id, recording_id=rec.id,
                                  provider=w.provider, window_start_ms=w.start_ms, window_duration_ms=w.duration_ms,
                                  transform=w.transform, track_offset_ms=tf.timeline_offset(cand.track_offset_ms, speed),
                                  score=cand.score, strength=cand.strength))
        s.flush()

    # ------------------------------------------------------------------ fusion
    def _evidence(self, s: Session, set_id: str) -> tuple[list[fusion.Ev], dict[str, int]]:
        rows = s.execute(select(RecognitionEvidence, Recording.duration_ms).join(
            Recording, Recording.id == RecognitionEvidence.recording_id).where(
            RecognitionEvidence.set_id == set_id)).all()
        evs, durs = [], {}
        catalogs = {}
        for ev, rdur in rows:
            if ev.provider not in catalogs:
                try:
                    catalogs[ev.provider] = self.ctx.get_provider(ev.provider).capabilities.catalog
                except KeyError:
                    catalogs[ev.provider] = ev.provider
            evs.append(fusion.Ev(start_ms=ev.window_start_ms, dur_ms=ev.window_duration_ms, rec_id=ev.recording_id,
                                 offset_ms=ev.track_offset_ms, score=ev.score, provider=ev.provider,
                                 catalog=catalogs[ev.provider], strength=ev.strength, transform=ev.transform,
                                 ref=ev.id))
            if rdur:
                durs[ev.recording_id] = rdur
        return evs, durs

    def _segments(self, s: Session, set_id: str, duration_ms: int) -> list[fusion.Seg]:
        evs, durs = self._evidence(s, set_id)
        segs = fusion.consolidate(evs, duration_ms, durs)
        # manual occurrences are hard constraints for planning too
        for m in s.scalars(select(TrackOccurrence).where(TrackOccurrence.set_id == set_id,
                                                         TrackOccurrence.is_manual.is_(True),
                                                         TrackOccurrence.status != "rejected")):
            segs.append(fusion.Seg(rec_id=m.recording_id, evs=[], first_ms=m.first_evidence_ms,
                                   last_end_ms=m.last_evidence_ms, est_start_ms=m.est_start_ms,
                                   est_end_ms=m.est_end_ms, status="manual"))
        segs.sort(key=lambda x: x.first_ms)
        return segs

    def _persist_fusion(self, s: Session, job: ScanJob) -> None:
        persist_fusion(self.ctx, s, job.set_id, job)
        self._live_at = time.monotonic()

    LIVE_EVERY_S = 4.0

    def _maybe_live_fusion(self, s: Session, job: ScanJob) -> None:
        """Publish newly found tracks during a pass (throttled), without touching unknown regions."""
        now = time.monotonic()
        if now - getattr(self, "_live_at", 0.0) < self.LIVE_EVERY_S:
            self._live_dirty = True
            return
        persist_fusion(self.ctx, s, job.set_id, job, sync_unknowns=False)
        self._live_at = now
        self._live_dirty = False

    def _finalize(self, s: Session, job: ScanJob) -> None:
        self._persist_fusion(s, job)
        job.status = "completed"
        job.phase = "done"
        job.finished_at = utcnow()
        job.lease_owner = None
        job.lease_until = None


def persist_fusion(ctx: AppContext, s: Session, set_id: str, job: ScanJob | None = None,
                   sync_unknowns: bool = True) -> None:
    """Consolidate all evidence of a set into occurrences + unknown regions, preserving manual edits.
    sync_unknowns=False is used for live updates mid-pass: occurrences appear as soon as they are found,
    while unknown regions are only recomputed at pass boundaries (unscanned audio is not "unknown")."""
    st = s.get(DJSet, set_id)
    asset = s.get(AudioAsset, st.asset_id)
    dur = asset.duration_ms
    engine = ScanEngine(ctx)
    evs, durs = engine._evidence(s, set_id)
    segs = fusion.consolidate(evs, dur, durs)
    existing = list(s.scalars(select(TrackOccurrence).where(TrackOccurrence.set_id == set_id)))
    manual = [o for o in existing if o.is_manual]
    auto = [o for o in existing if not o.is_manual]
    used: set[str] = set()

    def overlap(a0: int, a1: int, b0: int, b1: int) -> int:
        return max(0, min(a1, b1) - max(a0, b0))

    kept_segs: list[tuple[fusion.Seg, TrackOccurrence]] = []
    for sg in segs:
        target: TrackOccurrence | None = None
        blocked = False
        for m in manual:
            ov = overlap(sg.first_ms, sg.last_end_ms, m.est_start_ms, m.est_end_ms)
            if ov <= 0:
                continue
            if m.recording_id == sg.rec_id:
                if m.status != "rejected":
                    target = m  # attach evidence to user's occurrence, never alter it
                else:
                    blocked = True
                break
            if m.status != "rejected" and ov / max(1, sg.last_end_ms - sg.first_ms) > 0.5:
                alts = list(m.alternatives or [])
                if not any(a.get("recording_id") == sg.rec_id for a in alts):
                    alts.append({"recording_id": sg.rec_id, "status": sg.status, "windows": len(sg.evs),
                                 "first_ms": sg.first_ms, "note": "machine candidate overriden by manual correction"})
                    m.alternatives = alts
                blocked = True
                break
        if blocked:
            for e in sg.evs:
                ev = s.get(RecognitionEvidence, e.ref)
                if ev is not None:
                    ev.occurrence_id = None
            continue
        if target is None:
            best_ov = 0
            for o in auto:
                if o.id in used or o.recording_id != sg.rec_id:
                    continue
                ov = overlap(sg.first_ms, sg.last_end_ms, o.first_evidence_ms, o.last_evidence_ms + 1)
                if ov > best_ov:
                    target, best_ov = o, ov
            if target is None:
                target = TrackOccurrence(set_id=set_id, recording_id=sg.rec_id, first_evidence_ms=sg.first_ms,
                                         last_evidence_ms=sg.last_end_ms, est_start_ms=sg.est_start_ms,
                                         est_end_ms=sg.est_end_ms, status=sg.status)
                s.add(target)
                s.flush()
            used.add(target.id)
            target.job_id = job.id if job else target.job_id
            target.first_evidence_ms = sg.first_ms
            target.last_evidence_ms = sg.last_end_ms
            target.est_start_ms = sg.est_start_ms
            target.est_end_ms = sg.est_end_ms
            target.status = sg.status
            target.evidence_count = len(sg.evs)
            target.independent_evidence = sg.independent
            target.providers = sg.providers
            target.explanation = "; ".join([sg.explanation, *sg.notes])
            target.alternatives = sg.alternatives
        for e in sg.evs:
            ev = s.get(RecognitionEvidence, e.ref)
            if ev is not None:
                ev.occurrence_id = target.id
        kept_segs.append((sg, target))
    for o in auto:
        if o.id not in used:
            s.execute(RecognitionEvidence.__table__.update().where(RecognitionEvidence.occurrence_id == o.id)
                      .values(occurrence_id=None))
            s.delete(o)
    s.flush()
    # --- unknown regions (from auto segments + manual occurrences)
    spans = [fusion.Seg(rec_id=sg.rec_id, evs=[], est_start_ms=sg.est_start_ms, est_end_ms=sg.est_end_ms,
                        status=sg.status) for sg, _ in kept_segs]
    spans += [fusion.Seg(rec_id=m.recording_id, evs=[], est_start_ms=m.est_start_ms, est_end_ms=m.est_end_ms,
                         status="manual") for m in manual if m.status != "rejected"]
    regions = fusion.unknown_regions(spans, dur)
    if sync_unknowns:
        _sync_unknowns(s, set_id, job, regions, kept_segs)
    if job is not None:
        q_rows = s.execute(select(ScanWindow.start_ms, ScanWindow.duration_ms).join(
            ScanJob, ScanJob.id == ScanWindow.job_id).where(ScanJob.set_id == set_id, ScanWindow.status == "done")).all()
        c = dict(job.counters or {})
        c["queried_ms"] = fusion.union_ms([(a, a + d) for a, d in q_rows])
        c["supported_ms"] = fusion.union_ms([(sg.first_ms, sg.last_end_ms) for sg, _ in kept_segs
                                             if sg.status in fusion.COVERING])
        c["unknown_ms"] = sum(b - a for a, b in regions)
        c["occurrences"] = len(kept_segs)
        c["unknown_regions"] = len(regions)
        c["duration_ms"] = dur
        c["fusion_rev"] = c.get("fusion_rev", 0) + 1  # lets the UI refresh the tracklist only when it changed
        if not sync_unknowns:
            c.pop("unknown_ms", None)
            c.pop("unknown_regions", None)
        job.counters = c


def _sync_unknowns(s: Session, set_id: str, job: ScanJob | None, regions: list[tuple[int, int]],
                   kept: list[tuple[fusion.Seg, TrackOccurrence]]) -> None:
    existing = list(s.scalars(select(UnknownRegion).where(UnknownRegion.set_id == set_id,
                                                          UnknownRegion.status != "identified")))
    used: set[str] = set()
    for a, b in regions:
        match = None
        for u in existing:
            if u.id in used:
                continue
            ov = max(0, min(b, u.end_ms) - max(a, u.start_ms))
            if ov > 0.5 * min(b - a, u.end_ms - u.start_ms):
                match = u
                break
        if match is None:
            match = UnknownRegion(set_id=set_id, start_ms=a, end_ms=b)
            s.add(match)
            s.flush()
        used.add(match.id)
        if not match.is_manual:
            match.start_ms, match.end_ms = a, b
        match.job_id = job.id if job else match.job_id
        rows = s.execute(select(ScanWindow.start_ms, ScanWindow.duration_ms, ScanWindow.transform,
                                ScanWindow.created_at, RecognitionAttempt.raw_score)
                         .join(ScanJob, ScanJob.id == ScanWindow.job_id)
                         .outerjoin(RecognitionAttempt, RecognitionAttempt.id == ScanWindow.attempt_id)
                         .where(ScanJob.set_id == set_id, ScanWindow.status == "done",
                                ScanWindow.start_ms >= match.start_ms, ScanWindow.start_ms < match.end_ms)).all()
        match.attempts = len(rows)
        match.transforms_tried = sorted({r[2] for r in rows})
        if rows:
            match.first_attempt_at = min(r[3] for r in rows)
            match.last_attempt_at = max(r[3] for r in rows)
            best = max(rows, key=lambda r: (r[4] or 0))
            match.best_fragment_ms = best[0] if (best[4] or 0) > 0 else (match.start_ms + match.end_ms) // 2
        else:
            match.best_fragment_ms = (match.start_ms + match.end_ms) // 2
        match.priority = int((match.end_ms - match.start_ms) / 1000)
    for u in existing:
        if u.id in used:
            continue
        cover = next((occ for sg, occ in kept if sg.status in fusion.COVERING and sg.est_start_ms <= u.start_ms + 5000 and sg.est_end_ms >= u.end_ms - 5000),
                     None)
        touched = u.is_manual or u.notes or u.watchlist or u.favorite
        if cover is not None and touched:
            u.status = "identified"
            u.identified_recording_id = cover.recording_id
        elif not touched:
            s.delete(u)
    s.flush()


def pending_by_provider(s: Session, job_id: str) -> dict[str, int]:
    rows = s.execute(select(ScanWindow.provider, func.count()).where(
        ScanWindow.job_id == job_id, ScanWindow.status == "pending").group_by(ScanWindow.provider)).all()
    return {k: v for k, v in rows}


def count_windows(s: Session, job_id: str) -> dict[str, int]:
    rows = s.execute(select(ScanWindow.status, func.count()).where(ScanWindow.job_id == job_id)
                     .group_by(ScanWindow.status)).all()
    return {k: v for k, v in rows}
