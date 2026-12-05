"""Scheduled watchlist rescans: due on index change or interval, never duplicated while a job is pending."""

from datetime import timedelta

import numpy as np
from sqlalchemy import select

from app.core.ingest import import_file
from app.db.models import ScanJob, UnknownRegion, utcnow
from app.workers.watchlist import run_watchlist_once


def test_watchlist_schedule(ctx, fixture_dir):
    set_id = import_file(ctx, fixture_dir / "mix.mp3", title="W")
    with ctx.session() as s:
        u = UnknownRegion(set_id=set_id, start_ms=120_000, end_ms=180_000, watchlist=True)
        s.add(u)
        s.add(UnknownRegion(set_id=set_id, start_ms=200_000, end_ms=240_000, watchlist=False))
        s.flush()
        rid = u.id
    t0 = utcnow()
    jobs = run_watchlist_once(ctx, now=t0)
    assert len(jobs) == 1  # only the watchlisted region
    with ctx.session() as s:
        j = s.get(ScanJob, jobs[0])
        assert j.options["focus"] == [120_000, 180_000] and j.options["trigger"] == "watchlist"
        assert j.mode == "hunter"
    # pending job for the set => no duplicate
    assert run_watchlist_once(ctx, now=t0 + timedelta(days=30)) == []
    with ctx.session() as s:
        s.get(ScanJob, jobs[0]).status = "completed"
    # nothing changed and interval not elapsed => not due
    assert run_watchlist_once(ctx, now=t0 + timedelta(hours=1)) == []
    # library index changed => due again
    ctx.index.add(1, np.array([1, 2, 3], np.uint32), np.array([0, 1, 2]))
    ctx.index.flush()
    again = run_watchlist_once(ctx, now=t0 + timedelta(hours=2))
    assert len(again) == 1
    with ctx.session() as s:
        s.get(ScanJob, again[0]).status = "completed"
    # interval elapsed (default 168 h) => due again
    assert len(run_watchlist_once(ctx, now=t0 + timedelta(hours=2 + 169))) == 1
    with ctx.session() as s:
        for j in s.scalars(select(ScanJob)):
            j.status = "completed"
        s.get(UnknownRegion, rid).watchlist = False
    # disabled via settings
    ctx.set_kv("watchlist", {"enabled": False})
    assert run_watchlist_once(ctx, now=t0 + timedelta(days=60)) == []


def test_watchlist_api(ctx):
    from fastapi.testclient import TestClient

    from app.api.main import create_app
    with TestClient(create_app(ctx, start_worker=False)) as c:
        r = c.put("/api/v1/watchlist", json={"interval_hours": 24, "mode": "deep"})
        assert r.status_code == 200 and r.json()["interval_hours"] == 24 and r.json()["mode"] == "deep"
        assert c.put("/api/v1/watchlist", json={"interval_hours": 0}).status_code == 422
        assert c.post("/api/v1/watchlist/run").json() == {"job_ids": []}
        assert c.post("/api/v1/unknowns/cluster").json()["regions"] == 0
