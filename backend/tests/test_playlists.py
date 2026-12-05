import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.main import create_app
from app.db.models import DJSet, Recording, TrackOccurrence
from app.library import importers
from app.library.recordings import get_or_create_recording
from app.playlists import service, smart

RB_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<DJ_PLAYLISTS Version="1.0.0"><COLLECTION Entries="2">
<TRACK TrackID="1" Name="Body Language (Extended Mix)" Artist="Artist X" Label="Solid Grooves" Year="2024"
 AverageBpm="126.00" Tonality="8A" TotalTime="402" Location="file://localhost/Users/me/Music/Body%20Language.mp3"/>
<TRACK TrackID="2" Name="Tool 2" Artist="Artist Y" Mix="Dub" AverageBpm="124.5" Location="file://localhost/C:/Music/t2.flac"/>
</COLLECTION><PLAYLISTS><NODE Type="0" Name="ROOT"><NODE Name="p" Type="1"><TRACK Key="1"/></NODE></NODE></PLAYLISTS></DJ_PLAYLISTS>"""


def test_parse_rekordbox_m3u_csv():
    t = importers.parse_rekordbox_xml(RB_XML)
    assert len(t) == 2
    assert (t[0].title, t[0].version, t[0].bpm, t[0].key, t[0].label) == ("Body Language", "Extended Mix", 126.0, "8A",
                                                                          "Solid Grooves")
    assert t[0].path == "/Users/me/Music/Body Language.mp3" and t[1].path == "C:/Music/t2.flac"
    assert t[1].version == "Dub"
    with pytest.raises(ValueError):
        importers.parse_rekordbox_xml(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>')
    m = importers.parse_m3u("#EXTM3U\n#EXTINF:300,Artist A - Song (Original Mix)\n/music/a.mp3\nrel/b.mp3\n")
    assert (m[0].artist, m[0].title, m[0].version, m[0].duration_ms) == ("Artist A", "Song", "Original Mix", 300_000)
    assert m[1].title == "b"
    c = importers.parse_csv("Artist,Title,Label,BPM\nX,Y (Dub Mix),L,125\n,,,\n")
    assert len(c) == 1 and c[0].version == "Dub Mix" and c[0].bpm == 125.0


def test_smart_rules():
    f = {"bpm": 125.0, "owned": False, "djs": 3, "label": "Solid Grooves", "tags": ["peak"], "version": None}
    r = {"op": "and", "rules": [{"field": "bpm", "cmp": "between", "value": [124, 126]},
                                {"not": {"field": "owned", "cmp": "eq", "value": True}},
                                {"op": "or", "rules": [{"field": "djs", "cmp": "gte", "value": 2},
                                                       {"field": "label", "cmp": "contains", "value": "music on"}]}]}
    smart.validate(r)
    assert smart.matches(r, f)
    assert not smart.matches(r, {**f, "bpm": 130})
    assert smart.matches({"field": "tags", "cmp": "contains", "value": "pea"}, f)
    assert smart.matches({"field": "version", "cmp": "exists", "value": False}, f)
    with pytest.raises(ValueError):
        smart.validate({"field": "__class__", "cmp": "eq", "value": 1})


def _seed(ctx, n_rec=50):
    with ctx.session() as s:
        st = DJSet(title="S", dj="DJ A")
        s.add(st)
        s.flush()
        ids = []
        for i in range(n_rec):
            r = get_or_create_recording(s, f"Artist {i}", f"Title {i}", "Extended Mix" if i % 2 else None, {},
                                        extra={"bpm": 120 + i % 10, "label": "Solid Grooves" if i % 3 == 0 else "Other"})
            ids.append(r.id)
            s.add(TrackOccurrence(set_id=st.id, recording_id=r.id, first_evidence_ms=i * 1000,
                                  last_evidence_ms=i * 1000 + 500, est_start_ms=i * 1000, est_end_ms=i * 1000 + 900,
                                  status="confirmed" if i % 4 else "possible"))
        return st.id, ids


def test_playlist_10k_items(ctx):
    _, ids = _seed(ctx, 100)
    with ctx.session() as s:
        from app.db.models import Playlist

        p = Playlist(name="Big", kind="manual")
        s.add(p)
        s.flush()
        pid = p.id
        t0 = time.time()
        rep = service.add_items(s, pid, recording_ids=ids * 100, dedupe=False)
        assert rep["added"] == 10_000
    with ctx.session() as s:
        pl = s.get(Playlist, pid)
        total, page = service.items(s, pl, 9_990, 50)
        assert total == 10_000 and len(page) == 10 and page[-1]["position"] == 10_000
        first, last = service.items(s, pl, 0, 1)[1][0], page[-1]
        service.move_item(s, pid, last["id"], first["id"])
    with ctx.session() as s:
        pl = s.get(Playlist, pid)
        assert service.items(s, pl, 1, 1)[1][0]["id"] == last["id"]
        content, _, _ = service.export_playlist(s, pl, "soundiiz")
        assert content.count("## BLOCK") == 50  # 10k / 200
        assert service.preview(s, pl)["duplicates"] == 9_900
        assert service.dedupe(s, pid) == 9_900
    assert time.time() - t0 < 60


def test_playlist_api_and_smart(ctx):
    set_id, ids = _seed(ctx, 40)
    with TestClient(create_app(ctx, start_worker=False)) as c:
        p = c.post("/api/v1/playlists", json={"name": "From set"}).json()
        r = c.post(f"/api/v1/playlists/{p['id']}/items", json={"set_id": set_id}).json()
        assert r["added"] == 30  # confirmed only by default (possible excluded)
        assert c.post(f"/api/v1/playlists/{p['id']}/items", json={"set_id": set_id}).json()["duplicates_skipped"] == 30
        items = c.get(f"/api/v1/playlists/{p['id']}/items").json()
        assert items["total"] == 30 and items["items"][0]["timestamp_ms"] == 1000
        rules = {"op": "and", "rules": [{"field": "label", "cmp": "eq", "value": "solid grooves"},
                                        {"field": "extended", "cmp": "eq", "value": True}]}
        prev = c.post("/api/v1/smart/preview", json={"rules": rules}).json()
        assert prev["total"] > 0 and all(i["extended"] and i["label"] == "Solid Grooves" for i in prev["items"])
        sm = c.post("/api/v1/playlists", json={"name": "SG extended", "kind": "smart", "rules": rules}).json()
        assert c.get(f"/api/v1/playlists/{sm['id']}/items").json()["total"] == prev["total"]
        frozen = c.post(f"/api/v1/playlists/{sm['id']}/freeze").json()
        assert frozen["items"] == prev["total"]
        assert c.post("/api/v1/playlists", json={"name": "bad", "kind": "smart",
                                                 "rules": {"field": "x", "cmp": "eq"}}).status_code == 400
        for fmt in ("txt", "csv", "json", "m3u8", "soundiiz"):
            assert c.get(f"/api/v1/playlists/{p['id']}/export?format={fmt}").status_code == 200
        # Pre-Pool flag and library status
        t = c.patch(f"/api/v1/tracks/{ids[1]}", json={"prepool": True}).json()
        assert t["library_status"] == "prepool"
        r = c.post("/api/v1/library/import-list", files={"file": ("rb.xml", RB_XML, "text/xml")}).json()
        assert r["added"] == 2
    with ctx.session() as s:
        assert s.scalar(select(Recording).where(Recording.title == "Body Language")).version == "Extended Mix"
