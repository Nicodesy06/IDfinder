"""YouTube Data API v3 (official) + Google OAuth for installed apps (system browser, PKCE S256, state,
loopback redirect to this backend). The OAuth client belongs to the USER (created in their Google Cloud
project); no developer credentials are shipped. Tokens are stored in the OS keychain."""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core import secrets as sec

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - endpoint, not a secret
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/youtube/v3"
SCOPE = "https://www.googleapis.com/auth/youtube"
K_CLIENT_ID, K_CLIENT_SECRET, K_REFRESH = "youtube.client_id", "youtube.client_secret", "youtube.refresh_token"


class AuthExpired(Exception):
    pass


class YouTubeQuotaError(Exception):
    pass


class YouTubeTransient(Exception):
    pass


@dataclass
class PendingAuth:
    verifier: str
    redirect_uri: str
    created: float


_pending: dict[str, PendingAuth] = {}


def configured() -> bool:
    return bool(sec.get_secret(K_CLIENT_ID))


def connected() -> bool:
    return bool(sec.get_secret(K_REFRESH))


def start_auth(redirect_uri: str) -> str:
    cid = sec.get_secret(K_CLIENT_ID)
    if not cid:
        raise ValueError("Add your own Google OAuth client (Desktop app) in Settings first")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    for k in [k for k, v in _pending.items() if time.time() - v.created > 900]:
        _pending.pop(k, None)
    _pending[state] = PendingAuth(verifier, redirect_uri, time.time())
    return AUTH_URL + "?" + urlencode({"client_id": cid, "redirect_uri": redirect_uri, "response_type": "code",
                                       "scope": SCOPE, "code_challenge": challenge, "code_challenge_method": "S256",
                                       "state": state, "access_type": "offline", "prompt": "consent"})


def finish_auth(state: str, code: str, transport: httpx.BaseTransport | None = None) -> None:
    p = _pending.pop(state, None)
    if p is None or time.time() - p.created > 900:
        raise ValueError("invalid or expired OAuth state")
    data = {"client_id": sec.get_secret(K_CLIENT_ID), "code": code, "code_verifier": p.verifier,
            "grant_type": "authorization_code", "redirect_uri": p.redirect_uri}
    cs = sec.get_secret(K_CLIENT_SECRET)
    if cs:
        data["client_secret"] = cs
    with httpx.Client(timeout=20, transport=transport) as c:
        r = c.post(TOKEN_URL, data=data)
    if r.status_code != 200:
        raise ValueError(f"token exchange failed ({r.status_code})")
    tok = r.json()
    if not tok.get("refresh_token"):
        raise ValueError("no refresh token returned; remove the app grant in your Google account and retry")
    sec.set_secret(K_REFRESH, tok["refresh_token"])


def disconnect(transport: httpx.BaseTransport | None = None) -> None:
    rt = sec.get_secret(K_REFRESH)
    sec.delete_secret(K_REFRESH)
    if rt:
        try:
            with httpx.Client(timeout=10, transport=transport) as c:
                c.post(REVOKE_URL, data={"token": rt})
        except httpx.HTTPError:
            pass


class YouTubeClient:
    def __init__(self, transport: httpx.BaseTransport | None = None):
        self.http = httpx.Client(timeout=30, transport=transport)
        self._access: str | None = None
        self._exp = 0.0

    def _token(self, force: bool = False) -> str:
        if self._access and not force and time.time() < self._exp - 60:
            return self._access
        rt = sec.get_secret(K_REFRESH)
        if not rt:
            raise AuthExpired("not connected")
        data = {"client_id": sec.get_secret(K_CLIENT_ID), "refresh_token": rt, "grant_type": "refresh_token"}
        cs = sec.get_secret(K_CLIENT_SECRET)
        if cs:
            data["client_secret"] = cs
        r = self.http.post(TOKEN_URL, data=data)
        if r.status_code in (400, 401):
            raise AuthExpired("refresh token rejected (expired or revoked; Testing-mode apps expire after 7 days)")
        if r.status_code != 200:
            raise YouTubeTransient(f"token refresh HTTP {r.status_code}")
        j = r.json()
        self._access, self._exp = j["access_token"], time.time() + float(j.get("expires_in", 3600))
        return self._access

    def _call(self, method: str, path: str, params: dict[str, Any], body: dict | None = None) -> dict[str, Any]:
        for attempt in range(2):
            r = self.http.request(method, API + path, params=params, json=body,
                                  headers={"Authorization": f"Bearer {self._token(force=attempt > 0)}"})
            if r.status_code == 401 and attempt == 0:
                continue
            if r.status_code == 401:
                raise AuthExpired("unauthorized")
            if r.status_code == 403:
                reasons = {e.get("reason") for e in (r.json().get("error", {}).get("errors") or [])}
                if reasons & {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"}:
                    raise YouTubeQuotaError(",".join(sorted(reasons)))
                raise YouTubeTransient(f"forbidden: {sorted(reasons)}")
            if r.status_code == 429 or r.status_code >= 500:
                raise YouTubeTransient(f"HTTP {r.status_code}")
            if r.status_code >= 400:
                raise ValueError(f"YouTube API error {r.status_code}: {r.text[:200]}")
            return r.json()
        raise AuthExpired("unauthorized")

    def search_videos(self, q: str, max_results: int = 8) -> list[dict[str, Any]]:
        d = self._call("GET", "/search", {"part": "snippet", "type": "video", "q": q, "maxResults": max_results,
                                          "videoEmbeddable": "any"})
        return d.get("items", [])

    def videos(self, ids: list[str]) -> list[dict[str, Any]]:
        out = []
        for i in range(0, len(ids), 50):
            d = self._call("GET", "/videos", {"part": "snippet,contentDetails,status", "id": ",".join(ids[i:i + 50])})
            out += d.get("items", [])
        return out

    def create_playlist(self, title: str, description: str, privacy: str = "private") -> str:
        d = self._call("POST", "/playlists", {"part": "snippet,status"},
                       {"snippet": {"title": title[:150], "description": description[:5000]},
                        "status": {"privacyStatus": privacy}})
        return d["id"]

    def insert_item(self, playlist_id: str, video_id: str) -> str:
        d = self._call("POST", "/playlistItems", {"part": "snippet"},
                       {"snippet": {"playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}})
        return d["id"]

    def list_items(self, playlist_id: str) -> list[dict[str, Any]]:
        out, token = [], None
        while True:
            p = {"part": "snippet", "playlistId": playlist_id, "maxResults": 50}
            if token:
                p["pageToken"] = token
            d = self._call("GET", "/playlistItems", p)
            out += d.get("items", [])
            token = d.get("nextPageToken")
            if not token:
                return out
