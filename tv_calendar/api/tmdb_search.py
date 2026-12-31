"""Search TMDB for any movie or series, with the smart ranking.

Used by the 🍿 Watch Planner box, so you can plan a title that isn't on your
calendar. TMDB's own search already knows alternative and translated titles;
on top of it:

* results are re-ranked by :mod:`~tv_calendar.domain.smart_search` (exact
  title first, then "starts with", then the rest), with TMDB's popularity
  as the tie-breaker;
* when the whole query finds little (a typo: "naruto shuppiden"), each
  longer word is searched on its own too and the results merged.

Results are cached an hour per query.
"""
from __future__ import annotations

from dataclasses import dataclass

from .. import config
from ..domain import smart_search
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

#: Below this many results, also try the looser single-word searches.
ENOUGH = 4


@dataclass(frozen=True)
class Title:
    kind: str           # "tv" | "movie"
    tmdb_id: int
    name: str
    original: str
    year: str           # "" when unknown
    popularity: float
    anime: bool         # animation from Japan

    @property
    def show_id(self) -> str:
        """The Show ID this title gets on the calendar (domain/identity.py)."""
        return f"{self.kind}-{self.tmdb_id}"

    @property
    def label(self) -> str:
        return f"{self.name} ({self.year})" if self.year else self.name


def _title(raw: dict) -> Title | None:
    kind = raw.get("media_type")
    if kind not in ("tv", "movie") or not raw.get("id"):
        return None
    name = raw.get("title") or raw.get("name") or ""
    original = raw.get("original_title") or raw.get("original_name") or ""
    day = raw.get("release_date") or raw.get("first_air_date") or ""
    anime = 16 in (raw.get("genre_ids") or []) and (
        "JP" in (raw.get("origin_country") or []) or raw.get("original_language") == "ja")
    return Title(kind, int(raw["id"]), name, original, day[:4], float(raw.get("popularity") or 0), anime)


@ttl_cache(ttl=3600, copy_result=False)
def _search_kind(kind: str, query: str) -> tuple[Title, ...]:
    data = http.get_json(f"{config.TMDB_API_BASE}/search/{kind}", params={
        "api_key": config.TMDB_API_KEY, "query": query, "include_adult": "false",
        "language": "en-US", "page": 1})
    if data is None:
        raise RuntimeError("TMDB search failed")      # not cached
    return tuple(t for t in (_title({**r, "media_type": kind}) for r in data.get("results") or []) if t)


def _multi(query: str) -> tuple[Title, ...]:
    """Series and movies searched separately: TMDB's combined search lets one
    kind crowd out the other ("naruto" filled it with Naruto movies and lost
    the Naruto Shippūden series)."""
    out: list[Title] = []
    failures = 0
    for kind in ("tv", "movie"):
        try:
            out.extend(_search_kind(kind, query))
        except Exception:
            failures += 1
    if failures == 2:
        raise RuntimeError("TMDB search failed")
    return tuple(out)


def _typo_queries(query: str) -> list[str]:
    """One mistyped word ("frieran") matches nothing on TMDB; its first
    letters do, and the smart ranking then keeps the close spellings."""
    words = smart_search.tokens(query)
    if len(words) != 1 or len(words[0]) < 5:
        return []
    return [words[0][:4]]


def search(query: str, limit: int = 12) -> list[Title]:
    """Movies and series matching ``query``, best first."""
    query = " ".join(str(query or "").split())
    if len(query) < 2:
        return []
    found: dict[str, Title] = {}
    direct: set[str] = set()
    try:
        for t in _multi(query):
            found.setdefault(t.show_id, t)
            direct.add(t.show_id)
    except Exception as exc:
        log.warning("TMDB search for %r failed: %s", query, exc)
    if len(found) < ENOUGH:
        for loose in smart_search.fallback_queries(query) + _typo_queries(query):
            try:
                for t in _multi(loose):
                    found.setdefault(t.show_id, t)
            except Exception:
                pass

    pop_top = max((t.popularity for t in found.values()), default=1.0) or 1.0

    def names(t: Title):
        return (t.name, t.original)

    def bonus(t: Title) -> float:
        return 0.5 * (t.popularity / pop_top)

    ranked = smart_search.rank(query, found.values(), names, bonus=bonus)
    # TMDB matched some titles through an alternative name we can't see
    # (a translation, say): keep them, after the ones we can explain.
    explained = {t.show_id for t in ranked}
    extra = sorted((t for t in found.values() if t.show_id in direct and t.show_id not in explained),
                   key=lambda t: -t.popularity)
    return (ranked + extra)[:limit]
