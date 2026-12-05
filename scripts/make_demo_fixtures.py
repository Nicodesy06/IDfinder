"""Generate a synthetic demo library + DJ mix (no copyrighted audio). Usage:
    cd backend && uv run python ../scripts/make_demo_fixtures.py OUT_DIR
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from tests.synth import build_mix, synth_track, write_audio  # noqa: E402

out = Path(sys.argv[1] if len(sys.argv) > 1 else "demo")
names = ["Solar Drift", "Basement Code", "Night Shift", "Velvet Groove", "Low End Theory", "Warehouse Prayer",
         "Deep Signal", "Midnight Tool", "Rolling Bass", "Concrete Jungle", "Late Hours", "Afterparty"]
for i, n in enumerate(names):
    sd = 200 + i
    write_audio(out / "library" / f"Demo Artist {i + 1} - {n} (Original Mix).mp3", synth_track(sd),
                tags={"artist": f"Demo Artist {i + 1}", "title": f"{n} (Original Mix)", "date": "2025",
                      "publisher": "Synthetic Records"})
mix, truth = build_mix([(201, True, 1.0), (203, True, 1.0), (4242, False, 1.0), (205, True, 1.0),
                        (207, True, 1.04), (209, True, 1.0), (210, True, 1.0)])
write_audio(out / "Demo DJ - Synthetic Warehouse Set.mp3", mix)
(out / "truth.txt").write_text("\n".join(f"{t.seed} {t.start_s:.1f} {t.end_s:.1f} known={t.known} speed={t.speed}"
                                         for t in truth))
print(out.resolve())
