"""End-to-end: index synthetic library, import a lossy mix, scan, check tracklist vs ground truth."""

import asyncio

from sqlalchemy import select

from app.core.ingest import import_file
from app.db.models import Recording, ScanJob, TrackOccurrence, UnknownRegion
from app.library.indexer import index_files
from app.workers.scan_engine import ScanEngine, create_job


def _truth(fixture_dir):
    rows = []
    for line in (fixture_dir / "truth.txt").read_text().splitlines():
        sd, a, b, known, speed = line.split()
        rows.append((int(sd), float(a) * 1000, float(b) * 1000, known == "True", float(speed)))
    return rows


def _run(ctx, set_id, mode):
    job_id = create_job(ctx, set_id, mode)
    status = asyncio.run(ScanEngine(ctx).run_job(job_id))
    assert status == "completed"
    return job_id


def _occ(ctx, set_id):
    with ctx.session() as s:
        rows = s.execute(select(TrackOccurrence, Recording).join(Recording).where(
            TrackOccurrence.set_id == set_id).order_by(TrackOccurrence.first_evidence_ms)).all()
        return [(o.status, r.artist, r.title, o.est_start_ms, o.est_end_ms, o.first_evidence_ms) for o, r in rows]


def test_index_and_deep_scan(ctx, fixture_dir):
    rep = index_files(ctx, [fixture_dir / "library"])
    assert rep.added == 12 and rep.failed == 0
    rep2 = index_files(ctx, [fixture_dir / "library"])
    assert rep2.skipped == 12  # dedupe by hash
    set_id = import_file(ctx, fixture_dir / "mix.mp3", title="Synthetic Mix", dj="Test DJ")
    job_id = _run(ctx, set_id, "deep")
    occ = _occ(ctx, set_id)
    truth = _truth(fixture_dir)
    found = [o for o in occ if o[0] in ("confirmed", "likely")]
    titles = [o[2] for o in found]
    # no false positives: every reported track is really in the mix
    real = {f"Track {t[0]}" for t in truth}
    assert all(t in real for t in titles), occ
    # unpitched known tracks are identified, in order
    expected = [f"Track {t[0]}" for t in truth if t[3] and t[4] == 1.0]
    assert [t for t in titles if t in expected] == expected, occ
    # timestamps: estimated start within 10 s of truth
    for t in truth:
        name = f"Track {t[0]}"
        for o in found:
            if o[2] == name:
                assert abs(o[3] - t[1]) < 10_000, (name, o, t)
    # the track absent from the library is reported as unknown, not guessed
    with ctx.session() as s:
        unknowns = s.scalars(select(UnknownRegion).where(UnknownRegion.set_id == set_id)).all()
        unk_truth = next(t for t in truth if not t[3])
        assert any(u.start_ms <= unk_truth[1] + 15_000 and u.end_ms >= unk_truth[2] - 15_000 for u in unknowns), \
            [(u.start_ms, u.end_ms) for u in unknowns]
        job = s.get(ScanJob, job_id)
        assert job.counters["windows_done"] > 0
        assert job.counters["queried_ms"] <= job.counters["duration_ms"]


def test_hunter_recovers_pitched_track(ctx, fixture_dir):
    index_files(ctx, [fixture_dir / "library"])
    set_id = import_file(ctx, fixture_dir / "mix.mp3")
    _run(ctx, set_id, "hunter")
    occ = _occ(ctx, set_id)
    titles = [o[2] for o in occ if o[0] in ("confirmed", "likely")]
    assert "Track 107" in titles, occ  # played at +4% without key lock
    truth = _truth(fixture_dir)
    real = {f"Track {t[0]}" for t in truth}
    assert all(t in real for t in titles), occ


def test_pause_resume_and_cache(ctx, fixture_dir):
    index_files(ctx, [fixture_dir / "library"])
    set_id = import_file(ctx, fixture_dir / "mix.mp3")
    job_id = create_job(ctx, set_id, "fast")
    eng = ScanEngine(ctx)
    assert asyncio.run(eng.run_job(job_id, max_windows=3)) == "interrupted"
    with ctx.session() as s:
        s.get(ScanJob, job_id).requested_action = "pause"
    assert asyncio.run(eng.run_job(job_id)) == "paused"
    assert asyncio.run(eng.run_job(job_id)) == "completed"
    occ1 = _occ(ctx, set_id)
    # second job on the same audio is served from cache
    job2 = create_job(ctx, set_id, "fast")
    assert asyncio.run(eng.run_job(job2)) == "completed"
    with ctx.session() as s:
        j2 = s.get(ScanJob, job2)
        assert j2.counters.get("cache_hits", 0) >= j2.counters.get("windows_done", 0) - 1
    assert _occ(ctx, set_id) == occ1
