"""
Search and filter over the user's *own* library.

The app can already search TMDB to *add* shows; this answers the other question —
"what's in my list, and where am I with it?" — without any network calls. It
reads the ``Shows`` sheet and each row's watch progress straight from disk.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal

import pandas as pd

from ..infra.logging_setup import get_logger
from .identity import row_show_id
from .progress import parse_watched_dates

log = get_logger(__name__)

WatchedFilter = Literal["all", "watched", "unwatched", "in_progress"]
TypeFilter = Literal["all", "tv", "movie"]
AnimeFilter = Literal["all", "anime", "not_anime"]


@dataclass(frozen=True)
class LibraryEntry:
    """One matched library row, with the numbers the UI needs to render it."""

    show_id: str
    name: str
    media_type: str
    is_anime: bool
    network_link: str
    watched_count: int
    last_watched: date | None
    start_date: str
    tmdb_id: int | None

    @property
    def has_history(self) -> bool:
        return self.watched_count > 0


def _parse_date(value: Any) -> date | None:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value).strip(), fmt).date()
        except (TypeError, ValueError):
            continue
    return None


def search_library(
    frame: pd.DataFrame,
    query: str = "",
    media: TypeFilter = "all",
    watched: WatchedFilter = "all",
    sort: str = "name",
    anime: AnimeFilter = "all",
) -> list[LibraryEntry]:
    """Filter and sort the library.

    Media type and anime-ness are independent axes. Anime *is* a TV show, so
    folding it into the type filter made "Anime" and "TV" mutually exclusive and
    left one of them looking empty. They are now separate controls, so you can
    ask for "TV, excluding anime" or "anime only".

    Args:
        frame: the ``Shows`` sheet.
        query: case-insensitive substring match on the show name.
        media: ``all`` / ``tv`` / ``movie``.
        anime: ``all`` / ``anime`` (only) / ``not_anime`` (exclude).
        watched: ``all`` / ``watched`` (any history) / ``unwatched`` (none) /
            ``in_progress`` (has history but the row is still ongoing).
        sort: ``name`` / ``recent`` (last watched) / ``most_watched``.

    Never raises on a malformed row — it is skipped.
    """
    if frame is None or frame.empty:
        return []

    needle = query.strip().lower()
    entries: list[LibraryEntry] = []

    for _, row in frame.iterrows():
        name = str(row.get("Name", "")).strip()
        if not name:
            continue
        if needle and needle not in name.lower():
            continue

        row_type = str(row.get("Type", "") or "tv").strip().lower() or "tv"
        is_anime = str(row.get("Anime", "")).strip().lower() == "anime"

        if media == "tv" and row_type != "tv":
            continue
        if media == "movie" and row_type != "movie":
            continue
        # Legacy value: "anime" used to be a media type. Treat it as the anime
        # axis so older callers/bookmarks keep working.
        if media == "anime":
            if not is_anime:
                continue
        elif anime == "anime" and not is_anime:
            continue
        elif anime == "not_anime" and is_anime:
            continue

        dates = sorted(d for d in (_parse_date(t) for t in parse_watched_dates(row.get("Watched"))) if d)
        watched_count = len(dates)
        last_watched = dates[-1] if dates else None

        if watched == "watched" and watched_count == 0:
            continue
        if watched == "unwatched" and watched_count > 0:
            continue
        if watched == "in_progress":
            end = _parse_date(row.get("End date"))
            still_going = end is None or end >= date.today()
            if not (watched_count > 0 and still_going):
                continue

        tmdb_raw = row.get("TMDB ID")
        try:
            tmdb_id = int(float(tmdb_raw)) if tmdb_raw is not None and not pd.isna(tmdb_raw) else None
        except (TypeError, ValueError):
            tmdb_id = None

        entries.append(LibraryEntry(
            show_id=row_show_id(row) or name,
            name=name,
            media_type=row_type,
            is_anime=is_anime,
            network_link=str(row.get("Link", "") or "").strip(),
            watched_count=watched_count,
            last_watched=last_watched,
            start_date=str(row.get("Start date", "") or "").strip(),
            tmdb_id=tmdb_id,
        ))

    if sort == "recent":
        entries.sort(key=lambda e: (e.last_watched or date.min), reverse=True)
    elif sort == "most_watched":
        entries.sort(key=lambda e: e.watched_count, reverse=True)
    else:
        entries.sort(key=lambda e: e.name.lower())

    return entries
