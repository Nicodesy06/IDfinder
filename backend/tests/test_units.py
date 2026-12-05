import asyncio

import numpy as np

from app.library.export import _safe_cell
from app.metadata.normalize import norm_key, parse_artist_title, split_version
from app.recognition import fusion, planner
from app.recognition.base import Sample, Status
from app.recognition.shazam_provider import ShazamIOProvider, parse_shazam_response


def test_split_version_and_norm():
    assert split_version("Track (Extended Mix)") == ("Track", "Extended Mix")
    assert split_version("Track - Dub Mix") == ("Track", "Dub Mix")
    assert split_version("Track (Live)") == ("Track (Live)", None)
    assert norm_key("Café feat. X", "Song", "Original Mix") == norm_key("cafe", "song", None)
    assert norm_key("A", "Song", "Extended Mix") != norm_key("A", "Song", None)
    assert parse_artist_title("01. Artist - Title") == ("Artist", "Title")


def test_csv_formula_neutralised():
    assert _safe_cell("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert _safe_cell("Normal") == "Normal"


def _ev(start, rec, off=None, strength="strong", catalog="local", provider="local"):
    return fusion.Ev(start, 10_000, rec, off, 20.0, provider, catalog, strength)


def test_fusion_occurrences_and_confidence():
    evs = [_ev(0, "A", 5000), _ev(30_000, "A", 35_000), _ev(60_000, "A", 65_000), _ev(120_000, "B", 10_000)]
    segs = fusion.consolidate(evs, 300_000)
    a = next(s for s in segs if s.rec_id == "A")
    b = next(s for s in segs if s.rec_id == "B")
    assert a.status == "confirmed" and b.status == "possible"
    assert a.est_start_ms == 0  # implied start -5 s clamped to 0
    # possible segments don't count as coverage
    regions = fusion.unknown_regions(segs, 300_000)
    assert any(r[0] <= 120_000 and r[1] >= 130_000 for r in regions)


def test_fusion_same_track_played_twice_is_two_occurrences():
    evs = [_ev(0, "A", 0), _ev(30_000, "A", 30_000), _ev(600_000, "A", 0), _ev(630_000, "A", 30_000)]
    segs = fusion.consolidate(evs, 900_000, {"A": 300_000})
    assert len([s for s in segs if s.rec_id == "A"]) == 2


def test_near_duplicate_windows_not_independent():
    evs = [_ev(0, "A", 0), _ev(2000, "A", 2000), _ev(4000, "A", 4000)]
    seg = fusion.consolidate(evs, 100_000)[0]
    assert seg.independent == 1 and seg.status == "possible"


def test_same_catalog_not_independent_but_different_catalog_is():
    evs = [_ev(0, "A", None, catalog="shazam", provider="shazam"),
           _ev(40_000, "A", None, catalog="local")]
    seg = fusion.consolidate(evs, 100_000)[0]
    assert seg.status == "confirmed" and "independent catalogs" in seg.explanation


def test_conflict_flagged():
    evs = [_ev(0, "A", None, "weak"), _ev(30_000, "A", None, "strong"),
           _ev(5_000, "B", None, "weak"), _ev(25_000, "B", None, "strong")]
    segs = fusion.consolidate(evs, 100_000)
    assert {s.status for s in segs} == {"conflict"}


def test_planner_covers_start_and_end():
    w = planner.coarse_windows(3_600_000, 12_000, 30_000)
    assert w[0].start_ms == 0 and w[-1].start_ms + 12_000 == 3_600_000
    g = planner.gap_windows([(100_000, 160_000)], [100_000, 130_000], 10_000, 10_000, 3_600_000, 100)
    assert g and all(100_000 <= x.start_ms <= 160_000 for x in g)
    assert all(abs(x.start_ms - 130_000) >= 5_000 for x in g)


def test_shazam_parse_robust():
    assert parse_shazam_response({}).status == Status.NO_MATCH
    assert parse_shazam_response({"matches": []}).status == Status.NO_MATCH
    assert parse_shazam_response("x").status == Status.TRANSIENT_ERROR
    r = parse_shazam_response({"matches": [{"offset": 61.5}], "track": {
        "key": "123", "title": "Song (Extended Mix)", "subtitle": "Artist", "isrc": "GBXXX",
        "sections": [{"metadata": [{"title": "Label", "text": "Solid Grooves"}, {"title": "Released", "text": "2024"}]}]}})
    assert r.status == Status.MATCH
    c = r.candidates[0]
    assert (c.artist, c.track_offset_ms, c.label, c.year) == ("Artist", 61_500, "Solid Grooves", 2024)
    r = parse_shazam_response({"track": {"title": "T", "subtitle": "A"}})
    assert r.candidates[0].track_offset_ms is None  # never invent an offset


def test_shazam_adapter_with_mock_client():
    class Mock:
        def __init__(self):
            self.calls = 0

        async def recognize(self, data):
            self.calls += 1
            assert data[:4] == b"RIFF"
            if self.calls == 2:
                raise RuntimeError("HTTP 429 Too Many Requests")
            return {"matches": [{"offset": 10}], "track": {"key": "k", "title": "T", "subtitle": "A"}}

    m = Mock()
    p = ShazamIOProvider(min_interval_s=0, client_factory=lambda: m)
    smp = Sample(np.zeros(16000 * 12, np.float32), 16000, 0, 12000)
    assert asyncio.run(p.recognize(smp)).status == Status.MATCH
    assert asyncio.run(p.recognize(smp)).status == Status.RATE_LIMITED


def test_stray_window_of_same_track_absorbed():
    evs = [_ev(0, "A", 0), _ev(30_000, "A", 30_000), _ev(60_000, "A", 60_000), _ev(40_000, "A", 90_000)]
    segs = fusion.consolidate(evs, 200_000)
    assert len(segs) == 1 and segs[0].status == "confirmed"


def test_watchdog_exits_when_parent_dies(tmp_path):
    import os
    import subprocess
    import sys
    import time

    # parent = short-lived shell; child backend-like process must exit once the parent is gone
    code = "import time; from app.core.watchdog import start_parent_watchdog; start_parent_watchdog(0.2); time.sleep(30)"
    parent = subprocess.Popen([sys.executable, "-c",
                               "import os,subprocess,sys,time; "
                               f"p=subprocess.Popen([sys.executable,'-c',{code!r}], env={{**os.environ, 'DJIH_PARENT_PID': str(os.getpid())}}); "
                               "print(p.pid, flush=True); time.sleep(1)"], stdout=subprocess.PIPE, text=True,
                              cwd=os.path.dirname(os.path.dirname(__file__)))
    child_pid = int(parent.stdout.readline())
    parent.wait()
    from app.core.watchdog import pid_alive

    for _ in range(50):
        if not pid_alive(child_pid):
            break
        time.sleep(0.1)
    else:
        os.kill(child_pid, 9)
        raise AssertionError("child survived parent")
