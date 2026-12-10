"""Local JSON cache for NextCode.

Stores per-user profile snapshots, recent submissions, accumulated solved slugs,
and recommendation history — all in ~/.nextcode/cache.json.

Why a flat JSON file?
  Simple to inspect/debug, no dependency on SQLite or another library.
  The file is small (a few KB per user) and we only read/write on each CLI run.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

CACHE_DIR = Path.home() / ".nextcode"
CACHE_FILE = CACHE_DIR / "cache.json"

PROFILE_TTL = 3_600      # 1 hour — profile solve counts don't change that fast
RECENT_SUBS_TTL = 3_600  # 1 hour


def _load() -> dict:
    """Read the cache file; return empty dict on any error."""
    if not CACHE_FILE.exists():
        return {}
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _save(data: dict) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------


def get_profile(username: str) -> tuple[dict | None, bool]:
    """Return (raw_user_dict, is_fresh). (None, False) if not cached."""
    entry = _load().get("profiles", {}).get(username)
    if entry is None:
        return None, False
    fresh = (time.time() - entry["fetched_at"]) < PROFILE_TTL
    return entry["data"], fresh


def set_profile(username: str, data: dict) -> None:
    cache = _load()
    cache.setdefault("profiles", {})[username] = {
        "data": data,
        "fetched_at": time.time(),
    }
    _save(cache)


# ---------------------------------------------------------------------------
# Recent submissions
# ---------------------------------------------------------------------------


def get_recent_subs(username: str) -> tuple[list | None, bool]:
    """Return (subs_list, is_fresh). (None, False) if not cached."""
    entry = _load().get("recent_subs", {}).get(username)
    if entry is None:
        return None, False
    fresh = (time.time() - entry["fetched_at"]) < RECENT_SUBS_TTL
    return entry["data"], fresh


def set_recent_subs(username: str, data: list) -> None:
    cache = _load()
    cache.setdefault("recent_subs", {})[username] = {
        "data": data,
        "fetched_at": time.time(),
    }
    _save(cache)


# ---------------------------------------------------------------------------
# Accumulated solved slugs
# ---------------------------------------------------------------------------
# Each run we merge the latest recent-sub slugs into this set.
# Over many runs it grows into a reliable "already solved" list without
# needing authenticated API access to the full submission history.


def get_accumulated_solved(username: str) -> set[str]:
    return set(_load().get("accumulated_solved", {}).get(username, []))


def add_solved_slugs(username: str, slugs: set[str]) -> None:
    cache = _load()
    existing = set(cache.get("accumulated_solved", {}).get(username, []))
    merged = existing | slugs
    cache.setdefault("accumulated_solved", {})[username] = sorted(merged)
    _save(cache)


# ---------------------------------------------------------------------------
# Recommendation history
# ---------------------------------------------------------------------------
# Slugs we have previously recommended — penalised heavily so they aren't
# picked again. The user can wipe this with --clear-history.


def get_recommendation_history(username: str) -> list[str]:
    return _load().get("recommendation_history", {}).get(username, [])


def add_recommendations(username: str, slugs: list[str]) -> None:
    cache = _load()
    history: list[str] = cache.get("recommendation_history", {}).get(username, [])
    for slug in slugs:
        if slug not in history:
            history.append(slug)
    cache.setdefault("recommendation_history", {})[username] = history
    _save(cache)


def clear_history(username: str) -> None:
    cache = _load()
    cache.setdefault("recommendation_history", {}).pop(username, None)
    _save(cache)


# ---------------------------------------------------------------------------
# Session cookie
# ---------------------------------------------------------------------------
# Stored once so the user doesn't have to pass --session on every run.

def get_session_cookie(username: str) -> str | None:
    return _load().get("session_cookies", {}).get(username)


def set_session_cookie(username: str, cookie: str) -> None:
    cache = _load()
    cache.setdefault("session_cookies", {})[username] = cookie
    _save(cache)
