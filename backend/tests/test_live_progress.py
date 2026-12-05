"""Live progress: tracks appear during a pass; unscanned audio is not reported as unknown mid-pass;
the set endpoint exposes real window counts and the scan map."""

import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.main import create_app
from app.core.ingest import import_file
from app.db.models import ScanJob, TrackOccurrence, UnknownRegion
from app.library.indexer import index_files
from app.workers.scan_engine import ScanEngine, create_job


def test_live_tracklist_and_scan_map(ctx, fixture_dir, monkeypatch):
    monkeypatch.setattr(ScanEngine, "LIVE_EVERY_S", 0.0)
    index_files(ctx, [fixture_dir / "library"])
    set_id = import_file(ctx, fixture_dir / "mix.mp3", title="Live")
    job_id = create_job(ctx, set_id, "deep")
    eng = ScanEngine(ctx)
    seen_mid_pass = False
    for _ in range(40):
        st = asyncio.run(eng.run_job(job_id, max_windows=1))
        with ctx.session() as s:
            job = s.get(ScanJob, job_id)
            occ = s.scalars(select(TrackOccurrence).where(TrackOccurrence.set_id == set_id)).all()
            unk = s.scalars(select(UnknownRegion).where(UnknownRegion.set_id == set_id)).all()
            if job.pass_index == 0 and occ:
                seen_mid_pass = True
                assert not unk, "unknown regions must not be created while the first pass is still running"
                assert job.counters.get("fusion_rev", 0) >= 1
        if st != "interrupted" or seen_mid_pass:
            break
    assert seen_mid_pass, "a matched track should be visible before the coarse pass ends"
    with TestClient(create_app(ctx, start_worker=False)) as c:
        d = c.get(f"/api/v1/sets/{set_id}").json()["latest_job"]
        assert d["windows"].get("done", 0) >= 1 and d["windows"].get("pending", 0) >= 1
        assert d["passes"] == ["coarse", "gap", "boundary", "gap"] and d["pass_planned"] >= d["windows"]["pending"]
        m = c.get(f"/api/v1/sets/{set_id}/scan-map").json()
        states = {w[2] for w in m["windows"]}
        assert "match" in states and "pending" in states
        assert all(w[1] > 0 for w in m["windows"])
    # finishing the job still produces the full result (unknown region for the track absent from the library)
    assert asyncio.run(eng.run_job(job_id)) == "completed"
    with ctx.session() as s:
        assert s.scalars(select(UnknownRegion).where(UnknownRegion.set_id == set_id)).all()
