"""🍿 Watch Planner: what's worth watching next, and when it's ready.

Three lists, all built from data the app already has:

* **Stacking to binge** (TV shows you labelled): the current season's
  progress, how much is waiting and how long it takes, and whether the
  season has finished airing ("ready to binge") or when its finale airs.
* **Need to watch** (movies you labelled): where it's at, as in streaming on
  your services, out on digital, in cinemas, or still to come, plus runtime.
* **Catch up before it returns** (automatic): shows you follow that come back
  with a new season within ``CATCH_UP_DAYS`` while you still have episodes of
  the previous one to watch, with the pace needed to be ready in time.

The functions here are pure: episodes, providers and release dates come in as
arguments (the callback passes the cached TMDB lookups), so tests need no
network.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any, Callable, Iterable

from .progress import _episode_date, parse_watched_dates

#: How far ahead "Catch up before it returns" looks for a premiere.
CATCH_UP_DAYS = 60
#: Minutes per episode when TMDB has no runtime at all.
DEFAULT_RUNTIME = 45


def _season_of(ep: dict) -> int:
    try:
        return int(ep.get("Inferred Season", ep.get("Season")) or 0)
    except (TypeError, ValueError):
        return 0


def _ticked(air: date, watched: set[str]) -> bool:
    """A tick sits on the calendar day, which is air + 1 for non-anime: accept
    a tick on air-1 / air / air+1 (episodes are days apart, so no cross-talk)."""
    return any((air + timedelta(days=o)).strftime("%d/%m/%Y") in watched for o in (-1, 0, 1))


def _runtimes(episodes: list[dict]) -> int:
    known = [int(e["Runtime"]) for e in episodes if isinstance(e.get("Runtime"), (int, float)) and e["Runtime"]]
    return int(median(known)) if known else DEFAULT_RUNTIME


def _minutes(eps: Iterable[dict], fallback: int) -> int:
    total = 0
    for e in eps:
        rt = e.get("Runtime")
        total += int(rt) if isinstance(rt, (int, float)) and rt else fallback
    return total


def duration_text(minutes: int) -> str:
    h, m = divmod(max(0, int(minutes)), 60)
    if h and m:
        return f"{h} h {m:02d} m"
    return f"{h} h" if h else f"{m} m"


def _shift(is_anime: bool) -> timedelta:
    """Calendar day = TMDB air date + 1 for non-anime (see excel/service.py)."""
    return timedelta(days=0 if is_anime else 1)


@dataclass(frozen=True)
class BingeStatus:
    show_id: str
    name: str
    tmdb_id: int | None
    season: int
    total: int              # episodes in the season (TMDB)
    aired: int
    watched: int
    waiting: int            # aired, not watched yet: what you could binge now
    left: int               # not watched yet, aired or not
    minutes_left: int       # runtime of everything not watched yet
    ready: bool             # the whole season has aired
    finale: date | None     # calendar day of the last episode (None = not dated yet)
    next_episode: date | None
    premiere: date | None   # set when the season hasn't started yet
    on_disk: int | None = None   # episodes of the season in your 💾 folders (None = tracker off)

    @property
    def done(self) -> bool:
        return self.ready and self.left == 0

    @property
    def binge_ready(self) -> bool:
        """🍿 The whole season has aired and (with the 💾 tracker on) every
        episode is downloaded."""
        return self.ready and (self.on_disk is None or self.on_disk >= self.total)

    @property
    def key(self) -> str:
        return f"{self.show_id}|{self.season}"


def binge_status(show_id: str, name: str, tmdb_id: int | None, episodes: list[dict],
                 watched_raw: Any, is_anime: bool, today: date) -> BingeStatus | None:
    """Progress through the current season (the newest one that has started,
    else the next one coming)."""
    by_season: dict[int, list[tuple[date | None, dict]]] = {}
    for ep in episodes or []:
        s = _season_of(ep)
        if s > 0:
            by_season.setdefault(s, []).append((_episode_date(ep), ep))
    if not by_season:
        return None
    started = [s for s, eps in by_season.items() if any(d and d <= today for d, _ in eps)]
    dated = [s for s, eps in by_season.items() if any(d for d, _ in eps)]
    if started:
        season = max(started)
    elif dated:
        season = min(dated)
    else:
        return None
    eps = by_season[season]
    watched = parse_watched_dates(watched_raw)
    fallback = _runtimes([e for _, e in eps] or [e for es in by_season.values() for _, e in es])
    aired = [(d, e) for d, e in eps if d and d <= today]
    seen = [(d, e) for d, e in aired if _ticked(d, watched)]
    unwatched = [e for d, e in eps if not (d and d <= today and _ticked(d, watched))]
    shift = _shift(is_anime)
    all_dated = all(d for d, _ in eps)
    finale = (max(d for d, _ in eps) + shift) if all_dated and eps else None
    future = sorted(d for d, _ in eps if d and d > today)
    season_dates = [d for d, _ in eps if d]
    return BingeStatus(
        show_id=show_id, name=name, tmdb_id=tmdb_id, season=season, total=len(eps),
        aired=len(aired), watched=len(seen), waiting=len(aired) - len(seen),
        left=len(unwatched), minutes_left=_minutes(unwatched, fallback),
        ready=bool(eps) and len(aired) == len(eps),
        finale=finale, next_episode=(future[0] + shift) if future else None,
        premiere=None if aired else ((min(season_dates) + shift) if season_dates else None),
    )


def on_disk(episodes: list[dict], season: int, has: Callable[[Any, Any], bool]) -> int:
    """How many episodes of ``season`` (as the app numbers it) ``has(raw
    season, raw episode)`` finds in your downloads."""
    return sum(1 for ep in episodes or [] if _season_of(ep) == season
               and has(ep.get("Season"), ep.get("Episode")))


#: A finished anime season stays as "binge it?" for this many days after it
#: starts; one still airing stays until it ends; one about to start shows
#: this many days ahead.
NEW_SEASON_DAYS = 28
NEW_SEASON_AHEAD_DAYS = 30


@dataclass(frozen=True)
class NewSeason:
    show_id: str
    name: str
    tmdb_id: int | None
    season: int
    started: date           # calendar day of its first episode
    aired: int
    total: int

    @property
    def key(self) -> str:
        return f"{self.show_id}|{self.season}"


def new_season(show_id: str, name: str, tmdb_id: int | None, episodes: list[dict], is_anime: bool,
               today: date, days: int = NEW_SEASON_DAYS) -> NewSeason | None:
    """The season to ask "binge it?" about: the newest one that starts within
    ``NEW_SEASON_AHEAD_DAYS``, is still airing, or started within ``days`` days."""
    shift = _shift(is_anime)
    by_season: dict[int, list[date | None]] = {}
    for ep in episodes or []:
        s = _season_of(ep)
        if s > 0:
            d = _episode_date(ep)
            by_season.setdefault(s, []).append(d + shift if d else None)
    horizon = today + timedelta(days=NEW_SEASON_AHEAD_DAYS)
    near = [s for s, ds in by_season.items() if any(d and d <= horizon for d in ds)]
    if not near:
        return None
    season = max(near)
    dates = by_season[season]
    first = min(d for d in dates if d)
    airing = first <= today and any(d is None or d > today for d in dates)
    if not (first > today or airing or first >= today - timedelta(days=days)):
        return None
    return NewSeason(show_id=show_id, name=name, tmdb_id=tmdb_id, season=season, started=first,
                     aired=sum(1 for d in dates if d and d <= today), total=len(dates))


@dataclass(frozen=True)
class MovieStatus:
    show_id: str
    name: str
    tmdb_id: int | None
    watched: bool
    text: str               # "Streaming on Max", "Out on digital since Jan 6", ...
    tone: str               # good | wait | info | muted
    minutes: int | None
    streaming: tuple[str, ...] = ()


def _fmt(d: date) -> str:
    return f"{d:%b} {d.day}" + ("" if d.year == date.today().year else f", {d.year}")


def _in_days(d: date, today: date) -> str:
    n = (d - today).days
    return "tomorrow" if n == 1 else f"in {n} days"


def movie_status(show_id: str, name: str, tmdb_id: int | None, watched: bool, cinema: date | None,
                 streaming: Iterable[str], releases: dict, minutes: int | None,
                 today: date) -> MovieStatus:
    """Where a movie is at, best news first.

    ``cinema`` is the day on your calendar (your region), ``releases`` the
    :func:`~tv_calendar.api.home_releases.release_dates` dict (US digital /
    physical, the market TMDB covers best), ``streaming`` the subscription
    services carrying it in ``WATCH_REGION``.
    """
    streaming = tuple(streaming)
    digital = (releases or {}).get("digital")
    physical = (releases or {}).get("physical")
    theatrical = cinema or (releases or {}).get("theatrical")
    if watched:
        text, tone = "Watched", "done"
    elif streaming:
        text, tone = "Streaming on " + ", ".join(streaming[:3]), "good"
    elif digital and digital[0] <= today:
        text, tone = f"Out on digital since {_fmt(digital[0])}", "good"
    elif physical and physical[0] <= today:
        text, tone = f"Out on Blu-ray / DVD since {_fmt(physical[0])}", "good"
    elif digital:
        text, tone = f"Digital {_fmt(digital[0])} · {_in_days(digital[0], today)}", "wait"
    elif theatrical and theatrical <= today:
        text, tone = f"In cinemas since {_fmt(theatrical)} · no digital date yet", "info"
    elif theatrical:
        text, tone = f"In cinemas {_fmt(theatrical)} · {_in_days(theatrical, today)}", "wait"
    else:
        text, tone = "No release date yet", "muted"
    return MovieStatus(show_id=show_id, name=name, tmdb_id=tmdb_id, watched=watched,
                       text=text, tone=tone, minutes=minutes, streaming=streaming)


@dataclass(frozen=True)
class CatchUp:
    show_id: str
    name: str
    tmdb_id: int | None
    new_season: int
    premiere: date          # calendar day
    behind: int             # episodes of the previous season still to watch
    minutes: int

    def days_left(self, today: date) -> int:
        return (self.premiere - today).days

    def per_week(self, today: date) -> int:
        weeks = max(1.0, self.days_left(today) / 7)
        return max(1, math.ceil(self.behind / weeks))


def catch_up(show_id: str, name: str, tmdb_id: int | None, episodes: list[dict],
             watched_raw: Any, is_anime: bool, today: date,
             horizon: int = CATCH_UP_DAYS) -> CatchUp | None:
    """A show coming back within ``horizon`` days while episodes of the season
    before are still unwatched. Only for shows you actually tick (at least one
    episode watched), so a show you never started doesn't nag."""
    watched = parse_watched_dates(watched_raw)
    if not watched:
        return None
    by_season: dict[int, list[tuple[date | None, dict]]] = {}
    for ep in episodes or []:
        s = _season_of(ep)
        if s > 0:
            by_season.setdefault(s, []).append((_episode_date(ep), ep))
    shift = _shift(is_anime)
    for season in sorted(by_season):
        eps = by_season[season]
        dates = [d for d, _ in eps if d]
        if not dates or min(dates) <= today:
            continue                              # already started (or undated)
        premiere = min(dates) + shift
        if (premiere - today).days > horizon:
            return None
        before = by_season.get(season - 1) or []
        behind = [e for d, e in before if d and d <= today and not _ticked(d, watched)]
        if not behind:
            return None
        return CatchUp(show_id=show_id, name=name, tmdb_id=tmdb_id, new_season=season,
                       premiere=premiere, behind=len(behind),
                       minutes=_minutes(behind, _runtimes([e for _, e in before])))
    return None


def parse_calendar_date(raw: Any) -> date | None:
    try:
        return datetime.strptime(str(raw).strip(), "%d/%m/%Y").date()
    except (TypeError, ValueError):
        return None


def catch_up_candidates(frame: Any, today: date, horizon: int = CATCH_UP_DAYS) -> list[dict]:
    """TV rows worth checking for "catch up": ones you tick whose calendar
    Start date (the newest season's premiere) is within ``horizon`` days.
    Keeps the panel from loading every show's episodes."""
    out = []
    if frame is None or getattr(frame, "empty", True):
        return out
    for _, row in frame.iterrows():
        if str(row.get("Type", "") or "tv").strip().lower() != "tv":
            continue
        start = parse_calendar_date(row.get("Start date"))
        if not start or not (today < start <= today + timedelta(days=horizon + 1)):
            continue
        if not parse_watched_dates(row.get("Watched")):
            continue
        out.append(row)
    return out


def run_all(fn: Callable, items: list, workers: int = 8) -> list:
    """``fn`` over ``items`` concurrently, order kept (cached TMDB lookups)."""
    if not items:
        return []
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=min(workers, len(items))) as pool:
        return list(pool.map(fn, items))
