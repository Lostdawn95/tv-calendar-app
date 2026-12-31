"""animefillerlist.com: which anime episodes are canon, mixed or filler.

The site has no API, but its pages are plain tables:

* ``/shows`` lists every covered show as ``<a href="/shows/<slug>">Name</a>``;
* ``/shows/<slug>`` has one ``<tr class="<type> odd|even" id="eps-<n>">`` row
  per episode, with the title and air date.

Episodes are numbered from 1 across the whole series (never per season),
which is how the 🍥 Filler Guide matches them to TMDB episodes. Both pages
are cached (index 7 days, episodes 1 day with a week of stale-while-
revalidate), so the widget costs a handful of requests a day at most.
"""
from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable

from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

BASE = "https://www.animefillerlist.com"

CANON = "canon"            # manga canon
ANIME_CANON = "anime"      # anime-original but part of the story
MIXED = "mixed"            # canon with filler mixed in
FILLER = "filler"
_KINDS = {
    "manga_canon": CANON,
    "anime_canon": ANIME_CANON,
    "mixed_canon/filler": MIXED,
    "filler": FILLER,
}

_INDEX_LINK = re.compile(r'<a href="/shows/([^"/?#]+)">([^<]+)</a>')
_ROW = re.compile(
    r'<tr class="([^" ]+)[^"]*" id="eps-(\d+)">(.*?)</tr>', re.S)
_TITLE = re.compile(r'<td class="Title">(?:<a [^>]*>)?([^<]*)')
_DATE = re.compile(r'<td class="Date">([^<]*)<')


@dataclass(frozen=True)
class FillerEpisode:
    number: int        # absolute, from 1
    kind: str          # CANON | ANIME_CANON | MIXED | FILLER
    title: str
    aired: str         # YYYY-MM-DD, or "" when the site has none


def page_url(slug: str) -> str:
    return f"{BASE}/shows/{slug}"


# ---------------------------------------------------------------- parsing
def parse_index(text: str) -> tuple[tuple[str, str], ...]:
    """(slug, name) for every show on the /shows page."""
    seen: dict[str, str] = {}
    for slug, name in _INDEX_LINK.findall(text or ""):
        seen.setdefault(slug, html.unescape(name).strip())
    return tuple(seen.items())


def parse_episodes(text: str) -> tuple[FillerEpisode, ...]:
    """Every episode row of a show page (unknown row types are skipped)."""
    out: dict[int, FillerEpisode] = {}
    for css, number, cells in _ROW.findall(text or ""):
        kind = _KINDS.get(css)
        if kind is None:
            continue
        title = _TITLE.search(cells)
        aired = _DATE.search(cells)
        out[int(number)] = FillerEpisode(
            number=int(number), kind=kind,
            title=html.unescape(title.group(1)).strip() if title else "",
            aired=(aired.group(1).strip() if aired else ""),
        )
    return tuple(out[n] for n in sorted(out))


# ---------------------------------------------------------------- matching
def normalise(name: str) -> str:
    """Lower case, accents and punctuation gone, single spaces."""
    text = re.sub(r"['’‘`]", "", str(name or ""))      # Hell's / Hell’s -> Hells
    text = text.replace("×", " x ")                    # Hunter × Hunter
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    return re.sub(r"^the ", "", text)


def _split(name: str) -> tuple[str, str]:
    """("Blue Exorcist (Ao no Exorcist)") -> ("blue exorcist", "ao no exorcist")."""
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", name or "")
    if m:
        return normalise(m.group(1)), normalise(m.group(2))
    return normalise(name), ""


def match_slug(names: Iterable[str], index: Iterable[tuple[str, str]]) -> str | None:
    """The slug whose name equals one of ``names`` after :func:`normalise`.

    Main names win over bracketed alternatives: "One Pace (One Piece)" is a
    fan edit, so "One Piece" must find the show called exactly that first.
    Exact matches only: a near miss would show a different show's filler
    list, which is worse than none."""
    wanted = {normalise(n) for n in names if n}
    wanted.discard("")
    if not wanted:
        return None
    index = list(index)
    for part in (0, 1):            # main names first, then the bracketed ones
        for slug, name in index:
            if _split(name)[part] in wanted:
                return slug
    return None


def lines_up(filler: Iterable[FillerEpisode], first_air: str | None, days: int = 31) -> bool:
    """Does the filler list start when the TMDB show does? The site has a few
    mislabelled links ("Black Clover Film" points at Blue Lock), so a match is
    only trusted when episode 1's air dates agree. No dates to compare -> yes."""
    from datetime import date
    first = next(iter(filler), None)
    if first is None or not first.aired or not first_air:
        return True
    try:
        gap = abs((date.fromisoformat(first.aired) - date.fromisoformat(first_air)).days)
    except ValueError:
        return True
    return gap <= days


# ---------------------------------------------------------------- network
class Unavailable(RuntimeError):
    """The site couldn't be read. Raised, not returned, so the cache never
    keeps an empty answer from a network hiccup."""


@ttl_cache(ttl=7 * 24 * 3600, copy_result=False, stale=7 * 24 * 3600)
def show_index() -> tuple[tuple[str, str], ...]:
    index = parse_index(http.get_text(f"{BASE}/shows"))
    if not index:
        raise Unavailable("animefillerlist: the show index came back empty")
    return index


@ttl_cache(ttl=24 * 3600, copy_result=False, stale=7 * 24 * 3600)
def episodes(slug: str) -> tuple[FillerEpisode, ...]:
    eps = parse_episodes(http.get_text(page_url(slug)))
    if not eps:
        raise Unavailable(f"animefillerlist: no episodes for {slug}")
    return eps
