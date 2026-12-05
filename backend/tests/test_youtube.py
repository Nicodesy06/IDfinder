"""YouTube destination with a fake API (no real quota or credentials)."""

from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.catalog.youtube_resolver import classify, iso_duration_s, score
from app.core import secrets as sec
from app.db.models import Playlist, PlaylistJob, PlaylistJobItem
from app.library.recordings import get_or_create_recording
from app.playlists import service, youtube
from app.playlists.quota import SEARCH_PER_DAY, QuotaExhausted, YouTubeQuota
from app.workers.playlist_jobs import PlaylistPusher, create_push_job


@pytest.fixture(autouse=True)
def mem_secrets():
    sec.use_memory_only(True)
    sec._mem.clear()
    yield
    sec._mem.clear()
    sec.use_memory_only(False)


class FakeYT:
    def __init__(self, fail_insert_once=False):
        self.playlists: dict[str, list[tuple[str, str]]] = {}
        self.searches = 0
        self.fail_insert_once = fail_insert_once

    def search_videos(self, q, max_results=8):
        self.searches += 1
        if "Nothing" in q:
            return []
        vid = "v_" + q.split()[0] + q.split()[1]
        return [{"id": {"videoId": vid}, "snippet": {"title": q.replace(" Extended Mix", " (Extended Mix)"),
                                                      "channelTitle": q.split()[0] + " " + q.split()[1] + " - Topic"}},
                {"id": {"videoId": vid + "_mix"}, "snippet": {"title": q + " DJ set 2 hours", "channelTitle": "x"}}]

    def videos(self, ids):
        return [{"id": i, "contentDetails": {"duration": "PT2H" if i.endswith("_mix") else "PT6M40S"},
                 "status": {"privacyStatus": "public"}} for i in ids]

    def create_playlist(self, title, desc, privacy):
        assert privacy == "private"
        pid = f"PL{len(self.playlists)}"
        self.playlists[pid] = []
        return pid

    def insert_item(self, pid, vid):
        self.playlists[pid].append((f"it{len(self.playlists[pid])}", vid))
        if self.fail_insert_once:
            self.fail_insert_once = False
            raise youtube.YouTubeTransient("timeout after write")  # remote write happened, response lost
        return self.playlists[pid][-1][0]

    def list_items(self, pid):
        return [{"id": i, "snippet": {"resourceId": {"videoId": v}}} for i, v in self.playlists[pid]]


def test_resolver_scoring():
    assert iso_duration_s("PT1H2M3S") == 3723
    good = {"snippet": {"title": "Artist X - Body Language (Extended Mix)", "channelTitle": "Artist X - Topic"},
            "contentDetails": {"duration": "PT6M41S"}}
    mix = {"snippet": {"title": "Artist X - Body Language live DJ set", "channelTitle": "Club"},
           "contentDetails": {"duration": "PT1H30M"}}
    cover = {"snippet": {"title": "Body Language (cover) tutorial", "channelTitle": "Teacher"}}
    s1, _ = score(good, "Artist X", "Body Language", "Extended Mix", 401_000)
    s2, _ = score(mix, "Artist X", "Body Language", "Extended Mix", 401_000)
    s3, _ = score(cover, "Artist X", "Body Language", None, None)
    assert s1 > 85 > s2 and s3 < 40
    assert classify(s1, s2) == "exact" and classify(30, 0) == "missing"


def test_quota_buckets(ctx):
    q = YouTubeQuota(lambda: ctx.get_kv("q"), lambda v: ctx.set_kv("q", v))
    for _ in range(SEARCH_PER_DAY):
        q.check("search")
        q.spend("search")
    with pytest.raises(QuotaExhausted):
        q.check("search")
    q.check("playlistItems.insert")  # separate bucket still available
    est = YouTubeQuota.estimate(250, 250, True)
    assert est["searches"] == 250 and est["units"] == 12_550 and est["estimated_days"] == 3


def _playlist(ctx, n=5):
    with ctx.session() as s:
        p = Playlist(name="Push me")
        s.add(p)
        s.flush()
        ids = [get_or_create_recording(s, f"Artist{i} X", f"Track{i}", "Extended Mix", {},
                                       extra={"duration_ms": 400_000}).id for i in range(n)]
        ids.append(get_or_create_recording(s, "Nothing Here", "Ghost", None, {}).id)
        service.add_items(s, p.id, recording_ids=ids)
        return p.id


