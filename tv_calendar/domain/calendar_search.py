"""🔎 Calendar search: find a tracked title, jump to it, step through seasons.

* ``search`` matches your calendar rows by name (starts-with first).
* ``tv_seasons`` lists a show's seasons from TMDB (number, premiere, episode
  count), cached, so a result can offer "S1 · Mar 2025  S2 · Mar 2026" chips.
* ``make_focus`` turns a pick into the calendar's focus: which month to show,
  which title to highlight, and — for a season other than the one your row
  tracks — which season's episodes to show (``inject_focus_season``), since
  the calendar normally only knows the latest season of each show.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import pandas as pd

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger
from .identity import SHOW_ID_COLUMN, row_show_id

log = get_logger(__name__)

MAX_RESULTS = 8


@dataclass(frozen=True)
class Season:
    number: int
    premiere: date | None
    episodes: int = 0


@dataclass
class Match:
    name: str
    kind: str                       # tv | anime | movie | game
    start: date | None
    tmdb_id: int | None
    shift: int = 0                  # days added to TMDB air dates on this calendar
    seasons: list[Season] = field(default_factory=list)
    current_season: int | None = None
    show_id: str = ""


def _int(value) -> int | None:
    try:
        if value is None or (isinstance(value, float) and pd.isna(value)) or value == "":
            return None
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _date(value) -> date | None:
    try:
        return datetime.strptime(str(value).strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def row_kind(row) -> str:
    kind = str(row.get("Type") or "tv").strip().lower()
    if kind == "game":
        return "game"
    if str(row.get("Anime") or "").strip().lower() == "anime":
        return "anime"
    return "movie" if kind == "movie" else "tv"


def row_shift(row) -> int:
    """Days the calendar adds to TMDB air dates for this row (see schedule._process_row)."""
    if row_kind(row) in ("movie", "game"):
        return 0
    base = 0 if row_kind(row) == "anime" else 1
    return base + (_int(row.get("ShiftOffset")) or 0)


def search(frame: pd.DataFrame | None, query: str, today: date | None = None,
           limit: int = MAX_RESULTS) -> list[Match]:
    q = (query or "").strip().lower()
    if not q or frame is None or frame.empty:
        return []
    today = today or date.today()
    found = []
    for _, row in frame.iterrows():
        name = str(row.get("Name") or "").strip()
        low = name.lower()
        if not name or q not in low:
            continue
        start = _date(row.get("Start date"))
        rank = 0 if low.startswith(q) else 1 if any(w.startswith(q) for w in low.split()) else 2
        distance = abs((start - today).days) if start else 10 ** 6
        found.append(((rank, distance, low), Match(
            name=name, kind=row_kind(row), start=start,
            tmdb_id=_int(row.get("TMDB ID")), shift=row_shift(row),
            show_id=str(row_show_id(row) or name))))
    found.sort(key=lambda pair: pair[0])
    return [m for _, m in found[:limit]]


@ttl_cache(ttl=12 * 3600, copy_result=False, stale=7 * 24 * 3600)
def tv_seasons(tmdb_id: int) -> tuple[Season, ...]:
    """A show's numbered seasons from TMDB (cached 12 h)."""
    data = http.get_json(f"{config.TMDB_API_BASE}/tv/{int(tmdb_id)}",
                         params={"api_key": config.TMDB_API_KEY}, timeout=10) or {}
    out = []
    for s in data.get("seasons") or []:
        number = _int(s.get("season_number"))
        if not number:
            continue
        try:
            premiere = date.fromisoformat(s["air_date"]) if s.get("air_date") else None
        except ValueError:
            premiere = None
        out.append(Season(number, premiere, int(s.get("episode_count") or 0)))
    return tuple(sorted(out, key=lambda s: s.number))


def current_season(seasons, start: date | None, shift: int = 0) -> int | None:
    """The season your calendar row tracks: the latest one premiering on or
    before the row's Start date (+ a week of slack)."""
    if not seasons:
        return None
    if start is None:
        return seasons[-1].number
    dated = [s for s in seasons if s.premiere and s.premiere + timedelta(days=shift) <= start + timedelta(days=7)]
    return (dated[-1] if dated else seasons[0]).number


def with_seasons(matches: list[Match]) -> list[Match]:
    """Fill ``seasons``/``current_season`` for TV results (network, cached)."""
    from concurrent.futures import ThreadPoolExecutor

    tv = [m for m in matches if m.kind in ("tv", "anime") and m.tmdb_id]

    def load(m: Match):
        try:
            m.seasons = list(tv_seasons(m.tmdb_id))
            m.current_season = current_season(m.seasons, m.start, m.shift)
        except Exception as exc:
            log.warning("Seasons for %s unavailable: %s", m.name, exc)

    if tv:
        with ThreadPoolExecutor(max_workers=min(8, len(tv))) as pool:
            list(pool.map(load, tv))
    return matches


def make_focus(match: Match, season: int | None) -> dict:
    """The ``calendar-focus`` store value for a pick (season None = the title itself)."""
    when = match.start
    if season:
        s = next((x for x in match.seasons if x.number == season), None)
        if s and s.premiere:
            when = s.premiere + timedelta(days=match.shift)
    when = when or date.today()
    return {
        "name": match.name, "kind": match.kind, "tmdb_id": match.tmdb_id, "shift": match.shift,
        "show_id": match.show_id or match.name,
        "season": season, "is_current": (not season) or season == match.current_season,
        "seasons": [[s.number, s.premiere.isoformat() if s.premiere else None] for s in match.seasons],
        "current_season": match.current_season,
        "month": f"{when.year:04d}-{when.month:02d}",
    }


def inject_focus_season(tv_dict_by_day: dict, focus: dict | None, fetch=None) -> bool:
    """Show a non-current season of the focused show on the calendar, in place
    of the season its row tracks. Returns whether it did."""
    if not focus or not focus.get("season") or focus.get("is_current") or not focus.get("tmdb_id"):
        return False
    if fetch is None:
        from .schedule import fetch_tmdb_season_episodes as fetch
    episodes = fetch(int(focus["tmdb_id"]), int(focus["season"]))
    if not episodes:
        return False
    df = pd.DataFrame(episodes)
    df["Air Date Temp"] = pd.to_datetime(df["Air Date"], errors="coerce") + timedelta(days=int(focus.get("shift") or 0))
    df = df.dropna(subset=["Air Date Temp"])
    if df.empty:
        return False
    df["TMDB ID"] = int(focus["tmdb_id"])
    df[SHOW_ID_COLUMN] = focus.get("show_id") or focus["name"]
    df["isAnime"] = "anime" if focus.get("kind") == "anime" else "not anime"
    df["Weekday"] = df["Air Date Temp"].dt.day_name()
    df["Air Date"] = df["Air Date Temp"].dt.strftime("%d/%m/%Y")
    name = focus["name"]
    for shows in tv_dict_by_day.values():
        shows.pop(name, None)
    for weekday, group in df.groupby("Weekday"):
        clean = group.drop(columns=["Air Date Temp", "Weekday"]).copy()
        clean["Day"] = weekday
        tv_dict_by_day.setdefault(weekday, {})[name] = clean
    return True
