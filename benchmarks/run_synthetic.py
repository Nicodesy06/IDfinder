"""Synthetic recognition benchmark (dev/holdout split by seed). Measures per-occurrence precision/recall/F1,
false positives, start error, windows queried and time per mode. Synthetic audio only: NOT a claim about real sets.

    cd backend && uv run python ../benchmarks/run_synthetic.py [--sets 6] [--out ../docs/TEST_RESULTS.md]
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import numpy as np  # noqa: E402

from tests.synth import build_mix, synth_track, write_audio  # noqa: E402

COND = [  # (name, noise, speeds)
    ("clean-ish", 0.01, [1.0]),
    ("noisy", 0.04, [1.0]),
    ("pitched ±2-6%", 0.01, [1.0, 1.02, 0.96, 1.06]),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", type=int, default=6)
    ap.add_argument("--library", type=int, default=40)
    ap.add_argument("--out")
    ap.add_argument("--only", type=int, default=None)
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix="djih-bench-"))
    os.environ["DJIH_DATA_DIR"] = str(work / "data")
    from sqlalchemy import select

    from app.core.context import AppContext
    from app.core.ingest import import_file
    from app.db.models import Recording, ScanJob, TrackOccurrence
    from app.library.indexer import index_files
    from app.workers.scan_engine import ScanEngine, create_job

    lib = work / "lib"
    for sd in range(1000, 1000 + a.library):
        write_audio(lib / f"A{sd} - T{sd}.mp3", synth_track(sd, 90), tags={"artist": f"A{sd}", "title": f"T{sd}"})
    ctx = AppContext()
    index_files(ctx, [lib])
    rng = np.random.default_rng(7)
    rows = []
    for i in range(a.sets):
        name, noise, speeds = COND[i % len(COND)]
        split = "dev" if i % 2 == 0 else "holdout"
        seeds = rng.choice(np.arange(1000, 1000 + a.library), size=7, replace=False).tolist()
        entries = [(int(s), True, float(rng.choice(speeds))) for s in seeds]
        entries.insert(3, (50_000 + i, False, 1.0))  # one track absent from the library
        mix, truth = build_mix(entries, seg_s=70, xfade_s=10, dur_s=90, noise=noise, seed=i)
        if a.only is not None and i != a.only:
            continue
        f = write_audio(work / f"mix{i}.mp3", mix)
        if a.verbose:
            print('TRUTH', [(t.seed, round(t.start_s), round(t.end_s), t.known, t.speed) for t in truth])
        for mode in ("fast", "deep", "hunter"):
            set_id = import_file(ctx, f, copy=False, title=f"mix{i}-{mode}")
            # windows_done counts every planned window (cache hits included) = cost without cache
            job = create_job(ctx, set_id, mode)
            t0 = time.time()
            asyncio.run(ScanEngine(ctx).run_job(job))
            dt = time.time() - t0
            with ctx.session() as s:
                occ = s.execute(select(TrackOccurrence, Recording).join(Recording).where(
                    TrackOccurrence.set_id == set_id, TrackOccurrence.status.in_(["confirmed", "likely"]))).all()
                windows = s.get(ScanJob, job).counters.get("windows_done", 0)
            known = [t for t in truth if t.known]
            matched_truth = set()
            tp = fp = 0
            errs = []
            for o, r in occ:
                sd = int(r.artist[1:])
                cand = [k for k, t in enumerate(truth) if t.seed == sd and t.known and k not in matched_truth
                        and o.first_evidence_ms / 1000 < t.end_s and o.last_evidence_ms / 1000 > t.start_s]
                if cand:
                    tp += 1
                    matched_truth.add(cand[0])
                    errs.append(abs(o.est_start_ms / 1000 - (truth[cand[0]].start_s - 5)))  # track origin = start-5 s
                else:
                    fp += 1
                    if a.verbose:
                        print('FP', mode, r.artist, o.status, o.first_evidence_ms, o.last_evidence_ms, o.explanation)
            fn = len(known) - len(matched_truth)
            p = tp / max(1, tp + fp)
            rcl = tp / max(1, len(known))
            f1 = 2 * p * rcl / max(1e-9, p + rcl)
            rows.append((i, split, name, mode, tp, fp, fn, p, rcl, f1, float(np.median(errs)) if errs else float("nan"),
                         windows, dt))
            print(rows[-1], flush=True)
    lines = ["# Test results", "", "## Synthetic recognition benchmark", "",
             f"Library {a.library} synthetic tracks; {a.sets} synthetic mixes (7 known + 1 absent track each, 10 s crossfades,"
             " alternating low-pass EQ, gain changes, MP3 128k). Metric per occurrence (Confirmed+Likely only).",
             "Synthetic audio only — **not** evidence of performance on real DJ sets.", "",
             "| set | split | condition | mode | TP | FP | FN | precision | recall | F1 | median start err (s) | windows | time (s) |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]} | {r[6]} | {r[7]:.2f} | {r[8]:.2f} | {r[9]:.2f} | {r[10]:.1f} | {r[11]} | {r[12]:.1f} |")
    lines += ["", "### Totals by mode", "", "| mode | TP | FP | FN | precision | recall |", "|---|---|---|---|---|---|"]
    for mode in ("fast", "deep", "hunter"):
        sel = [r for r in rows if r[3] == mode]
        tp, fp, fn = sum(r[4] for r in sel), sum(r[5] for r in sel), sum(r[6] for r in sel)
        lines.append(f"| {mode} | {tp} | {fp} | {fn} | {tp / max(1, tp + fp):.3f} | {tp / max(1, tp + fn):.3f} |")
    text = "\n".join(lines) + "\n"
    if a.out:
        Path(a.out).write_text(text)
    print(text)


if __name__ == "__main__":
    main()