def test_push_job_checkpoint_resume_and_no_duplicates(ctx):
    pid = _playlist(ctx)
    fake = FakeYT(fail_insert_once=True)
    jid = create_push_job(ctx, pid)
    pusher = PlaylistPusher(ctx, client=fake)
    assert pusher.run(jid, max_items=2) == "interrupted"  # checkpoint mid-way
    status = PlaylistPusher(ctx, client=fake).run(jid)  # "restart"
    assert status == "partial"  # the ghost track is missing, everything else added
    with ctx.session() as s:
        job = s.get(PlaylistJob, jid)
        assert job.counters["final_added"] == 5 and job.counters["final_missing"] == 1
        assert job.counters.get("verified_after_uncertain") == 1
    vids = [v for _, v in fake.playlists["PL0"]]
    assert len(vids) == len(set(vids)) == 5  # uncertain insert verified remotely: no duplicate
    assert not any(v.endswith("_mix") for v in vids)  # full mix rejected
    # second push of the same playlist reuses cached mappings: no new searches
    before = fake.searches
    jid2 = create_push_job(ctx, pid)
    PlaylistPusher(ctx, client=fake).run(jid2)
    assert fake.searches == before  # mappings (incl. missing) are cached


def test_push_pauses_on_quota_and_auth(ctx):
    pid = _playlist(ctx, 2)
    q = YouTubeQuota(lambda: ctx.get_kv("yt_quota"), lambda v: ctx.set_kv("yt_quota", v))
    q.mark_exhausted("search")
    jid = create_push_job(ctx, pid)
    assert PlaylistPusher(ctx, client=FakeYT(), quota=q).run(jid) == "quota_exhausted"
    with ctx.session() as s:
        j = s.get(PlaylistJob, jid)
        assert j.retry_at is not None
        assert s.query(PlaylistJobItem).filter_by(job_id=jid, status="added").count() == 0

    class Expired(FakeYT):
        def search_videos(self, q, max_results=8):
            raise youtube.AuthExpired("refresh token rejected")
    ctx.set_kv("yt_quota", None)
    jid2 = create_push_job(ctx, pid)
    assert PlaylistPusher(ctx, client=Expired()).run(jid2) == "auth_expired"


def test_oauth_flow_and_api(ctx):
    seen = {}

    def handler(req: httpx.Request):
        body = parse_qs(req.content.decode())
        seen.update(body)
        return httpx.Response(200, json={"access_token": "at", "refresh_token": "rt", "expires_in": 3600})

    with TestClient(create_app(ctx, start_worker=False)) as c:
        a = c.get("/api/v1/accounts").json()
        assert a["youtube"]["state"] == "not_configured"
        assert c.post("/api/v1/accounts/youtube/connect").status_code == 400
        c.put("/api/v1/accounts/youtube/client", json={"client_id": "1234567890.apps.googleusercontent.com"})
        r = c.post("/api/v1/accounts/youtube/connect?open_browser=false").json()
        q = parse_qs(urlparse(r["auth_url"]).query)
        assert q["code_challenge_method"] == ["S256"] and q["redirect_uri"][0].startswith("http://127.0.0.1:")
        youtube.finish_auth(q["state"][0], "the-code", transport=httpx.MockTransport(handler))
        assert seen["code_verifier"] and seen["grant_type"] == ["authorization_code"]
        assert sec.get_secret(youtube.K_REFRESH) == "rt"
        with pytest.raises(ValueError):
            youtube.finish_auth(q["state"][0], "again")  # state is single-use
        assert c.get("/oauth/youtube/callback?state=bogus&code=x").status_code == 200
        pid = _playlist(ctx, 1)
        est = c.get(f"/api/v1/playlists/{pid}/push/estimate").json()
        assert est["tracks"] == 2 and est["searches"] == 2
        jid = c.post(f"/api/v1/playlists/{pid}/push", json={}).json()["job_id"]
        assert c.get(f"/api/v1/playlist-jobs/{jid}").json()["status"] == "queued"
