import json

import httpx
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.catalog.links import all_links
from app.metadata.musicbrainz import MusicBrainzClient, enrich, pick

REC = {"id": "mb-1", "title": "Body Language", "length": 401000, "isrcs": ["GBX123"],
       "artist-credit": [{"name": "Artist X", "joinphrase": ""}],
       "releases": [{"title": "EP", "date": "2024-03-01",
                     "label-info": [{"label": {"name": "Solid Grooves"}, "catalog-number": "SG001"}]}]}


def _transport(log):
    def handler(req: httpx.Request):
        log.append(req)
        assert req.headers["user-agent"].startswith("DJIDHunter/")
        if req.url.path.endswith("/recording") and "query" in req.url.params:
            return httpx.Response(200, json={"recordings": [REC, {**REC, "id": "mb-2", "title": "Body Language",
                                                                    "artist-credit": [{"name": "Someone Else"}]}]})
        if req.url.path.endswith("/recording/mb-1"):
            return httpx.Response(200, json=REC)
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def test_pick_requires_unambiguous_match():
    assert pick([REC], "Artist X", "Body Language", None)["id"] == "mb-1"
    assert pick([REC], "Artist X", "Body Language", "Extended Mix") is None  # never swap versions
    assert pick([REC, {**REC, "id": "mb-9"}], "Artist X", "Body Language", None) is None  # ambiguous


def test_enrich_with_cache_and_rate_limit(tmp_path):
    log = []
    c = MusicBrainzClient(tmp_path, transport=_transport(log), min_interval_s=0)
    out = enrich(c, "Artist X", "Body Language", None, None)
    assert out == {"mbid": "mb-1", "duration_ms": 401000, "isrc": "GBX123", "year": 2024, "label": "Solid Grooves",
                   "catalog_number": "SG001", "release_title": "EP"}
    n = len(log)
    enrich(c, "Artist X", "Body Language", None, None)
    assert len(log) == n  # served from disk cache


def test_links_are_marked():
    links = all_links("A", "T", "Extended Mix", {"shazam": "https://shazam.com/t/1"}, "mb-1")
    assert links["beatport"]["type"] == "search" and "Extended+Mix" in links["beatport"]["url"]
    assert links["shazam"]["type"] == "verified" and links["musicbrainz"]["type"] == "verified"


def test_enrich_endpoint_opt_in(ctx, tmp_path):
    from app.library.recordings import get_or_create_recording
    from app.metadata.musicbrainz import MusicBrainzClient

    with ctx.session() as s:
        rid = get_or_create_recording(s, "Artist X", "Body Language", None, {}).id
    ctx._mb = MusicBrainzClient(tmp_path / "mb", transport=_transport([]), min_interval_s=0)
    with TestClient(create_app(ctx, start_worker=False)) as c:
        assert c.post(f"/api/v1/tracks/{rid}/enrich").status_code == 400  # disabled by default: no network
        c.put("/api/v1/settings/providers", json={"name": "musicbrainz", "enabled": True})
        r = c.post(f"/api/v1/tracks/{rid}/enrich").json()
        assert r["matched"] and set(r["updated"]) == {"isrc", "label", "year", "duration_ms"}
        links = c.get(f"/api/v1/tracks/{rid}/links").json()
        assert links["musicbrainz"]["url"].endswith("/mb-1")
    json.dumps(links)
