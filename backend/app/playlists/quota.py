"""YouTube Data API quota tracking (documented Dec 2026): separate daily bucket of 100 search.list calls,
10,000 units/day for other endpoints (playlists.insert / playlistItems.insert = 50, list = 1). Reset at midnight
Pacific Time. Estimates only: Google's console is authoritative; a quotaExceeded error always wins."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

PT = ZoneInfo("America/Los_Angeles")
SEARCH_PER_DAY = 100
UNITS_PER_DAY = 10_000
COST = {"search": 0, "playlists.insert": 50, "playlistItems.insert": 50, "playlistItems.list": 1, "videos.list": 1,
        "playlists.list": 1, "channels.list": 1}
VERIFY_RESERVE_UNITS = 200  # keep some units for verification reads


def pt_day(now: datetime | None = None) -> str:
    return (now or datetime.now(PT)).astimezone(PT).strftime("%Y-%m-%d")


def next_reset(now: datetime | None = None) -> datetime:
    n = (now or datetime.now(PT)).astimezone(PT)
    return (n + timedelta(days=1)).replace(hour=0, minute=0, second=5, microsecond=0)


class QuotaExhausted(Exception):
    def __init__(self, bucket: str, reset_at: datetime):
        super().__init__(f"YouTube {bucket} quota exhausted until {reset_at.isoformat()}")
        self.bucket = bucket
        self.reset_at = reset_at


class YouTubeQuota:
    def __init__(self, load, save):
        self._load, self._save = load, save

    def state(self) -> dict:
        st = self._load() or {}
        if st.get("day") != pt_day():
            st = {"day": pt_day(), "search": 0, "units": 0}
        return st

    def check(self, op: str, n: int = 1, reserve: bool = True) -> None:
        st = self.state()
        if op == "search":
            if st["search"] + n > SEARCH_PER_DAY:
                raise QuotaExhausted("search", next_reset())
            return
        limit = UNITS_PER_DAY - (VERIFY_RESERVE_UNITS if reserve and COST[op] > 1 else 0)
        if st["units"] + COST[op] * n > limit:
            raise QuotaExhausted("units", next_reset())

    def spend(self, op: str, n: int = 1) -> None:
        st = self.state()
        if op == "search":
            st["search"] += n
        else:
            st["units"] += COST[op] * n
        self._save(st)

    def mark_exhausted(self, bucket: str) -> None:
        st = self.state()
        if bucket == "search":
            st["search"] = SEARCH_PER_DAY
        else:
            st["units"] = UNITS_PER_DAY
        self._save(st)

    def summary(self) -> dict:
        st = self.state()
        return {"day_pt": st["day"], "search_used": st["search"], "search_limit": SEARCH_PER_DAY,
                "units_used": st["units"], "units_limit": UNITS_PER_DAY, "resets_at": next_reset().isoformat()}

    @staticmethod
    def estimate(new_resolutions: int, inserts: int, create_playlist: bool) -> dict:
        units = inserts * COST["playlistItems.insert"] + (COST["playlists.insert"] if create_playlist else 0)
        days = max(-(-new_resolutions // SEARCH_PER_DAY), -(-units // (UNITS_PER_DAY - VERIFY_RESERVE_UNITS)), 1)
        return {"searches": new_resolutions, "units": units, "estimated_days": days if (new_resolutions or inserts) else 0}
