import time

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app


@pytest.fixture()
def client(ctx):
    app = create_app(ctx, start_worker=True)
    with TestClient(app) as c:
        yield c


def _wait_job(client, job_id, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get(f"/api/v1/jobs/{job_id}").json()
        if j["status"] in ("completed", "failed", "cancelled"):
            return j
        time.sleep(0.3)
    raise AssertionError("job timeout")


def test_full_flow(client, ctx, fixture_dir):
    assert client.get("/health").json()["ok"]
    st = client.get("/api/v1/status").json()
    assert st["enabled_providers"] == ["local"]
    r = client.post("/api/v1/library/index", json={"paths": [str(fixture_dir / "library")]})
    assert r.json()["added"] == 12
    with open(fixture_dir / "mix.mp3", "rb") as f:
        r = client.post("/api/v1/sets/upload?scan_mode=fast&title=Mix&dj=DJ",
                        files={"file": ("my mix.mp3", f, "audio/mpeg")})
    assert r.status_code == 200, r.text
    set_id, job_id = r.json()["set_id"], r.json()["job_id"]
    j = _wait_job(client, job_id)
    assert j["status"] == "completed", j
    tl = client.get(f"/api/v1/sets/{set_id}/tracklist").json()
    tracks = [t for t in tl if t["kind"] == "track" and t["status"] in ("confirmed", "likely")]
    assert len(tracks) >= 3
    # evidence & correction
    occ = tracks[0]["occurrence_id"]
    ev = client.get(f"/api/v1/occurrences/{occ}/evidence").json()
    assert ev["evidence"] and ev["evidence"][0]["provider"] == "local"
    r = client.post(f"/api/v1/occurrences/{occ}/correct", json={"action": "edit", "artist": "Real Artist",
                                                                "title": "Real Title", "version": "Extended Mix"})
    assert r.json()["status"] == "manual"
    # a rescan must not overwrite the manual correction
    job2 = client.post(f"/api/v1/sets/{set_id}/scan", json={"mode": "fast"}).json()["job_id"]
    assert _wait_job(client, job2)["status"] == "completed"
    tl2 = client.get(f"/api/v1/sets/{set_id}/tracklist").json()
    manual = [t for t in tl2 if t["occurrence_id"] == occ][0]
    assert manual["artist"] == "Real Artist" and manual["status"] == "manual"
    assert not any(t["title"] == tracks[0]["title"] and t["status"] in ("confirmed", "likely") for t in tl2)
    # exports
    for fmt in ("txt", "csv", "json", "md", "cue", "m3u8", "soundiiz", "youtube"):
        r = client.get(f"/api/v1/sets/{set_id}/export?format={fmt}")
        assert r.status_code == 200 and len(r.text) > 5, fmt
    assert "Real Artist - Real Title (Extended Mix)" in client.get(
        f"/api/v1/sets/{set_id}/export?format=soundiiz").text
    # HTTP Range playback
    r = client.get(f"/api/v1/sets/{set_id}/audio", headers={"Range": "bytes=0-1023"})
    assert r.status_code == 206 and len(r.content) == 1024
    peaks = client.get(f"/api/v1/sets/{set_id}/peaks?max_points=500").json()
    assert 100 <= len(peaks["peaks"]) <= 500
    assert client.get("/api/v1/tracks").json()
    assert client.get("/api/v1/unknowns").status_code == 200
    assert client.post("/api/v1/maintenance/backup").json()["size"] > 0


def test_validation_and_security(client):
    r = client.post("/api/v1/sets/import-url", json={"url": "http://169.254.169.254/latest"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_url"
    r = client.post("/api/v1/sets/import-url", json={"url": "https://soundcloud.com/dj/set-1?utm=x"})
    assert r.json()["needs_file"] and r.json()["canonical_url"] == "https://soundcloud.com/dj/set-1"
    r = client.post("/api/v1/sets/upload", files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 415
    r = client.post("/api/v1/sets/upload", files={"file": ("fake.mp3", b"not audio", "audio/mpeg")})
    assert r.status_code == 400
    r = client.put("/api/v1/settings/providers", json={"name": "shazam", "enabled": True})
    assert r.status_code == 400  # terms must be accepted explicitly
    assert client.get("/api/v1/sets/nope").status_code == 404


def test_token_required(ctx, monkeypatch):
    ctx.settings.auth_token = "s3cret"
    app = create_app(ctx, start_worker=False)
    with TestClient(app) as c:
        assert c.get("/api/v1/sets").status_code == 401
        assert c.get("/api/v1/sets", headers={"Authorization": "Bearer s3cret"}).status_code == 200
        assert c.get("/health").status_code == 200
