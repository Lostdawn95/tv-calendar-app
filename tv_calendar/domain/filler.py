"""🍥 Filler Guide: every episode of an anime as one square in a grid.

The filler data (animefillerlist.com) numbers episodes from 1 across the whole
series. TMDB lists them per season, so its episodes are put in order (season,
then episode; specials left out) and counted from 1 to line the two up. TMDB
also supplies the episodes that haven't aired yet (grey squares) and the air
dates that your watched ticks are matched against.

Your place in the show is the furthest episode you've ticked: everything up to
it counts as seen, because a tick on episode 172 means the earlier ones are
behind you even if they were watched before you started tracking.

Pure functions: the episode lists come in as arguments.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable, Sequence

from ..api.animefillerlist import ANIME_CANON, CANON, FILLER, MIXED, FillerEpisode
from .planner import DEFAULT_RUNTIME, _runtimes, _ticked, duration_text
from .progress import _episode_date

UPCOMING = "upcoming"   # TMDB has it, it hasn't aired yet
UNKNOWN = "unknown"     # aired, but the filler list doesn't cover it (yet)

#: Display order and labels, for the legend and the counts.
KIND_LABELS = {
    CANON: "Canon",
    ANIME_CANON: "Anime canon",
    MIXED: "Mixed",
    FILLER: "Filler",
    UNKNOWN: "Not listed yet",
    UPCOMING: "Not aired",
}
#: Columns per grid row: 25 keeps one-, two- and three-digit runs aligned.
ROW = 25


@dataclass(frozen=True)
class Cell:
    number: int
    kind: str
    title: str = ""
    aired: date | None = None
    season: int | None = None
    episode: int | None = None
    seen: bool = False

    @property
    def tooltip(self) -> str:
        parts = [f"Ep {self.number}"]
        if self.season is not None:
            parts.append(f"S{self.season}E{self.episode}")
        parts.append(KIND_LABELS.get(self.kind, self.kind))
        text = " · ".join(parts)
        if self.title:
            text += f"\n{self.title}"
        if self.aired:
            text += f"\n{self.aired:%a, %b %d, %Y}"
        if self.seen:
            text += "\n✓ watched"
        return text


@dataclass(frozen=True)
class FillerGuide:
    show_id: str
    name: str
    slug: str
    cells: tuple[Cell, ...]
    at: int                         # furthest watched episode (0 = not started)
    runtime: int                    # usual minutes per episode
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def listed(self) -> int:
        """Episodes the filler list covers."""
        return sum(self.counts.get(k, 0) for k in (CANON, ANIME_CANON, MIXED, FILLER))

    @property
    def filler_share(self) -> float:
        return self.counts.get(FILLER, 0) / self.listed if self.listed else 0.0

    @property
    def ahead(self) -> list[Cell]:
        """Aired episodes after your place."""
        return [c for c in self.cells if c.number > self.at and c.kind not in (UPCOMING,)]

    @property
    def filler_ahead(self) -> list[int]:
        return [c.number for c in self.ahead if c.kind == FILLER]

    @property
    def next_story(self) -> Cell | None:
        """The next episode that isn't pure filler."""
        return next((c for c in self.ahead if c.kind != FILLER), None)

    @property
    def minutes_saved(self) -> int:
        return len(self.filler_ahead) * self.runtime

    def summary(self) -> str:
        if not self.listed:
            return "No filler data yet"
        share = round(self.filler_share * 100)
        return f"{share}% filler" if share else "No filler"


def ranges(numbers: Iterable[int]) -> str:
    """[29, 66, 68, 123, 124, 125] -> "29, 66, 68, 123-125"."""
    nums = sorted(set(int(n) for n in numbers))
    out: list[str] = []
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else f"{nums[i]}-{nums[j]}")
        i = j + 1
    return ", ".join(out)


def _int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _ordered(tmdb_episodes: Sequence[dict]) -> list[dict]:
    """TMDB episodes in broadcast order, specials (season 0) left out."""
    def key(ep):
        try:
            return int(ep.get("Season") or 0), int(ep.get("Episode") or 0)
        except (TypeError, ValueError):
            return 0, 0
    return sorted((e for e in tmdb_episodes if key(e)[0] > 0), key=key)


def build_guide(show_id: str, name: str, slug: str,
                filler: Sequence[FillerEpisode], tmdb_episodes: Sequence[dict],
                watched: set[str], is_anime: bool, today: date) -> FillerGuide:
    tmdb = _ordered(tmdb_episodes)
    listed = {f.number: f for f in filler}
    shift = timedelta(days=0 if is_anime else 1)

    at = 0
    for n, ep in enumerate(tmdb, 1):
        aired = _episode_date(ep)
        if aired and _ticked(aired + shift, watched):
            at = n

    total = max(len(tmdb), max(listed, default=0))
    cells: list[Cell] = []
    for n in range(1, total + 1):
        ep = tmdb[n - 1] if n <= len(tmdb) else None
        aired = _episode_date(ep) if ep else None
        f = listed.get(n)
        if f is not None:
            kind, title = f.kind, f.title
            if aired is None and f.aired:
                try:
                    aired = date.fromisoformat(f.aired)
                except ValueError:
                    pass
        elif aired is None or aired > today:
            kind, title = UPCOMING, ""
        else:
            kind, title = UNKNOWN, ""
        if ep is not None and not title:
            title = str(ep.get("Title") or "")
        cells.append(Cell(
            number=n, kind=kind, title=title, aired=aired,
            # The season/episode the calendar shows (its split of long TMDB seasons).
            season=_int(ep.get("Inferred Season", ep.get("Season"))) if ep else None,
            episode=_int(ep.get("Inferred Episode", ep.get("Episode"))) if ep else None,
            seen=n <= at,
        ))

    counts: dict[str, int] = {}
    for c in cells:
        counts[c.kind] = counts.get(c.kind, 0) + 1
    runtime = _runtimes(tmdb) if tmdb else DEFAULT_RUNTIME
    return FillerGuide(show_id=show_id, name=name, slug=slug, cells=tuple(cells),
                       at=at, runtime=runtime, counts=counts)


def rows(cells: Sequence[Cell], width: int = ROW) -> list[list[Cell]]:
    return [list(cells[i:i + width]) for i in range(0, len(cells), width)]


__all__ = ["Cell", "FillerGuide", "build_guide", "ranges", "rows", "duration_text",
           "KIND_LABELS", "UPCOMING", "UNKNOWN", "CANON", "ANIME_CANON", "MIXED", "FILLER"]
