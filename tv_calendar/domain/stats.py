"""
Library statistics, computed entirely from data already on disk.

Everything here reads the ``Shows`` sheet and the ``Watched`` column — no
network calls, no new state, no writes. Cheap enough to recompute on every open
of the stats panel.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

from ..infra.logging_setup import get_logger
from .identity import find_duplicate_tmdb_rows
from .progress import parse_watched_dates

log = get_logger(__name__)

#: Fallback minutes per episode / film, used only when no real TMDB runtime is
#: available for a show. The stats layer prefers actual per-show averages (see
#: :func:`average_runtimes`) and falls back to these, recording which applied so
#: the UI can label the total as measured or estimated.
ASSUMED_EPISODE_MINUTES = 42
ASSUMED_MOVIE_MINUTES = 115


def average_runtimes(day_maps_or_episodes: Any) -> dict[str, float]:
    """Mean TMDB runtime (minutes) per show, from already-fetched episode data.

    Accepts either the per-day TV map (``{weekday: {show_name: DataFrame}}``) or
    a plain ``{show_name: [episode dict, ...]}`` mapping. Reads the ``Runtime``
    field captured from TMDB; shows with no runtime data are simply absent from
    the result, so callers transparently fall back to the flat estimate.

    Pure and cheap: reads only data the app already holds — no network calls.
    """
    runtimes: dict[str, list[float]] = {}

    def _add(name: str, value: Any) -> None:
        try:
            minutes = float(value)
        except (TypeError, ValueError):
            return
        if minutes > 0:
            runtimes.setdefault(str(name).strip(), []).append(minutes)

    if isinstance(day_maps_or_episodes, dict):
        for key, value in day_maps_or_episodes.items():
            # per-day TV map: {weekday: {show_name: DataFrame}}
            if isinstance(value, dict):
                for show_name, frame in value.items():
                    columns = getattr(frame, "columns", [])
                    if hasattr(frame, "get") and "Runtime" in list(columns):
                        for runtime in frame["Runtime"].tolist():
                            _add(show_name, runtime)
            # plain map: {show_name: [episode dict, ...]}
            elif isinstance(value, list):
                for episode in value:
                    if isinstance(episode, dict):
                        _add(key, episode.get("Runtime"))

    return {
        name: sum(values) / len(values)
        for name, values in runtimes.items()
        if values
    }


@dataclass
class LibraryStats:
    """Everything the stats panel shows."""

    total_titles: int = 0
    tv_titles: int = 0
    movie_titles: int = 0
    anime_titles: int = 0

    total_watched: int = 0
    watched_this_year: int = 0
    watched_this_month: int = 0
    watched_last_7_days: int = 0

    estimated_minutes: int = 0
    #: True when at least one show contributed a real TMDB runtime, so the UI
    #: can say "watch time" rather than "estimated".
    runtime_is_measured: bool = False
    matched_runtime_shows: int = 0
    busiest_day: tuple[str, int] | None = None
    longest_streak: int = 0
    current_streak: int = 0
    first_watch: date | None = None
    last_watch: date | None = None

    per_weekday: dict[str, int] = field(default_factory=dict)
    per_month: list[tuple[str, int]] = field(default_factory=list)
    top_shows: list[tuple[str, int]] = field(default_factory=list)
    never_watched: list[str] = field(default_factory=list)
    duplicates: list[dict[str, Any]] = field(default_factory=list)

    @property
    def estimated_hours(self) -> float:
        return round(self.estimated_minutes / 60.0, 1)

    @property
    def estimated_days(self) -> float:
        return round(self.estimated_minutes / 1440.0, 1)


def _parse(token: str) -> date | None:
    try:
        return datetime.strptime(token, "%d/%m/%Y").date()
    except (TypeError, ValueError):
        return None


def _streaks(days: set[date], today: date) -> tuple[int, int]:
    """(longest run of consecutive watch-days, run ending today/yesterday)."""
    if not days:
        return 0, 0

    ordered = sorted(days)
    longest = run = 1
    for previous, current in zip(ordered, ordered[1:]):
        run = run + 1 if (current - previous).days == 1 else 1
        longest = max(longest, run)

    current_streak = 0
    cursor = today if today in days else today - timedelta(days=1)
    while cursor in days:
        current_streak += 1
        cursor -= timedelta(days=1)

    return longest, current_streak


def compute_stats(
    frame: pd.DataFrame,
    today: date | None = None,
    runtimes: dict[str, float] | None = None,
) -> LibraryStats:
    """Summarise the library. Returns empty stats for an empty workbook.

    ``runtimes`` optionally maps show name -> average episode minutes (from
    :func:`average_runtimes`). Where a show is present, its real average is
    used; otherwise the flat per-episode/movie estimate applies. The result
    records whether any real runtime contributed, so the UI can label the total
    honestly.
    """
    runtimes = runtimes or {}
    stats = LibraryStats()
    if frame is None or frame.empty:
        return stats

    today = today or date.today()
    stats.total_titles = len(frame)

    types = frame.get("Type", pd.Series(dtype=str)).astype(str).str.strip().str.lower()
    stats.tv_titles = int((types == "tv").sum())
    stats.movie_titles = int((types == "movie").sum())
    anime = frame.get("Anime", pd.Series(dtype=str)).astype(str).str.strip().str.lower()
    stats.anime_titles = int((anime == "anime").sum())

    all_days: set[date] = set()
    weekday_counter: Counter[str] = Counter()
    month_counter: Counter[str] = Counter()
    per_show: list[tuple[str, int]] = []
    minutes = 0

    for _, row in frame.iterrows():
        name = str(row.get("Name", "")).strip()
        is_movie = str(row.get("Type", "")).strip().lower() == "movie"
        dates = [d for d in (_parse(t) for t in parse_watched_dates(row.get("Watched"))) if d]

        if not dates:
            if name:
                stats.never_watched.append(name)
            continue

        per_show.append((name, len(dates)))
        real_avg = runtimes.get(name)
        if real_avg and real_avg > 0:
            minutes += int(len(dates) * real_avg)
            stats.runtime_is_measured = True
            stats.matched_runtime_shows += 1
        else:
            minutes += len(dates) * (ASSUMED_MOVIE_MINUTES if is_movie else ASSUMED_EPISODE_MINUTES)

        for day in dates:
            stats.total_watched += 1
            all_days.add(day)
            weekday_counter[day.strftime("%A")] += 1
            month_counter[day.strftime("%Y-%m")] += 1
            if day.year == today.year:
                stats.watched_this_year += 1
                if day.month == today.month:
                    stats.watched_this_month += 1
            if 0 <= (today - day).days < 7:
                stats.watched_last_7_days += 1

    stats.estimated_minutes = minutes
    stats.per_weekday = dict(weekday_counter)
    stats.busiest_day = weekday_counter.most_common(1)[0] if weekday_counter else None
    stats.top_shows = sorted(per_show, key=lambda item: -item[1])[:5]
    stats.per_month = sorted(month_counter.items())[-12:]
    stats.never_watched = sorted(stats.never_watched)[:20]

    if all_days:
        stats.first_watch = min(all_days)
        stats.last_watch = max(all_days)
        stats.longest_streak, stats.current_streak = _streaks(all_days, today)

    stats.duplicates = find_duplicate_tmdb_rows(frame)
    return stats
