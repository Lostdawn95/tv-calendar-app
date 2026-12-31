from __future__ import annotations

"""What you actually watch, broken down by genre, decade and network.

Not what the sheet's ``Type``/``Anime`` columns already summarise (that's
``domain.stats``) — this answers "what kinds of things", using TMDB's own
genre tags, each show's first-air decade, and (for TV) its network. All three
come from :func:`~tv_calendar.api.tmdb.get_media_profile`, one cached call per
title, fetched concurrently by the caller before this module ever runs — this
module itself does no I/O, so it's cheap to test and cheap to recompute.

A show can carry several genres ("Drama", "Sci-Fi & Fantasy"), so genre counts
sum to more than the title count — percentages here are "share of genre
tags", not "share of titles", and are labelled that way in the UI.
"""

from collections import Counter
from dataclasses import dataclass
from typing import Iterable, Protocol


class HasProfile(Protocol):
    """The subset of MediaProfile this module actually reads."""
    genres: tuple[str, ...]
    network: str | None
    first_year: int | None


@dataclass(frozen=True)
class BreakdownEntry:
    label: str
    count: int
    share: float   # 0.0-1.0, of the relevant total


@dataclass
class MediaBreakdown:
    """Top entries for each dimension, sorted by count, plus how many titles
    contributed at all (some may have no profile, e.g. an offline lookup)."""

    genres: list[BreakdownEntry]
    decades: list[BreakdownEntry]
    networks: list[BreakdownEntry]
    titles_covered: int
    titles_total: int

    @property
    def coverage_note(self) -> str | None:
        """A caveat for the UI when some titles couldn't be profiled —
        never silently present a partial picture as the whole library."""
        missing = self.titles_total - self.titles_covered
        if missing <= 0:
            return None
        return f"{missing} title{'s' if missing != 1 else ''} missing genre data"


def _decade_label(year: int | None) -> str | None:
    if year is None or year < 1900:
        return None
    return f"{(year // 10) * 10}s"


def _top(counter: Counter[str], total_for_share: int, limit: int) -> list[BreakdownEntry]:
    if not counter or total_for_share <= 0:
        return []
    return [
        BreakdownEntry(label=label, count=count, share=count / total_for_share)
        for label, count in counter.most_common(limit)
    ]


def compute_breakdown(profiles: Iterable[HasProfile | None], titles_total: int,
                      limit: int = 6) -> MediaBreakdown:
    """Aggregate a batch of profiles into top genres/decades/networks.

    ``profiles`` may contain ``None`` for titles whose lookup failed or was
    never attempted — they're counted in ``titles_total`` but excluded from
    every breakdown, which is what makes :attr:`MediaBreakdown.coverage_note`
    meaningful rather than just noise.
    """
    genre_counts: Counter[str] = Counter()
    decade_counts: Counter[str] = Counter()
    network_counts: Counter[str] = Counter()
    covered = 0

    for profile in profiles:
        if profile is None:
            continue
        covered += 1

        for genre in getattr(profile, "genres", ()) or ():
            genre_counts[genre] += 1

        decade = _decade_label(getattr(profile, "first_year", None))
        if decade:
            decade_counts[decade] += 1

        network = getattr(profile, "network", None)
        if network:
            network_counts[str(network).strip()] += 1

    return MediaBreakdown(
        genres=_top(genre_counts, sum(genre_counts.values()), limit),
        decades=_top(decade_counts, sum(decade_counts.values()), limit),
        networks=_top(network_counts, sum(network_counts.values()), limit),
        titles_covered=covered,
        titles_total=titles_total,
    )
