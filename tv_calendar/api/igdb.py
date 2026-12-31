"""
Upcoming game releases from IGDB (Twitch's game database).

Authenticates via Twitch OAuth, then queries IGDB's ``/release_dates`` endpoint
for PC and PS5 releases within a configurable day window (default 365 days
ahead). Results are cached for one hour so the modal stays responsive without
hammering the API.

Two views, fetched independently so opening the modal never pays for both:

* **Top 50** (the modal's default tab) — the 50 most-hyped PC/PS5 games
  releasing in the window, ranked server-side by IGDB's ``hypes`` on the
  /games endpoint. One small request, so it's the tab that loads first.
* **All** — every PC/PS5 release in the window, sorted by date. Paginates
  through IGDB fully. Only fetched when the "All Games" tab is opened.

The Twitch token is obtained automatically from the client id + secret and
cached for its lifetime (~60 days). No manual token management needed.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from .. import config
from ..infra import http
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

IGDB_RELEASE_DATES_URL = "https://api.igdb.com/v4/release_dates"
IGDB_GAMES_URL = "https://api.igdb.com/v4/games"
TWITCH_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
IGDB_COVER_URL = "https://images.igdb.com/igdb/image/upload/t_cover_big/{image_id}.jpg"

#: Platform IDs: 6 = PC (Windows), 167 = PlayStation 5
TARGET_PLATFORMS = "(6, 167)"

#: Default / max search window, in days, for both tabs.
DEFAULT_DAYS = 365
MAX_DAYS = 730

_FIELDS = (
    "fields game.name, date, human, platform.name, "
    "game.genres.name, game.involved_companies.company.name, "
    "game.hypes, game.follows, game.cover.image_id; "
)


# ---------------------------------------------------------------------------
# Twitch OAuth
# ---------------------------------------------------------------------------
_token_cache: dict[str, Any] = {"token": None, "expires_at": 0.0}


def _get_access_token() -> str:
    """Obtain (or reuse) a Twitch OAuth bearer token.

    Tokens last ~60 days; we cache and reuse until 5 minutes before expiry.
    """
    now = time.time()
    if _token_cache["token"] and now < _token_cache["expires_at"] - 300:
        return _token_cache["token"]

    client_id = getattr(config, "IGDB_CLIENT_ID", "")
    client_secret = getattr(config, "IGDB_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        raise RuntimeError(
            "IGDB_CLIENT_ID and IGDB_CLIENT_SECRET must be set "
            "(free at https://dev.twitch.tv/console/apps)"
        )

    response = http.post(
        TWITCH_TOKEN_URL,
        params={
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "client_credentials",
        },
    )
    response.raise_for_status()
    data = response.json()
    token = data["access_token"]
    expires_in = data.get("expires_in", 5_000_000)
    _token_cache["token"] = token
    _token_cache["expires_at"] = now + expires_in
    log.info("IGDB: obtained Twitch token (expires in %dd)", expires_in // 86400)
    return token


def _headers() -> dict[str, str]:
    token = _get_access_token()
    client_id = getattr(config, "IGDB_CLIENT_ID", "")
    return {"Client-ID": client_id, "Authorization": f"Bearer {token}"}


def _date_window(days: int) -> tuple[int, int]:
    now = datetime.now()
    start_ts = int(now.timestamp())
    end_ts = int((now + timedelta(days=days)).timestamp())
    return start_ts, end_ts


def _clamp_days(days: int | float | None) -> int:
    try:
        days = int(days)
    except (TypeError, ValueError):
        return DEFAULT_DAYS
    return max(1, min(days, MAX_DAYS))


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class GameRelease:
    """One upcoming game release."""

    name: str
    release_date_human: str
    release_timestamp: int
    platform: str
    genres: tuple[str, ...]
    studios: str
    anticipation: int
    cover_url: str = ""
    #: True when the art is a wide (landscape) capsule rather than a portrait
    #: box-art cover. Steam serves both shapes; the renderer sizes the
    #: thumbnail accordingly instead of centre-cropping a wide image.
    art_landscape: bool = False

    @property
    def is_top(self) -> bool:
        return self.anticipation > 0


# ---------------------------------------------------------------------------
# Row parsing / dedup shared by both fetchers
# ---------------------------------------------------------------------------
def _cover_url(image_id: str | None) -> str:
    if not image_id:
        return ""
    return IGDB_COVER_URL.format(image_id=image_id)


def _parse_release_rows(data: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for item in data:
        game_data = item.get("game") or {}
        if not isinstance(game_data, dict):
            game_data = {}
        platform_data = item.get("platform") or {}
        if not isinstance(platform_data, dict):
            platform_data = {}

        game_name = game_data.get("name", "Unknown Game")
        platform_name = platform_data.get("name", "Unknown Platform")
        release_human = item.get("human", "TBD")
        release_ts = item.get("date", 0)

        genres_list = game_data.get("genres") or []
        genres = tuple(
            g.get("name") for g in genres_list
            if isinstance(g, dict) and g.get("name")
        ) or ("Unknown Genre",)

        companies = game_data.get("involved_companies") or []
        studios = ", ".join(sorted({
            c["company"]["name"]
            for c in companies
            if isinstance(c, dict) and isinstance(c.get("company"), dict)
            and c["company"].get("name")
        })) or "Unknown Studio"

        hypes = game_data.get("hypes", 0) or 0
        follows = game_data.get("follows", 0) or 0

        cover = game_data.get("cover") or {}
        image_id = cover.get("image_id") if isinstance(cover, dict) else None

        rows.append({
            "name": game_name,
            "release_human": release_human,
            "release_ts": release_ts,
            "platform": platform_name,
            "genres": genres,
            "studios": studios,
            "anticipation": hypes + follows,
            "cover_url": _cover_url(image_id),
        })
    return rows


def _dedupe_prefer_pc(rows: list[dict]) -> pd.DataFrame:
    """Collapse duplicate titles listed on both platforms, preferring PC."""
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["priority"] = df["platform"].apply(lambda p: 1 if "PC" in str(p) else 2)
    df = df.sort_values(["name", "priority", "release_ts"])
    df = df.drop_duplicates(subset=["name"], keep="first")
    return df


def _row_to_release(row: pd.Series) -> GameRelease:
    return GameRelease(
        name=row["name"],
        release_date_human=row["release_human"],
        release_timestamp=int(row["release_ts"]),
        platform=row["platform"],
        genres=row["genres"],
        studios=row["studios"],
        anticipation=int(row["anticipation"]),
        cover_url=row.get("cover_url", "") or "",
    )


# ---------------------------------------------------------------------------
# Manual TTL cache, keyed by (kind, days) so each search-window choice is
# cached independently. Kept local (rather than a shared decorator) so the
# Top 50 / All fetchers can be invalidated together via clear_cache().
# ---------------------------------------------------------------------------
_CACHE_TTL = 3600.0  # 1 hour
_cache: dict[tuple[str, int], tuple[float, list[GameRelease]]] = {}


def _cache_get(key: tuple[str, int]) -> list[GameRelease] | None:
    entry = _cache.get(key)
    if entry and (time.time() - entry[0]) < _CACHE_TTL:
        return entry[1]
    return None


def _cache_set(key: tuple[str, int], value: list[GameRelease]) -> None:
    _cache[key] = (time.time(), value)


def clear_cache() -> None:
    """Drop all cached IGDB results (used by the modal's Refresh button)."""
    _cache.clear()


# ---------------------------------------------------------------------------
# Fetchers
# ---------------------------------------------------------------------------
def fetch_top50(days: int = DEFAULT_DAYS, force: bool = False) -> list[GameRelease]:
    """Return up to 50 most-anticipated PC/PS5 releases within ``days`` days,
    most hyped first. The modal's default view."""
    days = _clamp_days(days)
    key = ("top50", days)
    if not force:
        cached = _cache_get(key)
        if cached is not None:
            return cached

    headers = _headers()
    start_ts, end_ts = _date_window(days)

    # Ranked on /games, not /release_dates. The old query sorted release rows
    # by ``game.follows`` — IGDB retired ``follows`` (always 0 now) and ignores
    # sorts on nested fields anyway, so it returned an arbitrary 500 of the
    # window's thousands of releases and the "Top 50" was obscure indies.
    # ``hypes`` is top-level on /games, so IGDB sorts the whole catalogue.
    query = (
        "fields name, hypes, first_release_date, cover.image_id, genres.name, "
        "involved_companies.company.name, "
        "release_dates.date, release_dates.human, release_dates.platform.name; "
        f"where first_release_date >= {start_ts} & first_release_date <= {end_ts} "
        f"& platforms = {TARGET_PLATFORMS} & hypes > 0; "
        "sort hypes desc; "
        "limit 50;"
    )

    try:
        response = http.post(IGDB_GAMES_URL, headers=headers, data=query)
        response.raise_for_status()
        data = response.json()
    except Exception as exc:
        log.warning("IGDB top50 fetch failed: %s", exc)
        data = []

    rows = _parse_game_rows(data, start_ts, end_ts)
    top50 = [_row_to_release(pd.Series(row)) for row in rows]
    top50.sort(key=lambda g: -g.anticipation)

    _cache_set(key, top50)
    log.info("IGDB: top %d most-hyped games fetched for %d-day window",
             len(top50), days)
    return top50


_PLATFORM_IDS = {6, 167}
_PC_PLATFORM_ID = 6


def _parse_game_rows(data: list[dict], start_ts: int, end_ts: int) -> list[dict]:
    """Shape /games results like :func:`_parse_release_rows` output.

    Date and platform come from the game's own release rows: the PC one in the
    window if there is one (matching the PC-first rule of the "All" tab), else
    the earliest PS5 one, else ``first_release_date``.
    """
    rows: list[dict] = []
    for game in data:
        if not isinstance(game, dict) or not game.get("name"):
            continue

        candidates = []
        for rd in game.get("release_dates") or []:
            if not isinstance(rd, dict):
                continue
            platform = rd.get("platform") if isinstance(rd.get("platform"), dict) else {}
            ts = rd.get("date") or 0
            if platform.get("id") in _PLATFORM_IDS and start_ts <= ts <= end_ts:
                is_pc = platform.get("id") == _PC_PLATFORM_ID
                candidates.append((0 if is_pc else 1, ts, rd.get("human") or "TBD",
                                   platform.get("name") or "Unknown Platform"))
        if candidates:
            _, release_ts, release_human, platform_name = min(candidates)
        else:
            release_ts = game.get("first_release_date") or 0
            release_human = (datetime.fromtimestamp(release_ts).strftime("%b %d, %Y")
                             if release_ts else "TBD")
            platform_name = "Unknown Platform"

        genres = tuple(
            g.get("name") for g in game.get("genres") or []
            if isinstance(g, dict) and g.get("name")
        ) or ("Unknown Genre",)

        studios = ", ".join(sorted({
            c["company"]["name"]
            for c in game.get("involved_companies") or []
            if isinstance(c, dict) and isinstance(c.get("company"), dict)
            and c["company"].get("name")
        })) or "Unknown Studio"

        cover = game.get("cover") or {}
        image_id = cover.get("image_id") if isinstance(cover, dict) else None

        rows.append({
            "name": game["name"],
            "release_human": release_human,
            "release_ts": release_ts,
            "platform": platform_name,
            "genres": genres,
            "studios": studios,
            "anticipation": game.get("hypes", 0) or 0,
            "cover_url": _cover_url(image_id),
        })
    return rows


def fetch_all(days: int = DEFAULT_DAYS, force: bool = False) -> list[GameRelease]:
    """Return every PC/PS5 release within ``days`` days, sorted by date.

    Paginates through IGDB fully (up to 1500 entries, 3 pages x 500). Only
    called when the "All Games" tab is opened, so the default Top 50 view
    never pays this cost.
    """
    days = _clamp_days(days)
    key = ("all", days)
    if not force:
        cached = _cache_get(key)
        if cached is not None:
            return cached

    headers = _headers()
    start_ts, end_ts = _date_window(days)

    all_rows: list[dict] = []
    limit = 500
    offset = 0

    while True:
        query = (
            _FIELDS +
            f"where date >= {start_ts} & date <= {end_ts} "
            f"& game != null & platform = {TARGET_PLATFORMS}; "
            "sort date asc; "
            f"limit {limit}; offset {offset};"
        )
        try:
            response = http.post(IGDB_RELEASE_DATES_URL, headers=headers, data=query)
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            log.warning("IGDB page %d failed: %s", offset // limit + 1, exc)
            break

        if not data:
            break

        all_rows.extend(_parse_release_rows(data))

        if len(data) < limit:
            break
        offset += limit
        time.sleep(0.3)

    df = _dedupe_prefer_pc(all_rows)
    if df.empty:
        _cache_set(key, [])
        return []

    df = df.sort_values("release_ts")
    releases = [_row_to_release(row) for _, row in df.iterrows()]

    _cache_set(key, releases)
    log.info("IGDB: %d upcoming games fetched for %d-day window", len(releases), days)
    return releases


# ---------------------------------------------------------------------------
# ⏱ How long to beat (IGDB's own player-submitted times, official API)
# ---------------------------------------------------------------------------
IGDB_EXTERNAL_URL = "https://api.igdb.com/v4/external_games"
IGDB_TTB_URL = "https://api.igdb.com/v4/game_time_to_beats"
STEAM_SOURCE = 1          # external_game_source: Steam


def _post_igdb(url: str, body: str) -> list:
    response = http.post(url, headers=_headers(), data=body, timeout=15)
    response.raise_for_status()
    data = response.json()
    return data if isinstance(data, list) else []


def igdb_ids_for_steam(appids) -> dict[str, int]:
    """Steam app id -> IGDB game id (apps IGDB doesn't know are left out)."""
    ids = [str(a) for a in dict.fromkeys(appids) if str(a).isdigit()]
    out: dict[str, int] = {}
    for i in range(0, len(ids), 200):
        chunk = ",".join(f'"{a}"' for a in ids[i:i + 200])
        for row in _post_igdb(IGDB_EXTERNAL_URL,
                              f"fields game, uid; where uid = ({chunk}) & external_game_source = {STEAM_SOURCE}; "
                              "limit 500;"):
            if row.get("game") and str(row.get("uid")) not in out:
                out[str(row["uid"])] = int(row["game"])
    return out


def igdb_id_for_name(name: str) -> int | None:
    """The IGDB game called ``name``: an exact (case/punctuation-blind) title
    match first, else the top search hit for a released game."""
    import re

    def norm(s):
        return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()

    name = str(name or "").strip()
    if not name:
        return None
    safe = name.replace('"', '\\"')
    rows = _post_igdb(IGDB_GAMES_URL, f'search "{safe}"; fields id, name, first_release_date; limit 10;')
    want = norm(name)
    for row in rows:
        if norm(row.get("name")) == want:
            return int(row["id"])
    released = [r for r in rows if r.get("first_release_date")]
    return int(released[0]["id"]) if released else None


def time_to_beat(igdb_ids) -> dict[int, tuple[int, int, int, int]]:
    """IGDB game id -> (main story, main + extras, completionist, players), in seconds."""
    ids = [int(i) for i in dict.fromkeys(igdb_ids) if i]
    out: dict[int, tuple[int, int, int, int]] = {}
    for i in range(0, len(ids), 200):
        chunk = ",".join(map(str, ids[i:i + 200]))
        for row in _post_igdb(IGDB_TTB_URL, f"fields game_id, hastily, normally, completely, count; "
                                            f"where game_id = ({chunk}); limit 500;"):
            try:
                out[int(row["game_id"])] = (int(row.get("hastily") or 0), int(row.get("normally") or 0),
                                            int(row.get("completely") or 0), int(row.get("count") or 0))
            except (KeyError, TypeError, ValueError):
                continue
    return out


# ---------------------------------------------------------------------------
# Name search — used by the "Search & Add Shows" panel's Games checkbox.
# Separate from the release-date browser above: this hits /games with a
# `search "<query>"` clause (find-by-title), not /release_dates
# (find-by-date-range). Same Twitch credentials, same token cache.
# ---------------------------------------------------------------------------
def search_games(query: str, limit: int = 8) -> list[dict]:
    """Search IGDB by title. Returns plain dicts (not GameRelease — search
    hits aren't tied to a single release_date row), one per matched game:

        name, cover_url, genres (tuple), platforms (str), studios (str),
        release_human (str), release_ts (int), url (igdb.com page), igdb_id
    """
    query = (query or "").strip()
    if not query:
        return []

    headers = _headers()
    safe_query = query.replace('"', '\\"')
    limit = max(1, min(int(limit or 8), 50))

    body = (
        f'search "{safe_query}"; '
        "fields id, name, cover.image_id, genres.name, first_release_date, "
        "platforms.name, involved_companies.company.name, url; "
        f"where platforms = {TARGET_PLATFORMS}; "
        f"limit {limit};"
    )

    try:
        response = http.post(IGDB_GAMES_URL, headers=headers, data=body)
        response.raise_for_status()
        data = response.json()
    except Exception as exc:
        log.warning("IGDB search failed for %r: %s", query, exc)
        return []

    results: list[dict] = []
    for item in data:
        genres = tuple(
            g.get("name") for g in (item.get("genres") or [])
            if isinstance(g, dict) and g.get("name")
        ) or ("Unknown Genre",)

        platforms = ", ".join(
            p.get("name") for p in (item.get("platforms") or [])
            if isinstance(p, dict) and p.get("name")
        ) or "Unknown Platform"

        companies = item.get("involved_companies") or []
        studios = ", ".join(sorted({
            c["company"]["name"] for c in companies
            if isinstance(c, dict) and isinstance(c.get("company"), dict)
            and c["company"].get("name")
        })) or "Unknown Studio"

        cover = item.get("cover") or {}
        image_id = cover.get("image_id") if isinstance(cover, dict) else None

        release_ts = item.get("first_release_date") or 0
        release_human = (
            datetime.fromtimestamp(release_ts).strftime("%d/%m/%Y")
            if release_ts else "TBD"
        )

        results.append({
            "name": item.get("name") or "Unknown Game",
            "cover_url": _cover_url(image_id),
            "genres": genres,
            "platforms": platforms,
            "studios": studios,
            "release_human": release_human,
            "release_ts": release_ts,
            "url": item.get("url") or "",
            "igdb_id": item.get("id"),
        })

    return results
