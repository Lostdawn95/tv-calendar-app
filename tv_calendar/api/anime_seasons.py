"""
Seasonal anime, from whichever source is actually up.

Why this exists
---------------
The 🌸 panel used Jikan (the unofficial MyAnimeList API) as its only source.
Jikan's free tier 504s constantly on the ``/seasons`` endpoint — it is the
heaviest query they serve — and a single failure left the panel empty with no
recovery.

Retrying harder does not fix a server that is down. The fix is to stop
depending on one server. This module tries three independent sources in order
and returns the first that answers:

===========  ==================================  ==========================
Provider     Endpoint                            Why it's in this position
===========  ==================================  ==========================
``anilist``  graphql.anilist.co (POST, no key)   Fast, free, no auth, and
                                                 materially more reliable
                                                 than Jikan for seasonal
                                                 queries. Primary.
``jikan``    api.jikan.moe/v4/seasons/...        MAL's data, the original
                                                 source. Kept because its
                                                 metadata is what the panel
                                                 was designed around.
``tmdb``     api.themoviedb.org discover/tv      Last resort. Already used
                                                 everywhere else in the app,
                                                 so if the calendar works,
                                                 this works.
===========  ==================================  ==========================

Every provider normalises to the **same dict shape Jikan returns**, so
``build_anime_cards`` renders all three identically and needed no changes.

The whole chain is wrapped in one TTL cache, so a success is reused for ten
minutes and a provider that is down is not re-hammered on every tab click.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Callable

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

SEASONS_ORDER = ("Winter", "Spring", "Summer", "Fall")

#: Month ranges each season covers, for the TMDB date-window fallback.
SEASON_MONTHS: dict[str, tuple[int, int]] = {
    "winter": (1, 3),
    "spring": (4, 6),
    "summer": (7, 9),
    "fall": (10, 12),
}


# ---------------------------------------------------------------------------
# Normalised record
# ---------------------------------------------------------------------------
def _record(
    *,
    title: str,
    title_english: str | None = None,
    episodes: Any = None,
    score: Any = None,
    image_url: str = "",
    studios: list[str] | None = None,
    synopsis: str = "",
    url: str = "#",
    broadcast: str = "",
    extra: dict | None = None,
) -> dict:
    """Build a Jikan-shaped record, whatever the source was.

    ``build_anime_cards`` reads exactly these keys, so keeping the shape means
    the renderer never has to know which provider answered.
    """
    return {
        "title": title,
        "title_english": title_english or title,
        "episodes": episodes,
        "score": score,
        "images": {"jpg": {"image_url": image_url}},
        "studios": [{"name": name} for name in (studios or [])],
        "synopsis": synopsis,
        "url": url,
        "broadcast": {"string": broadcast},
        # Season-chart extras (AniList only; other providers leave them out):
        # popularity, format, mal_id, genres, start_date (ISO), airing_at
        # (unix time of the next episode), next_episode.
        **(extra or {}),
    }


def _clean_html(text: str) -> str:
    """AniList descriptions contain <br> and <i> tags; strip them cheaply."""
    if not text:
        return ""
    import re

    return re.sub(r"<[^>]+>", "", text).replace("&quot;", '"').replace("&#039;", "'").strip()


# ---------------------------------------------------------------------------
# Provider 1: AniList (GraphQL, no API key)
# ---------------------------------------------------------------------------
ANILIST_URL = "https://graphql.anilist.co"

ANILIST_QUERY = """
query ($season: MediaSeason, $seasonYear: Int, $page: Int) {
  Page(page: $page, perPage: 50) {
    media(season: $season, seasonYear: $seasonYear, type: ANIME,
          sort: POPULARITY_DESC, isAdult: false) {
      title { romaji english }
      episodes
      averageScore
      description(asHtml: false)
      coverImage { large extraLarge }
      siteUrl
      studios(isMain: true) { nodes { name } }
      startDate { year month day }
      popularity
      format
      idMal
      genres
      nextAiringEpisode { airingAt episode }
      trailer { id site }
      relations { edges { relationType(version: 2) node { type title { romaji english } } } }
    }
  }
}
"""

#: Pages of 50 fetched per season (most popular first).
ANILIST_PAGES = 2


def _prequels(item: dict) -> list[str]:
    """Titles of the anime this one continues (AniList PREQUEL / PARENT)."""
    out = []
    for edge in ((item.get("relations") or {}).get("edges") or []):
        node = (edge or {}).get("node") or {}
        if edge.get("relationType") in ("PREQUEL", "PARENT") and node.get("type") == "ANIME":
            t = node.get("title") or {}
            out += [x for x in (t.get("english"), t.get("romaji")) if x]
    return list(dict.fromkeys(out))


def _fetch_anilist(year: int, season: str) -> list[dict]:
    """Seasonal anime from AniList. Raises on failure so the chain moves on."""
    media: list[dict] = []
    for page in range(1, ANILIST_PAGES + 1):
        payload = {
            "query": ANILIST_QUERY,
            "variables": {"season": season.upper(), "seasonYear": int(year), "page": page},
        }
        try:
            response = http.post(
                ANILIST_URL,
                json=payload,
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                timeout=12,
            )
            response.raise_for_status()
            body = response.json()
            if body.get("errors"):
                raise RuntimeError(f"AniList error: {body['errors'][:1]}")
        except Exception:
            if page == 1:
                raise
            break                       # page 1 is enough to show the season
        batch = (body.get("data") or {}).get("Page", {}).get("media") or []
        media += batch
        if len(batch) < 50:
            break
    if not media:
        raise RuntimeError("AniList returned no entries")

    records = []
    for item in media:
        titles = item.get("title") or {}
        start = item.get("startDate") or {}
        broadcast = start_iso = ""
        nxt = item.get("nextAiringEpisode") or {}
        if start.get("year") and start.get("month"):
            day = start.get("day") or 1
            try:
                broadcast = date(start["year"], start["month"], day).strftime("%d %b %Y")
                start_iso = date(start["year"], start["month"], day).isoformat() if start.get("day") else ""
            except (TypeError, ValueError):
                broadcast = ""

        raw_score = item.get("averageScore")
        studios = [
            node.get("name")
            for node in ((item.get("studios") or {}).get("nodes") or [])
            if node.get("name")
        ]

        records.append(_record(
            title=titles.get("romaji") or titles.get("english") or "Unknown Title",
            title_english=titles.get("english") or titles.get("romaji"),
            episodes=item.get("episodes"),
            # AniList scores are 0-100; the panel shows Jikan's 0-10 scale.
            score=round(raw_score / 10, 2) if isinstance(raw_score, (int, float)) else None,
            image_url=(item.get("coverImage") or {}).get("large") or "",
            studios=studios,
            synopsis=_clean_html(item.get("description") or ""),
            url=item.get("siteUrl") or "#",
            broadcast=broadcast,
            extra={
                "popularity": item.get("popularity"),
                "format": item.get("format") or "",
                "mal_id": item.get("idMal"),
                "genres": list(item.get("genres") or []),
                "start_date": start_iso,
                "airing_at": nxt.get("airingAt"),
                "next_episode": nxt.get("episode"),
                "poster_large": (item.get("coverImage") or {}).get("extraLarge") or "",
                "trailer": ((item.get("trailer") or {}).get("id") or ""
                            if str((item.get("trailer") or {}).get("site") or "").lower() == "youtube" else ""),
                "prequels": _prequels(item),
            },
        ))
    return records


# ---------------------------------------------------------------------------
# Provider 2: Jikan (the original source)
# ---------------------------------------------------------------------------
JIKAN_BASE = "https://api.jikan.moe/v4"


def _fetch_jikan(year: int, season: str) -> list[dict]:
    """Seasonal anime from Jikan. Already in the target shape."""
    response = http.get(f"{JIKAN_BASE}/seasons/{year}/{season.lower()}", timeout=12)
    response.raise_for_status()
    data = response.json().get("data") or []
    if not data:
        raise RuntimeError("Jikan returned no entries")
    return data


# ---------------------------------------------------------------------------
# Provider 3: TMDB (last resort — same API the rest of the app relies on)
# ---------------------------------------------------------------------------
def _fetch_tmdb(year: int, season: str) -> list[dict]:
    """Approximate a season with a TMDB discover query.

    Animation genre (16) + Japanese origin + first-air-date inside the season's
    month window. Less precise than a real anime database, but it is the same
    endpoint that already powers the calendar, so if anything works, this does.
    """
    months = SEASON_MONTHS.get(season.lower())
    if not months:
        raise RuntimeError(f"Unknown season {season!r}")

    first_month, last_month = months
    start = date(int(year), first_month, 1)
    if last_month == 12:
        end = date(int(year), 12, 31)
    else:
        end = date(int(year), last_month + 1, 1)

    data = http.get_json(
        f"{config.TMDB_API_BASE}/discover/tv",
        params={
            "api_key": config.TMDB_API_KEY,
            "with_genres": "16",
            "with_origin_country": "JP",
            "first_air_date.gte": start.isoformat(),
            "first_air_date.lte": end.isoformat(),
            "sort_by": "popularity.desc",
            "language": "en-US",
            "page": 1,
        },
        timeout=12,
    )
    results = (data or {}).get("results") or []
    if not results:
        raise RuntimeError("TMDB returned no entries")

    records = []
    for item in results:
        poster = item.get("poster_path")
        air = item.get("first_air_date") or ""
        records.append(_record(
            title=item.get("name") or item.get("original_name") or "Unknown Title",
            title_english=item.get("name"),
            episodes=None,  # discover doesn't return episode counts
            score=round(item.get("vote_average"), 2) if item.get("vote_average") else None,
            image_url=f"https://image.tmdb.org/t/p/w300{poster}" if poster else "",
            studios=[],
            synopsis=item.get("overview") or "",
            url=f"https://www.themoviedb.org/tv/{item.get('id')}",
            broadcast=air,
        ))
    return records


# ---------------------------------------------------------------------------
# The chain
# ---------------------------------------------------------------------------
PROVIDERS: tuple[tuple[str, Callable[[int, str], list[dict]]], ...] = (
    ("anilist", _fetch_anilist),
    ("jikan", _fetch_jikan),
    ("tmdb", _fetch_tmdb),
)


class AllProvidersFailed(RuntimeError):
    """Every source was tried and none answered."""

    def __init__(self, failures: dict[str, str]) -> None:
        self.failures = failures
        detail = "; ".join(f"{name}: {err}" for name, err in failures.items())
        super().__init__(detail or "no providers configured")


@ttl_cache(ttl=600.0)
def fetch_season(year: int, season: str) -> tuple[list[dict], str]:
    """Return ``(records, provider_name)`` for one anime season.

    Tries every provider in order and returns the first that yields entries.
    Raises :class:`AllProvidersFailed` only when *all* of them fail, which
    would mean three independent services are down simultaneously.
    """
    failures: dict[str, str] = {}

    for name, fetcher in PROVIDERS:
        try:
            records = fetcher(int(year), season)
            if records:
                log.info(
                    "Anime season %s %s: %d entries from %s%s",
                    season, year, len(records), name,
                    f" (after {len(failures)} failure(s))" if failures else "",
                )
                return records, name
            failures[name] = "returned no entries"
        except Exception as exc:
            failures[name] = str(exc)[:100]
            log.warning("Anime provider %s failed for %s %s: %s", name, season, year, exc)

    raise AllProvidersFailed(failures)


def current_season(today: date | None = None) -> tuple[str, int]:
    """Current anime season derived from the calendar — no network needed."""
    today = today or date.today()
    for name, (first, last) in SEASON_MONTHS.items():
        if first <= today.month <= last:
            return name.capitalize(), today.year
    return "Winter", today.year


def surrounding_seasons(season: str, year: int) -> list[dict]:
    """Previous, current, next and next-next seasons, with correct year rollover."""
    try:
        index = SEASONS_ORDER.index(season.capitalize())
    except ValueError:
        index, season = 2, "Summer"

    tabs = []
    for offset in (-1, 0, 1, 2):
        absolute = index + offset
        tab_year = year + (absolute // 4)
        tabs.append({
            "season": SEASONS_ORDER[absolute % 4],
            "year": tab_year,
            "is_current": offset == 0,
        })
    return tabs


# ---------------------------------------------------------------------------
# Studio browse — powers the anime studio filter row. Separate from the
# season-fetch chain above (different query shape), but reuses the same
# provider order and record shape so ``build_anime_cards`` needs no changes.
# ---------------------------------------------------------------------------
STUDIO_QUERY = """
query ($search: String, $page: Int) {
  Studio(search: $search) {
    id
    name
    media(sort: POPULARITY_DESC, type: ANIME, isAdult: false, page: $page, perPage: 24) {
      nodes {
        title { romaji english }
        episodes
        averageScore
        description(asHtml: false)
        coverImage { large }
        siteUrl
        startDate { year month day }
      }
    }
  }
}
"""


def _fetch_anilist_by_studio(studio_name: str) -> list[dict]:
    """AniList has no ``studio`` filter on the ``media`` query — that was
    tried first and is simply invalid: every call failed with a GraphQL
    "unknown argument" error, caught and silently swallowed by the
    try/except below, which is why the buttons visibly did nothing. Verified
    against AniList's own documented "advanced browse" filter list (which
    has no studio argument at all) before writing this version: the correct
    shape queries the ``Studio`` type directly and reads its ``media``
    connection, cross-checked against three independent third-party AniList
    client libraries that all use this same pattern.

    AniList's ``search`` argument does fuzzy matching, so the roster's short
    "Toei" still needs expanding to "Toei Animation" — an exact "Toei"
    search could plausibly resolve to an unrelated smaller studio instead.
    """
    full_name = {"Toei": "Toei Animation", "Ufotable": "ufotable"}.get(studio_name, studio_name)
    payload = {"query": STUDIO_QUERY, "variables": {"search": full_name, "page": 1}}
    response = http.post(
        ANILIST_URL, json=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        timeout=12,
    )
    response.raise_for_status()
    body = response.json()
    if body.get("errors"):
        raise RuntimeError(f"AniList error: {body['errors'][:1]}")

    studio = (body.get("data") or {}).get("Studio")
    media = ((studio or {}).get("media") or {}).get("nodes") or []
    if not media:
        raise RuntimeError(f"AniList returned no {studio_name} titles")

    records = []
    for item in media:
        titles = item.get("title") or {}
        start = item.get("startDate") or {}
        broadcast = ""
        if start.get("year") and start.get("month"):
            day = start.get("day") or 1
            try:
                broadcast = date(start["year"], start["month"], day).strftime("%d %b %Y")
            except (TypeError, ValueError):
                broadcast = ""
        raw_score = item.get("averageScore")
        records.append(_record(
            title=titles.get("romaji") or titles.get("english") or "Unknown Title",
            title_english=titles.get("english") or titles.get("romaji"),
            episodes=item.get("episodes"),
            score=round(raw_score / 10, 2) if isinstance(raw_score, (int, float)) else None,
            image_url=(item.get("coverImage") or {}).get("large") or "",
            studios=[studio_name],
            synopsis=_clean_html(item.get("description") or ""),
            url=item.get("siteUrl") or "#",
            broadcast=broadcast,
        ))
    return records


def _fetch_tmdb_by_studio(studio_name: str) -> list[dict]:
    """Convert :func:`tv_calendar.api.tmdb.get_studio_lineup`'s TMDB-shaped
    records into this module's normal card shape, so the caller needs no
    changes regardless of which provider actually answered."""
    from .. import config
    from .tmdb import get_studio_lineup

    lineup = get_studio_lineup(studio_name)
    if not lineup:
        return []

    records = []
    for item in lineup:
        poster = item.get("poster_path") or ""
        release = item.get("release_date") or ""
        broadcast = ""
        if release:
            try:
                broadcast = date.fromisoformat(release).strftime("%d %b %Y")
            except ValueError:
                broadcast = ""
        media_type = item.get("media_type", "tv")
        records.append(_record(
            title=item.get("name") or "Unknown Title",
            title_english=item.get("name"),
            episodes=None,  # TMDB's discover listing doesn't include episode
                            # counts (only the full details endpoint does,
                            # which would mean one extra call per result)
            score=item.get("vote_average"),  # TMDB is already 0-10, unlike
                                             # AniList's 0-100
            image_url=f"{config.TMDB_IMAGE_BASE}{poster}" if poster else "",
            studios=[studio_name],
            synopsis=item.get("overview") or "",
            url=f"https://www.themoviedb.org/{'movie' if media_type == 'movie' else 'tv'}/{item.get('tmdb_id')}",
            broadcast=broadcast,
        ))
    return records


def fetch_by_studio(studio_name: str) -> tuple[list[dict], str]:
    """Popular movies and TV from ``studio_name``, trying TMDB then AniList.

    TMDB is primary — it's the mechanism proven working for the equivalent
    MCU-lineup feature, covers movies AND TV in one path (AniList's ANIME
    type technically covers both, but a full anime-format film like
    Chainsaw Man: Assassins Arc showing up depends on it actually ranking
    within AniList's own popularity ordering — TMDB's own discover, split by
    media type, doesn't have that dependency). AniList stays as a fallback:
    real bugs in that path were fixed this round too (a nonexistent
    ``studio`` filter argument, replaced with the correct
    ``Studio(search:...) { media }`` query), so it's still worth trying
    second rather than dropped outright.

    Returns ``(records, provider_name)`` same as :func:`fetch_season`.
    Empty list on total failure — the caller renders "no results", not an
    error page.
    """
    for provider, fetch in (("tmdb", _fetch_tmdb_by_studio),
                            ("anilist", _fetch_anilist_by_studio)):
        try:
            records = fetch(studio_name)
            if records:
                return records, provider
        except Exception as exc:
            log.warning("Studio browse (%s) failed for %r: %s", provider, studio_name, exc)

    return [], "none"
