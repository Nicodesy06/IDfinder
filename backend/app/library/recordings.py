from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Recording
from app.metadata.normalize import norm_key, split_version


def get_or_create_recording(s: Session, artist: str, title: str, version: str | None, provider_ids: dict[str, str],
                            extra: dict[str, Any] | None = None, provenance_source: str = "") -> Recording:
    """Find by provider id, then ISRC, then normalized artist|title|version. Different versions stay separate."""
    extra = extra or {}
    if version is None:
        title, version = split_version(title)
    for prov, pid in provider_ids.items():
        if not pid:
            continue
        if not prov.isidentifier():
            continue
        r = s.scalar(select(Recording).where(func.json_extract(Recording.external_ids, f"$.{prov}") == pid))
        if r:
            return r
    isrc = extra.get("isrc")
    if isrc:
        r = s.scalar(select(Recording).where(Recording.isrc == isrc))
        if r:
            _merge_ids(r, provider_ids)
            return r
    key = norm_key(artist, title, version)
    r = s.scalar(select(Recording).where(Recording.norm_key == key))
    if r:
        _merge_ids(r, provider_ids)
        _fill(r, extra, provenance_source)
        return r
    r = Recording(artist=artist, title=title, version=version, norm_key=key, external_ids=dict(provider_ids),
                  provenance={"artist": provenance_source, "title": provenance_source})
    _fill(r, extra, provenance_source)
    s.add(r)
    s.flush()
    return r


def _merge_ids(r: Recording, ids: dict[str, str]) -> None:
    merged = dict(r.external_ids or {})
    changed = False
    for k, v in ids.items():
        if v and k not in merged:
            merged[k] = v
            changed = True
    if changed:
        r.external_ids = merged


def _fill(r: Recording, extra: dict[str, Any], src: str) -> None:
    prov = dict(r.provenance or {})
    for f in ("isrc", "label", "year", "duration_ms", "bpm", "key", "artwork_url"):
        v = extra.get(f)
        if v is not None and getattr(r, f, None) in (None, ""):
            setattr(r, f, v)
            prov[f] = src
    links = extra.get("links")
    if links:
        r.links = {**(r.links or {}), **links}
    r.provenance = prov
