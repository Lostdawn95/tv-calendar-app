"""
Up Next (backlog) and watch-activity heatmap.

Two views built from data the app already holds:

* **Up Next** — episodes that have *already aired but aren't watched*. The
  existing "My Upcoming Releases" panel is forward-looking (what's coming); this
  is the complement (what you can watch right now).

* **Heatmap** — a GitHub-style calendar of watch activity over the last year,
  plus a genre-typed variant that breaks the same activity down by TMDB genre.

Both are pure functions over the workbook; the only network use is the cached
genre lookup, and even that is optional.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Callable, Iterable

from ..infra.logging_setup import get_logger
from .identity import row_show_id
from .progress import _episode_date, parse_watched_dates

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Up Next (backlog)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class NextUp:
    """The next unwatched, already-aired episode of a show."""

    show_id: str
    name: str
    season: int
    episode: int
    air_date: date
    behind_by: int          # how many aired-unwatched episodes remain
    link: str
    tmdb_id: int | None
    is_anime: bool = False

    @property
    def label(self) -> str:
        return f"S{self.season:02d}E{self.episode:02d}"

    @property
    def days_ago(self) -> int:
        return (date.today() - self.air_date).days

    @property
    def calendar_date(self) -> date:
        """The date this episode appears on in the calendar.

        Non-anime air dates are shifted +1 day when written to the workbook, so
        this is the cell you actually tick. Showing the raw TMDB date here made
        the panel look wrong ("aired 28 Jul" next to a checkbox you clicked on
        29 Jul), so the UI displays this instead.
        """
        return self.air_date + timedelta(days=0 if self.is_anime else 1)


def resolve_since(today: date, since: date | str | None = None) -> date | None:
    """Work out the backlog cutoff.

    Precedence: an explicit ``since`` argument, then ``UP_NEXT_SINCE`` from
    settings (``dd/mm/YYYY``), then a rolling ``UP_NEXT_MAX_AGE_DAYS`` window.
    Returns None when every cutoff is disabled, meaning "consider all history".
    """
    from .. import config

    if isinstance(since, date):
        return since
    raw = since if since is not None else getattr(config, "UP_NEXT_SINCE", "")
    if raw:
        for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(str(raw).strip(), fmt).date()
            except ValueError:
                continue
        log.warning("UP_NEXT_SINCE %r is not a valid date; ignoring.", raw)

    max_age = int(getattr(config, "UP_NEXT_MAX_AGE_DAYS", 0) or 0)
    if max_age > 0:
        return today - timedelta(days=max_age)
    return None


def compute_up_next(
    frame: Any,
    episodes_for: Callable[[int], list[dict]],
    today: date | None = None,
    limit: int = 50,
    since: date | str | None = None,
) -> list[NextUp]:
    """Backlog across the library: the oldest unwatched aired episode per show.

    Args:
        frame: the ``Shows`` sheet.
        episodes_for: ``tmdb_id -> [episode dict]`` (pass the cached
            ``get_show_episode_details`` so this stays free after first fetch).
        today: reference date.
        limit: max shows to resolve (keeps a huge library responsive).
        since: ignore episodes that aired before this date. Defaults to
            ``UP_NEXT_SINCE`` / ``UP_NEXT_MAX_AGE_DAYS`` from settings.

    Without a cutoff, a show abandoned years ago reports every episode since as
    "behind", which is noise rather than a to-watch list.

    Sorted by how far behind you are (most-behind first), then oldest air date.
    """
    if frame is None or getattr(frame, "empty", True):
        return []
    today = today or date.today()
    cutoff = resolve_since(today, since)

    results: list[NextUp] = []
    processed = 0

    for _, row in frame.iterrows():
        if str(row.get("Type", "") or "tv").strip().lower() == "movie":
            continue
        tmdb_raw = row.get("TMDB ID")
        try:
            import pandas as pd
            if tmdb_raw is None or pd.isna(tmdb_raw):
                continue
            tmdb_id = int(float(tmdb_raw))
        except (TypeError, ValueError):
            continue

        if processed >= limit:
            break
        processed += 1

        watched = parse_watched_dates(row.get("Watched"))
        try:
            episodes = episodes_for(tmdb_id) or []
        except Exception as exc:
            log.warning("Up Next: could not load episodes for %s: %s", tmdb_id, exc)
            continue

        # Aired-but-unwatched episodes, oldest first.
        #
        # A "watched" tick is stored under the *calendar cell* date, which for
        # non-anime is TMDB air date + 1 day (see the shift rule in
        # excel/service.py and domain/schedule.py). Matching exact strings
        # therefore missed every ticked non-anime episode. We accept a tick on
        # any of {air - 1, air, air + 1} as covering that episode; weekly shows
        # are >= 7 days apart so this cannot cross-count.
        backlog = []
        for episode in episodes:
            air = _episode_date(episode)
            if air is None or air > today:
                continue
            if cutoff and air < cutoff:
                continue  # older than the backlog window
            candidates = {
                (air + timedelta(days=offset)).strftime("%d/%m/%Y")
                for offset in (-1, 0, 1)
            }
            if candidates & watched:
                continue
            backlog.append((air, episode))

        if not backlog:
            continue
        backlog.sort(key=lambda item: item[0])
        air_date, episode = backlog[0]

        results.append(NextUp(
            show_id=row_show_id(row) or str(row.get("Name", "")).strip(),
            name=str(row.get("Name", "")).strip(),
            season=int(episode.get("Inferred Season", episode.get("Season", 1)) or 1),
            episode=int(episode.get("Inferred Episode", episode.get("Episode", 1)) or 1),
            air_date=air_date,
            behind_by=len(backlog),
            link=str(row.get("Link", "") or "").strip(),
            tmdb_id=tmdb_id,
            is_anime=str(row.get("Anime", "")).strip().lower() == "anime",
        ))

    results.sort(key=lambda n: (-n.behind_by, n.air_date))
    return results


# ---------------------------------------------------------------------------
# Heatmap
# ---------------------------------------------------------------------------
@dataclass
class Heatmap:
    """Daily watch counts over a window, ready to render as a calendar grid."""

    counts: dict[date, int] = field(default_factory=dict)
    start: date | None = None
    end: date | None = None
    total: int = 0
    max_in_day: int = 0
    #: genre -> total watched in window (only populated for the typed variant)
    by_genre: dict[str, int] = field(default_factory=dict)
    #: (date, genre) -> count, for the typed heatmap's per-day dominant genre
    genre_by_day: dict[date, dict[str, int]] = field(default_factory=dict)

    def count(self, day: date) -> int:
        return self.counts.get(day, 0)

    def dominant_genre(self, day: date) -> str | None:
        genres = self.genre_by_day.get(day)
        if not genres:
            return None
        return max(genres.items(), key=lambda kv: kv[1])[0]


def _iter_watched(frame: Any) -> Iterable[tuple[str, int | None, date]]:
    """Yield (show_name, tmdb_id, watched_date) for every watched entry."""
    import pandas as pd

    if frame is None or getattr(frame, "empty", True):
        return
    for _, row in frame.iterrows():
        name = str(row.get("Name", "")).strip()
        tmdb_raw = row.get("TMDB ID")
        try:
            tmdb_id = int(float(tmdb_raw)) if tmdb_raw is not None and not pd.isna(tmdb_raw) else None
        except (TypeError, ValueError):
            tmdb_id = None
        for token in parse_watched_dates(row.get("Watched")):
            try:
                watched_date = datetime.strptime(token, "%d/%m/%Y").date()
            except ValueError:
                continue
            yield name, tmdb_id, watched_date


def compute_heatmap(frame: Any, days: int = 365, today: date | None = None) -> Heatmap:
    """Daily watch counts over the trailing ``days`` window."""
    today = today or date.today()
    start = today - timedelta(days=days - 1)
    counts: Counter[date] = Counter()

    for _name, _tmdb, watched_date in _iter_watched(frame):
        if start <= watched_date <= today:
            counts[watched_date] += 1

    heatmap = Heatmap(counts=dict(counts), start=start, end=today)
    heatmap.total = sum(counts.values())
    heatmap.max_in_day = max(counts.values(), default=0)
    return heatmap


def compute_genre_heatmap(
    frame: Any,
    genres_for: Callable[[int, str], Iterable[str]],
    days: int = 365,
    today: date | None = None,
) -> Heatmap:
    """Like :func:`compute_heatmap`, but attributes each watch to TMDB genres.

    ``genres_for`` is ``(tmdb_id, media_type) -> [genre names]`` (pass the cached
    ``get_media_genres``). A show with several genres contributes to each; the
    per-day dominant genre drives the typed heatmap's colour.
    """
    today = today or date.today()
    start = today - timedelta(days=days - 1)

    counts: Counter[date] = Counter()
    by_genre: Counter[str] = Counter()
    genre_by_day: dict[date, Counter[str]] = defaultdict(Counter)
    genre_cache: dict[int, tuple[str, ...]] = {}

    for _name, tmdb_id, watched_date in _iter_watched(frame):
        if not (start <= watched_date <= today):
            continue
        counts[watched_date] += 1

        genres: tuple[str, ...] = ()
        if tmdb_id is not None:
            if tmdb_id not in genre_cache:
                try:
                    genre_cache[tmdb_id] = tuple(genres_for(tmdb_id, "tv") or ())
                except Exception:
                    genre_cache[tmdb_id] = ()
            genres = genre_cache[tmdb_id]

        if not genres:
            genres = ("Other",)
        for genre in genres:
            by_genre[genre] += 1
            genre_by_day[watched_date][genre] += 1

    heatmap = Heatmap(
        counts=dict(counts), start=start, end=today,
        by_genre=dict(by_genre),
        genre_by_day={day: dict(counter) for day, counter in genre_by_day.items()},
    )
    heatmap.total = sum(counts.values())
    heatmap.max_in_day = max(counts.values(), default=0)
    return heatmap
