"""Scheduled rescans of watchlisted unknown regions.

A watchlisted region is re-queued (targeted Hunter job) when the local library index changed since
its last scheduled rescan, or when the configured interval elapsed. Rescans use only the providers
the user enabled; external providers keep their own budgets/quotas, nothing is bypassed.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import select

from app.db.models import ScanJob, UnknownRegion, utcnow

log = logging.getLogger(__name__)

DEFAULTS = {"enabled": True, "interval_hours": 168, "max_jobs_per_run": 10, "mode": "hunter"}
STATE_KEY = "watchlist_state"  # {region_id: {"gen": int, "at": iso}}


def watchlist_config(ctx) -> dict:
    cfg = dict(DEFAULTS)
    cfg.update(ctx.get_kv("watchlist", {}) or {})
    return cfg


def run_watchlist_once(ctx, now: datetime | None = None) -> list[str]:
    """Queue due rescans. Returns created job ids."""
    from app.workers.scan_engine import create_job

    cfg = watchlist_config(ctx)
    if not cfg["enabled"]:
        return []
    now = now or utcnow()
    gen = ctx.index.generation
    state: dict = ctx.get_kv(STATE_KEY, {}) or {}
    interval = timedelta(hours=max(1, int(cfg["interval_hours"])))
    with ctx.session() as s:
        regions = [(u.id, u.set_id, u.start_ms, u.end_ms) for u in s.scalars(
            select(UnknownRegion).where(UnknownRegion.watchlist.is_(True), UnknownRegion.status != "identified")
            .order_by(UnknownRegion.priority.desc()))]
        busy_sets = set(s.scalars(select(ScanJob.set_id).where(ScanJob.status.in_(("queued", "running", "paused")))))
    created: list[str] = []
    for rid, set_id, a, b in regions:
        if len(created) >= int(cfg["max_jobs_per_run"]):
            break
        if set_id in busy_sets:
            continue
        st = state.get(rid)
        if st is not None:
            last = datetime.fromisoformat(st["at"])
            if st.get("gen") == gen and now - last < interval:
                continue
        try:
            jid = create_job(ctx, set_id, cfg["mode"], options={"focus": [a, b], "trigger": "watchlist"})
        except ValueError as e:
            log.info("watchlist rescan skipped for %s: %s", rid, e)
            continue
        created.append(jid)
        busy_sets.add(set_id)
        state[rid] = {"gen": gen, "at": now.isoformat()}
    # forget regions that no longer exist / are no longer watched
    live = {r[0] for r in regions}
    state = {k: v for k, v in state.items() if k in live}
    ctx.set_kv(STATE_KEY, state)
    if created:
        log.info("watchlist: queued %d rescans", len(created))
    return created
