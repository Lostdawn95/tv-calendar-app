"""
Franchise-aware upcoming movies.

Why this exists
---------------
The original panel pulled Trakt's "anticipated" list and decided which universe
each film belonged to by looking for substrings in its *title*. That works for
"Avengers: Doomsday" and fails for everything else — *Kraven the Hunter*,
*The Brave and the Bold*, *Supergirl*, *Clayface* — none of which contain the
word Marvel, DC, or a recognisable franchise token. Anything unmatched fell into
"Other", so the two universes the user actually cares about were the least
reliable buckets.

This module asks TMDB directly instead. A film is placed in a universe when

1. it was made by one of the universe's **production companies**, or
2. TMDB tags it with one of the universe's **keywords**, or
3. (last resort) its title matches a curated token list.

Rules 1 and 2 come from TMDB's own metadata, so they catch films regardless of
what they're called. Rule 3 only ever *adds* matches, so a mis-set company id
degrades to the old behaviour rather than emptying the panel.

Everything is fetched through ``/discover/movie`` with a future release-date
floor, which means announced-but-undated tentpoles ("July 202X") still appear as
long as TMDB has a date on record.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import lru_cache
from typing import Any, Iterable

from .. import config
from ..infra import cache, http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class Franchise:
    """One selectable universe."""

    key: str
    label: str
    emoji: str
    #: TMDB production-company ids (authoritative).
    companies: tuple[int, ...] = ()
    #: TMDB keyword ids (authoritative).
    keywords: tuple[int, ...] = ()
    #: Lowercase title tokens, used only as a safety net.
    title_tokens: tuple[str, ...] = ()
    #: Collections whose entries always belong here.
    collections: tuple[int, ...] = ()
    #: Anchor terms run through TMDB's /search/movie. This is the channel that
    #: finds announced sequels the discover endpoints miss - a film like
    #: "The Batman Part II" is often not yet tagged with a studio company id and
    #: may not rank in the popularity list, but searching "Batman" finds it.
    search_queries: tuple[str, ...] = ()
    #: True when every film from ``companies`` belongs to this universe (Marvel
    #: Studios, DC Studios). False for general studios: New Line also makes
    #: The Conjuring and Final Destination, Amblin makes Gremlins. Their films
    #: count only when a title token or keyword confirms them.
    companies_exclusive: bool = False
    #: Title fragments that veto a token match ("blade runner" isn't Blade).
    exclude_tokens: tuple[str, ...] = ()


# TMDB production-company ids. These are stable, but if TMDB ever renumbers one
# the title tokens below still catch the obvious cases — nothing breaks hard.
MARVEL_STUDIOS = 420
MARVEL_ENTERTAINMENT = 7505
COLUMBIA = 5           # Sony's Spider-Man / Venom films
SONY_PICTURES = 34
DC_COMICS = 429
DC_ENTERTAINMENT = 9993
#: Gunn/Safran's DC Studios. Was 128064, which is not DC Studios on TMDB, so
#: new DCU films ("Man of Tomorrow") were only ever found by luck.
DC_STUDIOS = 184898
LUCASFILM = 1
LIGHTSTORM = 574       # Avatar
NEW_LINE = 12          # Middle-earth
AMBLIN = 56            # Jurassic

# TMDB keyword ids.
KW_MCU = 180547        # "marvel cinematic universe"
KW_DCEU = 229266       # "dc extended universe"
KW_DCU = 312528        # "dc universe (dcu)" — the post-2025 slate
KW_SUPERHERO = 9715
KW_BASED_ON_COMIC = 9717
KW_STAR_WARS = 379196
KW_MIDDLE_EARTH = 361757
KW_TOLKIEN = 361759

FRANCHISES: dict[str, Franchise] = {
    "marvel": Franchise(
        key="marvel",
        label="Marvel Universe",
        emoji="🦸",
        companies=(MARVEL_STUDIOS, MARVEL_ENTERTAINMENT),
        companies_exclusive=True,
        keywords=(KW_MCU,),
        title_tokens=(
            "avengers", "spider-man", "spiderman", "x-men", "wolverine",
            "deadpool", "fantastic four", "thunderbolts", "blade", "captain america",
            "thor", "iron man", "hulk", "doctor strange", "ant-man", "black panther",
            "guardians of the galaxy", "shang-chi", "eternals", "marvel", "daredevil",
            "punisher", "moon knight", "loki", "venom", "kraven", "madame web",
            "morbius", "spider-verse", "secret wars", "ghost rider",
        ),
        exclude_tokens=("blade runner",),
        search_queries=(
            "Avengers", "Spider-Man", "X-Men", "Fantastic Four", "Wolverine",
            "Deadpool", "Blade", "Captain America", "Thor", "Doctor Strange",
            "Black Panther", "Venom", "Marvel",
        ),
    ),
    "dc": Franchise(
        key="dc",
        label="DC Universe",
        emoji="🦇",
        companies=(DC_COMICS, DC_ENTERTAINMENT, DC_STUDIOS),
        companies_exclusive=True,
        keywords=(KW_DCEU, KW_DCU),
        title_tokens=(
            "batman", "superman", "wonder woman", "aquaman", "flash", "joker",
            "suicide squad", "justice league", "shazam", "black adam", "supergirl",
            "green lantern", "lanterns", "the brave and the bold", "clayface",
            "swamp thing", "peacemaker", "blue beetle", "batgirl", "penguin",
            "harley quinn", "catwoman", "dc", "sgt. rock", "sgt rock",
            "dynamic duo", "booster gold", "bane", "deathstroke", "teen titans",
            "man of tomorrow",
        ),
        search_queries=(
            "Batman", "Superman", "Wonder Woman", "Supergirl", "Green Lantern",
            "The Flash", "Aquaman", "Joker", "Suicide Squad", "Justice League",
            "Clayface", "Teen Titans", "Sgt. Rock", "Dynamic Duo", "Man of Tomorrow",
        ),
    ),
    "starwars": Franchise(
        key="starwars", label="Star Wars", emoji="🌌",
        companies=(LUCASFILM,),     # also Indiana Jones, documentaries
        keywords=(KW_STAR_WARS,),
        title_tokens=("star wars", "mandalorian", "jedi", "skywalker", "ahsoka",
                      "grogu", "starfighter"),
        search_queries=("Star Wars", "Mandalorian"),
    ),
    "avatar": Franchise(
        key="avatar", label="Avatar", emoji="🌊",
        companies=(LIGHTSTORM,),
        title_tokens=("avatar",),
        search_queries=("Avatar",),
    ),
    "middleearth": Franchise(
        key="middleearth", label="Middle-earth", emoji="💍",
        companies=(NEW_LINE,),      # also The Conjuring, Final Destination, ...
        keywords=(KW_MIDDLE_EARTH, KW_TOLKIEN),
        title_tokens=("lord of the rings", "hobbit", "gollum", "rings of power",
                      "middle-earth", "middle earth", "rohirrim"),
        search_queries=("Lord of the Rings", "Hobbit", "Middle-earth"),
    ),
    "jurassic": Franchise(
        key="jurassic", label="Jurassic", emoji="🦖",
        companies=(AMBLIN,),        # also Gremlins, ...
        title_tokens=("jurassic",),
        search_queries=("Jurassic",),
    ),
    "action": Franchise(
        key="action", label="Big Action Franchises", emoji="💥",
        title_tokens=(
            "fast and furious", "fast & furious", "fast x", "fast forever",
            "mission: impossible", "mission impossible", "john wick",
            "james bond", "007", "transformers", "dune", "matrix", "terminator",
            "predator", "alien", "godzilla", "king kong", "monsterverse", "top gun",
            "gladiator", "tron", "the hunger games", "planet of the apes",
            "pirates of the caribbean", "indiana jones", "avatar",
        ),
        search_queries=(
            "Fast", "Mission: Impossible", "John Wick", "James Bond", "Transformers",
            "Dune", "Matrix", "Terminator", "Predator", "Alien", "Godzilla",
            "Top Gun", "Gladiator", "Tron", "Hunger Games", "Planet of the Apes",
            "Pirates of the Caribbean", "Indiana Jones", "Avatar",
        ),
    ),
}

#: Order the panel renders universes in.
FRANCHISE_ORDER = ("marvel", "dc", "starwars", "avatar", "middleearth",
                   "jurassic", "action")

#: Major and mini-major studios (TMDB company ids, each looked up on TMDB).
#: "Big releases" = upcoming films from these: that is what separates AA/AAA
#: theatrical releases from the long tail of small titles that a plain
#: popularity sort lets in (direct-to-video horror, local comedies, ...).
MAJOR_STUDIOS = (
    2,       # Walt Disney Pictures
    420,     # Marvel Studios
    1,       # Lucasfilm Ltd.
    3,       # Pixar
    6125,    # Walt Disney Animation Studios
    127928,  # 20th Century Studios
    174,     # Warner Bros. Pictures
    184898,  # DC Studios
    12,      # New Line Cinema
    33,      # Universal Pictures
    6704,    # Illumination
    521,     # DreamWorks Animation
    56,      # Amblin Entertainment
    4,       # Paramount Pictures
    5,       # Columbia Pictures
    2251,    # Sony Pictures Animation
    923,     # Legendary Pictures
    1632,    # Lionsgate
    21,      # Metro-Goldwyn-Mayer
    210099,  # Amazon MGM Studios
    194232,  # Apple Studios
    41077,   # A24
    90733,   # NEON
    3172,    # Blumhouse Productions
    82819,   # Skydance Media
    574,     # Lightstorm Entertainment
    79,      # Village Roadshow Pictures
)

#: TMDB's movie genre ids (stable, published list).
GENRE_NAMES = {
    28: "Action", 12: "Adventure", 16: "Animation", 35: "Comedy", 80: "Crime",
    99: "Documentary", 18: "Drama", 10751: "Family", 14: "Fantasy", 36: "History",
    27: "Horror", 10402: "Music", 9648: "Mystery", 10749: "Romance",
    878: "Sci-Fi", 10770: "TV Movie", 53: "Thriller", 10752: "War", 37: "Western",
}


@dataclass
class UpcomingMovie:
    """A single upcoming release, already classified."""

    tmdb_id: int
    title: str
    release_date: date | None
    overview: str = ""
    poster_path: str | None = None
    popularity: float = 0.0
    vote_average: float = 0.0
    universes: tuple[str, ...] = field(default_factory=tuple)
    genre_ids: tuple[int, ...] = field(default_factory=tuple)

    @property
    def genres(self) -> tuple[str, ...]:
        return tuple(GENRE_NAMES[g] for g in self.genre_ids if g in GENRE_NAMES)

    @property
    def poster_url(self) -> str | None:
        if not self.poster_path:
            return None
        return f"https://image.tmdb.org/t/p/w342{self.poster_path}"

    @property
    def year(self) -> str:
        return str(self.release_date.year) if self.release_date else "TBA"

    @property
    def display_date(self) -> str:
        """'12 Jul 2027', or 'July 2027' / '2027' when TMDB only has a rough date."""
        if not self.release_date:
            return "Date TBA"
        return self.release_date.strftime("%d %b %Y")


def _parse_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _movie_from_payload(payload: dict) -> UpcomingMovie | None:
    try:
        tmdb_id = int(payload.get("id"))
    except (TypeError, ValueError):
        return None
    title = str(payload.get("title") or payload.get("name") or "").strip()
    if not title:
        return None
    return UpcomingMovie(
        tmdb_id=tmdb_id,
        title=title,
        release_date=_parse_date(payload.get("release_date")),
        overview=str(payload.get("overview") or ""),
        poster_path=payload.get("poster_path"),
        popularity=float(payload.get("popularity") or 0.0),
        vote_average=float(payload.get("vote_average") or 0.0),
        genre_ids=tuple(g for g in payload.get("genre_ids") or [] if isinstance(g, int)),
    )


@ttl_cache()
def _discover(params_key: tuple, pages: int = 2) -> list[dict]:
    """Run ``/discover/movie`` and return raw result dicts.

    ``params_key`` is a tuple of (name, value) pairs so the cache key stays
    hashable; it is expanded back into a dict for the request.
    """
    params = dict(params_key)
    params["api_key"] = config.TMDB_API_KEY
    results: list[dict] = []
    for page in range(1, max(1, pages) + 1):
        params["page"] = page
        data = http.get_json(f"{config.TMDB_API_BASE}/discover/movie", params=params)
        if not data:
            break
        batch = data.get("results") or []
        results.extend(batch)
        if page >= int(data.get("total_pages") or 1):
            break
    return results


def _base_params(today: date) -> list[tuple]:
    return [
        ("primary_release_date.gte", today.isoformat()),
        ("sort_by", "primary_release_date.asc"),
        ("language", "en-US"),
        ("include_adult", "false"),
    ]


def fetch_upcoming_for_franchise(
    franchise: Franchise,
    today: date | None = None,
    pages: int = 2,
) -> list[UpcomingMovie]:
    """Every upcoming release TMDB associates with this universe."""
    today = today or date.today()
    found: dict[int, UpcomingMovie] = {}

    queries: list[list[tuple]] = []
    if franchise.companies:
        queries.append(_base_params(today) + [
            ("with_companies", "|".join(str(c) for c in franchise.companies))
        ])
    if franchise.keywords:
        queries.append(_base_params(today) + [
            ("with_keywords", "|".join(str(k) for k in franchise.keywords))
        ])

    for query in queries:
        # A general studio's slate needs a title token to count; keyword hits
        # and an exclusive studio's films count as they are.
        by_company = any(name == "with_companies" for name, _ in query)
        needs_token = by_company and not franchise.companies_exclusive
        try:
            for payload in _discover(tuple(query), pages=pages):
                movie = _movie_from_payload(payload)
                if not movie or movie.tmdb_id in found:
                    continue
                if needs_token and franchise.key not in classify(movie, [franchise]):
                    continue
                movie.universes = (franchise.key,)
                found[movie.tmdb_id] = movie
        except Exception as exc:
            log.warning("Discover failed for %s: %s", franchise.key, exc)

    return sorted(found.values(), key=lambda m: (m.release_date or date.max))


@ttl_cache()
def _search_movies(query: str, pages: int = 1) -> list[dict]:
    """Raw ``/search/movie`` results for one term."""
    results: list[dict] = []
    for page in range(1, max(1, pages) + 1):
        data = http.get_json(
            f"{config.TMDB_API_BASE}/search/movie",
            params={
                "api_key": config.TMDB_API_KEY,
                "query": query,
                "language": "en-US",
                "include_adult": "false",
                "page": page,
            },
        )
        if not data:
            break
        results.extend(data.get("results") or [])
        if page >= int(data.get("total_pages") or 1):
            break
    return results


def search_upcoming_for_franchise(
    franchise: Franchise,
    today: date | None = None,
) -> list[UpcomingMovie]:
    """Future releases found by searching this universe's anchor terms.

    Catches announced sequels that ``/discover`` misses because they carry no
    studio company id yet and are not popular enough to surface in the
    anticipated list - "The Batman Part II" being the motivating example.
    Every hit is still confirmed against the universe's title tokens, so a
    search for "Batman" cannot drag in an unrelated film.
    """
    today = today or date.today()
    found: dict[int, UpcomingMovie] = {}

    # cache.bypass() is per-thread: carry a forced refresh into the workers.
    bypassing = cache._bypassing()

    def run(query: str) -> list[dict]:
        try:
            with (cache.bypass() if bypassing else nullcontext()):
                return _search_movies(query)
        except Exception as exc:
            log.warning("Search failed for %r: %s", query, exc)
            return []

    # 💥 Action has ~20 anchor terms: searched in parallel (cached afterwards).
    with ThreadPoolExecutor(max_workers=8) as pool:
        batches = list(pool.map(run, franchise.search_queries))

    for batch in batches:
        for payload in batch:
            movie = _movie_from_payload(payload)
            if movie is None or movie.tmdb_id in found:
                continue
            if movie.release_date is None or movie.release_date < today:
                continue
            # Fan films ("The Lord of The Rings: The Dread Of The Monster",
            # "Star Wars - Rise of the Ancients (Fan-Film)") sit in TMDB with
            # future dates and next to no audience.
            if movie.popularity < SEARCH_MIN_POPULARITY or "fan film" in movie.title.lower().replace("-", " "):
                continue
            # Confirm it really belongs here before accepting it.
            if franchise.key not in classify(movie, [franchise]):
                continue
            movie.universes = (franchise.key,)
            found[movie.tmdb_id] = movie

    return sorted(found.values(), key=lambda m: (m.release_date or date.max))


#: Search-channel hits below this TMDB popularity are fan films and
#: placeholders. Real announced tentpoles here sit well above it (Hunt for
#: Gollum 24.9, Starfighter 7.9; the lowest real one seen was Dynamic Duo at 1.1).
SEARCH_MIN_POPULARITY = 1.0


@lru_cache(maxsize=None)
def _token_patterns(franchise: Franchise) -> tuple[re.Pattern, re.Pattern | None]:
    """Whole-word matchers for a universe's tokens.

    Plain substring tests matched "tron" inside "Voltron", "kong" inside
    "Hong Kong" and "thor" inside "author".
    """
    def words(tokens):
        return re.compile("|".join(rf"(?<!\w){re.escape(t.strip())}(?!\w)" for t in tokens))
    return (words(franchise.title_tokens) if franchise.title_tokens else re.compile(r"(?!)"),
            words(franchise.exclude_tokens) if franchise.exclude_tokens else None)


def classify(movie: UpcomingMovie, franchises: Iterable[Franchise] | None = None) -> tuple[str, ...]:
    """Which universes a movie belongs to, by whole-word title token."""
    franchises = franchises or FRANCHISES.values()
    title = movie.title.lower()
    matched = []
    for f in franchises:
        include, exclude = _token_patterns(f)
        if include.search(title) and not (exclude and exclude.search(title)):
            matched.append(f.key)
    return tuple(matched)


@ttl_cache()
def fetch_top_anticipated(today: date | None = None, pages: int = 3) -> list[UpcomingMovie]:
    """Upcoming AA/AAA releases: films from the major and mini-major studios.

    A plain popularity sort ranked whatever happened to be releasing soonest —
    regional comedies and direct-to-video horror sat next to Avengers. Limiting
    to :data:`MAJOR_STUDIOS` keeps it to real theatrical tentpoles, still
    ranked by popularity so the biggest come first.
    """
    today = today or date.today()
    params = [
        ("primary_release_date.gte", today.isoformat()),
        ("with_companies", "|".join(str(c) for c in MAJOR_STUDIOS)),
        ("sort_by", "popularity.desc"),
        ("language", "en-US"),
        ("include_adult", "false"),
    ]
    movies: list[UpcomingMovie] = []
    try:
        for payload in _discover(tuple(params), pages=pages):
            movie = _movie_from_payload(payload)
            if movie:
                movie.universes = classify(movie)
                movies.append(movie)
    except Exception as exc:
        log.warning("Top anticipated fetch failed: %s", exc)
    return movies


def fetch_grouped_upcoming(
    selected: Iterable[str] | None = None,
    today: date | None = None,
    pages: int = 2,
) -> dict[str, list[UpcomingMovie]]:
    """Upcoming movies grouped by universe key.

    ``selected`` limits which universes are fetched (falsy means all). The
    special key ``anticipated`` adds a popularity-ranked bucket of everything
    else worth knowing about.
    """
    today = today or date.today()
    keys = [k for k in (selected or FRANCHISE_ORDER) if k in FRANCHISES or k == "anticipated"]
    if not keys:
        keys = list(FRANCHISE_ORDER)

    grouped: dict[str, list[UpcomingMovie]] = {}
    claimed: set[int] = set()

    for key in keys:
        if key == "anticipated":
            continue
        franchise = FRANCHISES[key]
        movies = fetch_upcoming_for_franchise(franchise, today=today, pages=pages)

        # Channel 3: targeted title search for announced sequels that carry no
        # company id yet. This is what surfaces "The Batman Part II".
        known = {m.tmdb_id for m in movies}
        for movie in search_upcoming_for_franchise(franchise, today=today):
            if movie.tmdb_id not in known:
                movies.append(movie)
                known.add(movie.tmdb_id)

        # Title-token safety net: catch films the company/keyword query missed.
        for movie in fetch_top_anticipated(today=today, pages=pages):
            if key in classify(movie, [franchise]) and movie.tmdb_id not in {m.tmdb_id for m in movies}:
                movie.universes = tuple(set(movie.universes) | {key})
                movies.append(movie)

        movies.sort(key=lambda m: (m.release_date or date.max))
        if movies:
            grouped[key] = movies
            claimed.update(m.tmdb_id for m in movies)

    if "anticipated" in keys:
        rest = [m for m in fetch_top_anticipated(today=today, pages=pages)
                if m.tmdb_id not in claimed]
        rest.sort(key=lambda m: (m.release_date or date.max))
        if rest:
            grouped["anticipated"] = rest

    return grouped
