"""Scan speed optimisations for rate-limited external providers (no real network: fake Shazam client)."""

import asyncio

from sqlalchemy import select

from app.core.ingest import import_file
from app.db.models import ScanWindow
from app.library.indexer import index_files
from app.recognition import shazam_provider
from app.recognition.base import Sample
from app.recognition.shazam_provider import ShazamIOProvider
from app.workers.scan_engine import ScanEngine, create_job


class FakeShazam:
    calls = 0

    async def recognize(self, data):
        FakeShazam.calls += 1
        return {}  # no match


def _enable_shazam(ctx):
    ctx.set_kv("providers", {"shazam": {"enabled": True, "accepted_terms": True, "min_interval_s": 3.0}})
    p = ShazamIOProvider(min_interval_s=0.0, client_factory=FakeShazam)
    p.min_interval_s = 0.0  # tests only: no pacing
    ctx.register_provider("shazam", p)


def test_external_skips_locally_identified_audio_and_uses_wider_step(ctx, fixture_dir):
    index_files(ctx, [fixture_dir / "library"])
    _enable_shazam(ctx)
    set_id = import_file(ctx, fixture_dir / "mix.mp3", title="Speed")
    job_id = create_job(ctx, set_id, "deep")
    FakeShazam.calls = 0
    assert asyncio.run(ScanEngine(ctx).run_job(job_id)) == "completed"
    with ctx.session() as s:
        rows = s.execute(select(ScanWindow.provider, ScanWindow.status, ScanWindow.result_status, ScanWindow.start_ms)
                         .where(ScanWindow.job_id == job_id, ScanWindow.pass_name == "coarse")).all()
    local = sorted(r[3] for r in rows if r[0] == "local")
    ext = sorted(r[3] for r in rows if r[0] == "shazam")
    assert len(ext) < len(local)  # 60 s probes for Shazam vs 30 s locally
    gaps = sorted(b - a for a, b in zip(ext, ext[1:], strict=False))
    assert gaps[len(gaps) // 2] >= 59_000  # last probe is aligned to the end of the set
    skipped = [r for r in rows if r[0] == "shazam" and r[2] == "COVERED_LOCAL"]
    assert skipped, "Shazam must not be asked about audio the local library already identified"
    sent = [r for r in rows if r[0] == "shazam" and r[1] == "done"]
    assert len(sent) < len(ext)
    assert FakeShazam.calls >= 1  # the track absent from the library is still sent to Shazam


def test_shazam_request_timeout(monkeypatch):
    import numpy as np

    class Hang:
        async def recognize(self, data):
            await asyncio.sleep(30)

    monkeypatch.setattr(shazam_provider, "REQUEST_TIMEOUT_S", 0.2)
    p = ShazamIOProvider(min_interval_s=0.0, client_factory=Hang)
    res = asyncio.run(p.recognize(Sample(pcm=np.zeros(16000, np.float32), sr=16000, start_ms=0, duration_ms=1000,
                                         transform="none", asset_sha256="x")))
    assert res.status.value == "TRANSIENT_ERROR" and "timeout" in res.error


def test_consecutive_failures_pause_instead_of_hammering(monkeypatch):
    import numpy as np

    created = []

    class Hang:
        def __init__(self):
            created.append(self)

        async def recognize(self, data):
            await asyncio.sleep(30)

    monkeypatch.setattr(shazam_provider, "REQUEST_TIMEOUT_S", 0.05)
    p = ShazamIOProvider(min_interval_s=0.0, client_factory=Hang)
    smp = Sample(pcm=np.zeros(16000, np.float32), sr=16000, start_ms=0, duration_ms=1000, transform="none",
                 asset_sha256="x")

    async def run3():
        return [await p.recognize(smp) for _ in range(3)]

    r = asyncio.run(run3())
    assert [x.status.value for x in r] == ["TRANSIENT_ERROR", "TRANSIENT_ERROR", "RATE_LIMITED"]
    assert r[2].retry_after_s == shazam_provider.UNREACHABLE_PAUSE_S and "not answering" in r[2].error
    assert len(created) == 3  # a fresh connection after every failure (dead keep-alive sockets)
