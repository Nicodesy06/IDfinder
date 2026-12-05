from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.synth import build_mix, synth_track, write_audio


@pytest.fixture()
def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("DJIH_DATA_DIR", str(tmp_path / "data"))
    from app.core.config import reset_settings_cache
    from app.core.context import AppContext
    from app.db.session import dispose_all

    reset_settings_cache()
    c = AppContext()
    yield c
    dispose_all()
    reset_settings_cache()


@pytest.fixture(scope="session")
def fixture_dir(tmp_path_factory) -> Path:
    """Library of 12 synthetic tracks + a mix: 5 known tracks, 1 unknown, 1 known pitched +4%."""
    d = tmp_path_factory.mktemp("fixtures")
    lib = d / "library"
    for sd in range(100, 112):
        write_audio(lib / f"Artist {sd} - Track {sd} (Original Mix).mp3", synth_track(sd),
                    tags={"artist": f"Artist {sd}", "title": f"Track {sd} (Original Mix)", "date": "2025"})
    entries = [(101, True, 1.0), (103, True, 1.0), (999, False, 1.0), (105, True, 1.0), (107, True, 1.04),
               (109, True, 1.0)]
    mix, truth = build_mix(entries)
    write_audio(d / "mix.mp3", mix)
    (d / "truth.txt").write_text("\n".join(f"{t.seed} {t.start_s:.1f} {t.end_s:.1f} {t.known} {t.speed}"
                                           for t in truth))
    os.environ.setdefault("DJIH_TEST_FIXTURES", str(d))
    return d
