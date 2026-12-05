"""Auth token, URL validation (SSRF allowlist) and upload helpers."""

from __future__ import annotations

import hmac
import ipaddress
import socket
from urllib.parse import urlparse

from fastapi import HTTPException, Request

PLATFORMS = {
    "soundcloud": {"soundcloud.com", "www.soundcloud.com", "m.soundcloud.com", "on.soundcloud.com"},
    "youtube": {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"},
    "mixcloud": {"mixcloud.com", "www.mixcloud.com", "m.mixcloud.com"},
}


def check_token(request: Request, token: str | None) -> None:
    if not token:
        return
    supplied = None
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        supplied = auth[7:].strip()
    supplied = supplied or request.headers.get("x-djih-token") or request.query_params.get("token")
    if not supplied or not hmac.compare_digest(supplied, token):
        raise HTTPException(status_code=401, detail={"code": "unauthorized", "message": "missing or invalid token"})


def classify_url(url: str) -> tuple[str, str]:
    """Return (platform, canonical_url) or raise ValueError. Only https and allowlisted hosts."""
    if len(url) > 2048:
        raise ValueError("URL too long")
    u = urlparse(url.strip())
    if u.scheme not in ("https", "http"):
        raise ValueError("only http(s) URLs are accepted")
    host = (u.hostname or "").lower()
    if u.username or u.password or u.port not in (None, 80, 443):
        raise ValueError("credentials or custom ports are not allowed in URLs")
    for platform, hosts in PLATFORMS.items():
        if host in hosts:
            path = u.path.rstrip("/")
            canonical = f"https://{host.removeprefix('www.').removeprefix('m.')}{path}"
            if platform == "youtube":
                from urllib.parse import parse_qs

                v = parse_qs(u.query).get("v", [None])[0]
                if host == "youtu.be":
                    v = path.lstrip("/")
                if v:
                    canonical = f"https://www.youtube.com/watch?v={v}"
            return platform, canonical
    raise ValueError("unsupported platform (allowed: SoundCloud, YouTube, Mixcloud)")


def resolves_public(host: str) -> bool:
    """Block private/loopback/link-local targets before any server-side fetch."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return True
