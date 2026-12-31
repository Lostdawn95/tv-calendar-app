from __future__ import annotations

"""Is this title already on the watchlist?

Used to mark search results and the Upcoming TV Shows widget, so it's obvious
at a glance what you've already added and what would be new — without having to
remember, or add something twice and find out afterwards.

Matching is deliberately two-tier:

1. **TMDB id** — exact and unambiguous. Preferred whenever both sides have one.
2. **Normalised name** — a fallback for the many sources that carry no id at
   all (the MAL scrape in the TV widget, IGDB games). Punctuation, articles,
   year suffixes and case are stripped so "Marvel's Daredevil: Born Again" and
   "Marvel s Daredevil Born Again" agree.

Name matching can produce a false positive on two genuinely different shows
with the same title, which is why the id is used first when available. The
consequence of a wrong match here is a misleading tick, never lost data.

Pure logic — no I/O. Callers pass the frame in.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from ..infra.logging_setup import get_logger

log = get_logger(__name__)

#: Leading articles are dropped so "The Bear" matches "Bear".
_ARTICLES = ("the ", "a ", "an ")


def normalise(name: str) -> str:
    """Fold a title down to something comparable across sources."""
    if not name:
        return ""
    text = unicodedata.normalize("NFKD", str(name))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().strip()

    # Trailing year, as TMDB and IGDB both like to append: "Dune (2021)"
    text = re.sub(r"\s*\(\d{4}\)\s*$", "", text)
    # Common suffixes bolted on by the scrapers
    text = re.sub(r"\s+new!?$", "", text)

    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    for article in _ARTICLES:
        if text.startswith(article):
            text = text[len(article):]
            break
    return re.sub(r"\s+", " ", text).strip()


def _keep_article(name: str) -> str:
    """:func:`normalise` without dropping a leading article."""
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"\s*\(\d{4}\)\s*$", "", text)
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def same_start(title: str, name: str) -> str:
    """'same' when ``title`` is ``name``, 'longer' when it's ``name`` plus more
    words ("Sakamoto Days Season 2"), else 'other' — articles included."""
    a, b = _keep_article(title), _keep_article(name)
    if a == b:
        return "same"
    return "longer" if b and a.startswith(b + " ") else "other"


@dataclass(frozen=True)
class TrackedEntry:
    """What the workbook knows about a title that's already on the list."""

    name: str
    media_type: str
    show_id: str
    watched_count: int = 0

    @property
    def label(self) -> str:
        if self.watched_count:
            return f"On your list · {self.watched_count} watched"
        return "On your list"


class WatchlistIndex:
    """Fast membership lookups over the shows frame.

    Built once per render and passed down, rather than re-scanning the frame
    for every result row.
    """

    def __init__(self, frame: Any = None) -> None:
        self._by_id: dict[int, TrackedEntry] = {}
        self._by_name: dict[str, TrackedEntry] = {}
        # Article kept: "THE ONE PIECE" and "One Piece" share a _by_name key
        # (the first row wins there), but each has its own key here.
        self._by_exact: dict[str, TrackedEntry] = {}
        if frame is None:
            return

        try:
            for _, row in frame.iterrows():
                name = str(row.get("Name", "") or "").strip()
                if not name:
                    continue

                watched = str(row.get("Watched", "") or "").strip()
                # A row added but not yet through identity assignment has an
                # empty Show ID, which pandas renders as the float NaN and
                # str() turns into the literal "nan". Left unchecked that
                # string gets stored as a real reference and silently matches
                # nothing.
                raw_show_id = str(row.get("Show ID", "") or "").strip()
                if raw_show_id.lower() in ("nan", "none", "<na>"):
                    raw_show_id = ""

                entry = TrackedEntry(
                    name=name,
                    media_type=str(row.get("Type", "") or "").strip().lower(),
                    show_id=raw_show_id,
                    watched_count=len([w for w in watched.split(",") if w.strip()]),
                )

                key = normalise(name)
                if key:
                    self._by_name.setdefault(key, entry)
                    self._by_exact.setdefault(_keep_article(name), entry)

                raw_id = row.get("TMDB ID")
                try:
                    if raw_id is not None and str(raw_id).strip() not in ("", "nan"):
                        self._by_id.setdefault(int(float(raw_id)), entry)
                except (TypeError, ValueError):
                    pass
        except Exception as exc:
            log.warning("Couldn't index the watchlist: %s", exc)

    def __len__(self) -> int:
        return len(self._by_name)

    def find(self, name: str = "", tmdb_id: Any = None) -> TrackedEntry | None:
        """The matching entry, or ``None``. Id wins over name when both match."""
        if tmdb_id is not None:
            try:
                found = self._by_id.get(int(float(tmdb_id)))
                if found:
                    return found
            except (TypeError, ValueError):
                pass
        return self._by_name.get(normalise(name)) if name else None

    def find_series(self, title: str) -> TrackedEntry | None:
        """The tracked show ``title`` belongs to: an exact match, else the
        longest tracked name it starts with ("Sakamoto Days Season 2" →
        "SAKAMOTO DAYS"). Names under 5 letters only match exactly."""
        key = normalise(title)
        if not key:
            return None
        if key in self._by_name:
            return self._by_name[key]
        best = None
        for name, entry in self._by_name.items():
            if len(name) >= 5 and key.startswith(name + " ") and (best is None or len(name) > len(best[0])):
                best = (name, entry)
        return best[1] if best else None

    def find_exact(self, name: str = "", tmdb_id: Any = None) -> TrackedEntry | None:
        """Like :meth:`find`, but a leading "The" counts: "THE ONE PIECE" (the
        remake) is not "One Piece". The id still wins when it matches."""
        if tmdb_id is not None:
            try:
                found = self._by_id.get(int(float(tmdb_id)))
                if found:
                    return found
            except (TypeError, ValueError):
                pass
        if not name:
            return None
        found = self._by_exact.get(_keep_article(name))
        if found is not None:
            return found
        found = self.find(name)
        return found if found is not None and same_start(name, found.name) == "same" else None

    def find_series_exact(self, title: str) -> TrackedEntry | None:
        """Like :meth:`find_series` ("Sakamoto Days Season 2" → "SAKAMOTO DAYS"),
        with the same leading-"The" rule as :meth:`find_exact`."""
        key = _keep_article(title)
        if not key:
            return None
        if key in self._by_exact:
            return self._by_exact[key]
        best = None
        for name, entry in self._by_exact.items():
            if len(normalise(name)) >= 5 and key.startswith(name + " ") and (best is None or len(name) > len(best[0])):
                best = (name, entry)
        if best is not None:
            return best[1]
        found = self.find_series(title)
        return found if found is not None and same_start(title, found.name) in ("same", "longer") else None

    def names(self) -> list[str]:
        """Every tracked title, as written on the calendar."""
        return [entry.name for entry in self._by_name.values()]

    def contains(self, name: str = "", tmdb_id: Any = None) -> bool:
        return self.find(name, tmdb_id) is not None
