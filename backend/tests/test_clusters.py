"""Cross-set unknown clustering: the same unidentified track in two sets is grouped; a different one is not."""

import asyncio

from sqlalchemy import select

from app.core.ingest import import_file
from app.db.models import UnknownRegion
from app.library.clusters import cluster_unknowns
from app.library.indexer import index_files
from app.workers.scan_engine import ScanEngine, create_job
from tests.synth import build_mix, write_audio


def test_cross_set_unknown_clusters(ctx, fixture_dir, tmp_path):
    index_files(ctx, [fixture_dir / "library"])
    mixes = {"A": [(101, True, 1.0), (888, False, 1.0), (103, True, 1.0)],
             "B": [(105, True, 1.0), (888, False, 1.0), (109, True, 1.0)],
             "C": [(107, True, 1.0), (777, False, 1.0), (101, True, 1.0)]}
    set_ids = {}
    for k, (name, entries) in enumerate(mixes.items()):
        mix, _ = build_mix(entries, seed=10 + k)  # distinct noise per mix (same seed => identical noise)
        p = write_audio(tmp_path / f"mix{name}.mp3", mix)
        set_ids[name] = import_file(ctx, p, title=f"Set {name}")
        job = create_job(ctx, set_ids[name], "fast")
        assert asyncio.run(ScanEngine(ctx).run_job(job)) == "completed"
    summary = cluster_unknowns(ctx)
    assert summary["regions"] >= 3 and summary["failed"] == 0
    with ctx.session() as s:
        by_set = {}
        for u in s.scalars(select(UnknownRegion)):
            by_set.setdefault(u.set_id, set()).add(u.cluster_id)
    ca = by_set[set_ids["A"]] - {None}
    cb = by_set[set_ids["B"]] - {None}
    cc = by_set[set_ids["C"]] - {None}
    assert ca & cb, (summary, by_set)  # track 888 played in A and B
    assert not (cc & (ca | cb)), (summary, by_set)  # track 777 is a different unknown
    assert summary["clusters"] == 1
    # cached fingerprints make a re-run idempotent
    assert cluster_unknowns(ctx)["clusters"] == 1

