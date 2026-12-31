from __future__ import annotations

"""TMDB access: discovery, search, seasons, episodes, images, release dates."""

import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import requests

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

def is_produced_by_marvel(show_id):
    """Check if Marvel Studios is in production companies"""
    try:
        response = http.get(f"{config.TMDB_API_BASE}/tv/{show_id}", params={"api_key": config.TMDB_API_KEY}, timeout=5)
        response.raise_for_status()
        for company in response.json().get("production_companies", []):
            if "marvel studios" in company.get("name", "").lower():
                return True
        return False
    except Exception as e:
        log.error(f"Marvel check error: {e}")
        return False

@ttl_cache(ttl=7 * 24 * 3600, copy_result=False)
def get_imdb_id(tmdb_id):
    """A film's IMDb id. Never changes, so cached for a week."""
    if not tmdb_id:
        return None
    url = f"https://api.themoviedb.org/3/movie/{tmdb_id}"
    params = {"api_key": config.TMDB_API_KEY}
    response = http.get(url, params=params).json()
    return response.get("imdb_id")

def get_tmdb_poster_url(title):
    try:
        # Remove trailing year like " (2025)" or "2025"
        clean_title = re.sub(r"\s*\(?\d{4}\)?$", "", title).strip()

        url = f"{config.TMDB_API_BASE}/search/movie"
        params = {
            "api_key": config.TMDB_API_KEY,
            "query": clean_title,
            "include_adult": False
        }
        response = http.get(url, params=params)
        response.raise_for_status()
        data = response.json()

        if data["results"]:
            poster_path = data["results"][0].get("poster_path")
            if poster_path:
                return f"https://image.tmdb.org/t/p/w600_and_h900_bestv2{poster_path}"
        log.warning(f"No TMDb poster found for: '{clean_title}'")
        return config.NoImageFound
    except Exception as e:
        log.error(f"TMDb API error for '{title}': {e}")
        return config.NoImageFound

@lru_cache(maxsize=500)
def is_anime_show(tmdb_id, media_type="tv"):
    """True when TMDB describes this title as anime.

    Definition: the Animation genre (id 16) combined with a Japanese origin —
    either ``JP`` in origin_country or an original language of ``ja``.

    Delegates to :func:`get_media_profile`, which fetches and caches the exact
    same ``/tv/{id}`` (or ``/movie/{id}``) payload this used to request on its
    own — the two were making an identical duplicate HTTP call every time
    Episode Details opened a show for the first time. One fetch now answers
    both questions.

    Returns None when the lookup fails, letting callers keep whatever value the
    sheet already holds rather than guessing.
    """
    profile = get_media_profile(tmdb_id, media_type)
    return profile.is_anime if profile else None


@ttl_cache(copy_result=False)
def get_media_genres(tmdb_id, media_type="tv"):
    """Return a show's/movie's TMDB genre names as a tuple (cached).

    One request per title; cached so repeated calls (heatmap, Up Next) are free.
    Returns an empty tuple on any failure, so callers can treat "no genres" and
    "lookup failed" identically.
    """
    kind = "movie" if str(media_type).lower() == "movie" else "tv"
    data = http.get_json(
        f"{config.TMDB_API_BASE}/{kind}/{int(tmdb_id)}",
        params={"api_key": config.TMDB_API_KEY},
    )
    if not data:
        return ()
    return tuple(g["name"] for g in data.get("genres", []) if g.get("name"))


@dataclass(frozen=True)
class MediaProfile:
    """One title's genre/decade/network/runtime facts, from a single cached
    TMDB details call.

    Backs two unrelated features that would otherwise each fetch overlapping
    data: the genre/decade/network breakdown in My Stats, and the watch-time
    calculator in Episode Details. One call, one cache entry, both readers.
    """

    name: str = ""
    media_type: str = "tv"          # "tv" | "movie"
    genres: tuple[str, ...] = ()
    network: str | None = None      # tv only
    first_year: int | None = None
    status: str | None = None       # tv only: "Ended", "Returning Series", ...
    number_of_episodes: int | None = None   # tv only
    number_of_seasons: int | None = None    # tv only
    episode_runtime_minutes: float | None = None  # tv: per episode; movie: total
    is_anime: bool | None = None    # None only if the lookup itself failed


def _year_from(date_str: str | None) -> int | None:
    try:
        return int(str(date_str)[:4])
    except (TypeError, ValueError):
        return None


@ttl_cache(ttl=7 * 24 * 3600)  # genres/network/runtime barely ever change
def get_media_profile(tmdb_id, media_type: str = "tv") -> MediaProfile | None:
    """Everything :class:`MediaProfile` needs, in one request.

    Returns ``None`` on any failure — callers already treat a missing profile
    as "skip this title" rather than a fatal error, matching every other
    best-effort lookup in this app.
    """
    kind = "movie" if str(media_type).lower() == "movie" else "tv"
    data = http.get_json(
        f"{config.TMDB_API_BASE}/{kind}/{int(tmdb_id)}",
        params={"api_key": config.TMDB_API_KEY},
    )
    if not data:
        return None

    genres = tuple(g["name"] for g in data.get("genres", []) if g.get("name"))
    genre_ids = {g.get("id") for g in data.get("genres", [])}
    origin = data.get("origin_country", []) or []
    language = (data.get("original_language") or "").lower()
    is_anime = bool(16 in genre_ids and ("JP" in origin or language == "ja"))

    if kind == "movie":
        return MediaProfile(
            name=data.get("title", ""), media_type="movie", genres=genres,
            first_year=_year_from(data.get("release_date")),
            episode_runtime_minutes=data.get("runtime"),
            is_anime=is_anime,
        )

    networks = data.get("networks") or []
    runtimes = data.get("episode_run_time") or []
    return MediaProfile(
        name=data.get("name", ""), media_type="tv", genres=genres,
        network=networks[0]["name"] if networks and networks[0].get("name") else None,
        first_year=_year_from(data.get("first_air_date")),
        status=data.get("status"),
        number_of_episodes=data.get("number_of_episodes"),
        number_of_seasons=data.get("number_of_seasons"),
        episode_runtime_minutes=(sum(runtimes) / len(runtimes)) if runtimes else None,
        is_anime=is_anime,
    )


@ttl_cache(ttl=7 * 24 * 3600, copy_result=False)
def get_alternative_titles(tmdb_id, media_type: str = "tv") -> tuple[str, ...]:
    """Other names a title goes by (romaji "Shingeki no Kyojin" for Attack on
    Titan, a working title, a country's name for it). Empty on failure."""
    kind = "movie" if str(media_type).lower() == "movie" else "tv"
    data = http.get_json(
        f"{config.TMDB_API_BASE}/{kind}/{int(tmdb_id)}/alternative_titles",
        params={"api_key": config.TMDB_API_KEY},
    )
    if not data:
        return ()
    rows = data.get("results") if kind == "tv" else data.get("titles")
    return tuple(dict.fromkeys(str(r.get("title") or "").strip() for r in rows or []
                               if str(r.get("title") or "").strip()))


MARVEL_STUDIOS_COMPANY_ID = 420   # kept for reference; NOT used as the discover
                                  # filter any more — see get_mcu_lineup()

#: TMDB's own community-curated keyword for genuine Sacred-Timeline MCU
#: content — verified directly against TMDB's keyword page before using it:
#: its TV results are exactly Loki, WandaVision, Secret Invasion, Moon
#: Knight, Wonder Man, Ironheart and the like, with none of the noise that
#: `with_companies=420` let through (see below).
MCU_KEYWORD_ID = 180547

#: TMDB TV genre id for children's/preschool content — added after
#: `with_companies=420` returned Disney Junior preschool spin-offs
#: ("Spidey and His Amazing Friends", "Marvel's Avengers: Mightiest
#: Friends") that are Marvel-branded but not Sacred-Timeline MCU story
#: content. Excluded outright rather than relying on a title-keyword match,
#: since a title pattern is easy to miss and this genre tag isn't.
_KIDS_GENRE_ID = 10762

#: Behind-the-scenes/clip content Marvel Studios also releases under the same
#: TMDB company id — not story content, so excluded from the phase lineup.
#: Behind-the-scenes/clip/companion content that can still slip through even
#: a keyword-tagged search — spotted in real results returned by the old
#: company-based query (LEGO specials, Marvel One-Shots, in-universe web
#: content, a companion podcast, placeholder "Untitled" announcements too
#: vague to be worth a chip).
_MCU_NON_CANON_TITLE_MARKERS = (
    "assembled", "legends", "declassified", "1 minute", "lego",
    "one-shot", "one shot", "newsfront", "podcast", "untitled",
)


def _looks_non_canon(name: str, genre_ids: list[int]) -> bool:
    genre_ids = genre_ids or []
    if 99 in genre_ids:              # TMDB genre id 99 = Documentary
        return True
    if _KIDS_GENRE_ID in genre_ids:  # preschool spin-offs, not MCU story content
        return True
    lowered = (name or "").lower()
    return any(marker in lowered for marker in _MCU_NON_CANON_TITLE_MARKERS)


@ttl_cache(ttl=config.MCU_LINEUP_REFRESH_DAYS * 24 * 3600)
def get_mcu_lineup() -> tuple[dict, ...] | None:
    """New Sacred-Timeline MCU titles TMDB knows about, chronological.

    Backs the MCU Phases widget's "notice new titles on its own" behaviour.

    Filters on TMDB's own curated ``MCU_KEYWORD_ID`` keyword rather than
    ``with_companies=420``. The company filter looked like the obvious
    choice, but "credited to Marvel Studios" turned out to sweep in decades
    of unrelated content sharing that credit — 1990s Marvel cartoons
    (X-Men: Evolution, Spider-Man Unlimited), Disney Junior preschool
    spin-offs, old Marvel One-Shot shorts, LEGO specials, even a companion
    podcast. The keyword is community-maintained specifically for "this is
    actually Sacred-Timeline MCU content" and was verified directly against
    TMDB's own keyword page before switching to it — its results are
    exactly the real thing (Loki, WandaVision, Wonder Man, Ironheart, ...)
    with none of that noise.

    Scoped to roughly the last year onward: this call exists to catch
    something NEW, not to re-walk two decades of already-known history —
    the static phase data already covers that — and a tighter window is
    one more filter against old, keyword-mistagged stragglers.

    Returns ``None`` on failure so the caller can fall back to the static
    phase data rather than showing an empty or broken widget.
    """
    items: list[dict] = []
    since = (datetime.now(timezone.utc) - timedelta(days=365)).strftime("%Y-%m-%d")
    try:
        for kind, date_field in (("movie", "release_date"), ("tv", "first_air_date")):
            page = 1
            while True:
                data = http.get_json(
                    f"{config.TMDB_API_BASE}/discover/{kind}",
                    params={
                        "api_key": config.TMDB_API_KEY,
                        "with_keywords": MCU_KEYWORD_ID,
                        f"{date_field}.gte": since,
                        "sort_by": f"{date_field}.asc",
                        "page": page,
                    },
                )
                if not data or not data.get("results"):
                    break
                for entry in data["results"]:
                    name = entry.get("title") or entry.get("name") or ""
                    if not name or _looks_non_canon(name, entry.get("genre_ids") or []):
                        continue
                    raw_date = entry.get(date_field)
                    items.append({
                        "name": name,
                        "media_type": "movie" if kind == "movie" else "tv",
                        "tmdb_id": entry.get("id"),
                        "year": _year_from(raw_date),
                        "release_date": raw_date or "",
                        "confirmed": bool(raw_date),
                    })
                if page >= (data.get("total_pages") or 1):
                    break
                page += 1
    except Exception as exc:
        log.warning("Couldn't fetch the live MCU lineup: %s", exc)
        return None

    items.sort(key=lambda i: i["release_date"] or "9999")
    return tuple(items)


@ttl_cache(ttl=30 * 24 * 3600)  # a studio's real TMDB company id never changes
def resolve_company_id(company_name: str) -> int | None:
    """A production company's numeric TMDB id, resolved at runtime via
    TMDB's own company-search endpoint rather than a hardcoded id.

    Hardcoding ids is brittle in a way that's easy to get wrong silently:
    "Toei" alone could plausibly resolve to either Toei Animation (the anime
    studio) or Toei Company (its live-action/tokusatsu parent — Super
    Sentai, Kamen Rider), which are two different real TMDB company records.
    Resolving by exact name at call time, cached long-term since a studio's
    id is effectively permanent, self-corrects if TMDB ever merges or
    renumbers a record rather than silently pointing at the wrong one
    forever.
    """
    data = http.get_json(
        f"{config.TMDB_API_BASE}/search/company",
        params={"api_key": config.TMDB_API_KEY, "query": company_name},
    )
    results = (data or {}).get("results") or []
    return results[0]["id"] if results else None


def get_studio_lineup(studio_name: str) -> tuple[dict, ...] | None:
    """Popular movies and TV from ``studio_name``, chronological by
    popularity, via TMDB discover — the same mechanism
    :func:`get_mcu_lineup` uses, which is the one that's actually confirmed
    working. A narrow, recently-founded studio (MAPPA: 2011; the others are
    all single-purpose anime houses) doesn't carry the "decades of
    unrelated licensed content sharing one company credit" problem that
    made ``with_companies`` unusable for "Marvel Studios" specifically —
    see :func:`get_mcu_lineup`'s docstring. Movies and TV are fetched
    separately and combined, since TMDB has no single "anime" media type
    the way AniList does.

    Returns ``None`` if the studio can't be resolved or on total failure.
    """
    full_name = {"Toei": "Toei Animation", "Ufotable": "ufotable"}.get(studio_name, studio_name)
    try:
        company_id = resolve_company_id(full_name)
        if not company_id:
            return None

        items: list[dict] = []
        for kind in ("movie", "tv"):
            data = http.get_json(
                f"{config.TMDB_API_BASE}/discover/{kind}",
                params={
                    "api_key": config.TMDB_API_KEY,
                    "with_companies": company_id,
                    "sort_by": "popularity.desc",
                },
            )
            for entry in (data or {}).get("results") or []:
                name = entry.get("title") or entry.get("name") or ""
                if not name:
                    continue
                date_field = "release_date" if kind == "movie" else "first_air_date"
                items.append({
                    "name": name,
                    "media_type": kind,
                    "tmdb_id": entry.get("id"),
                    "year": _year_from(entry.get(date_field)),
                    "vote_average": entry.get("vote_average"),
                    "overview": entry.get("overview") or "",
                    "poster_path": entry.get("poster_path") or "",
                    "release_date": entry.get(date_field) or "",
                })
    except Exception as exc:
        log.warning("Couldn't fetch TMDB studio lineup for %r: %s", studio_name, exc)
        return None

    items.sort(key=lambda i: i.get("vote_average") or 0, reverse=True)
    return tuple(items) if items else None


def get_tmdb_id_from_name(name):
    def normalize(text):
        return re.sub(r'[^a-z0-9]', '', text.lower())

    name_norm = normalize(name)
    url = f"{config.TMDB_API_BASE}/search/tv?api_key={config.TMDB_API_KEY}&query={name}"
    try:
        r = http.get(url, timeout=5)
        r.raise_for_status()
        results = r.json().get('results', [])

        # Prefer exact match with higher season count and earlier air date
        exact_matches = [res for res in results if normalize(res.get("name", "")) == name_norm]
        preferred = sorted(exact_matches or results, key=lambda x: (
            -(x.get("number_of_seasons") or 0),
            x.get("first_air_date") or "9999-99-99"
        ))
        return preferred[0].get("id") if preferred else None
    except Exception as e:
        log.error(f"❌ TMDB ID fetch error: {e}")
    return None

@lru_cache(maxsize=1000)
def get_tv_network_logo(tmdb_id):
    try:
        url = f"{config.TMDB_API_BASE}/tv/{tmdb_id}?api_key={config.TMDB_API_KEY}"
        r = http.get(url, timeout=5)
        if r.ok:
            data = r.json()
            networks = data.get('networks', [])
            if networks and networks[0].get('logo_path'):
                logo_url = f"https://image.tmdb.org/t/p/w92{networks[0]['logo_path']}"
                return logo_url
    except Exception as e:
        log.error(f"⚠️ Failed to fetch network logo: {e}")
    return None

@lru_cache(maxsize=1000)
def cached_israeli_release_date(movie_id):
    try:
        url = f"{config.TMDB_API_BASE}/movie/{movie_id}/release_dates?api_key={config.TMDB_API_KEY}"
        r = http.get(url, timeout=5)
        if r.ok:
            data = r.json().get("results", [])
            for entry in data:
                if entry.get("iso_3166_1") == "IL":
                    releases = entry.get("release_dates", [])
                    if releases:
                        return releases[0].get("release_date", "")[:10]
    except:
        pass
    return None

def get_rt_slug_from_tmdb(tmdb_id):
    try:
        tmdb_url = f"https://www.themoviedb.org/movie/{tmdb_id}"
        r = http.get(tmdb_url, timeout=5)
        if r.status_code == 200:
            # It will redirect to the proper URL like /movie/299536-avengers-infinity-war
            final_url = r.url
            match = re.search(r'movie/\d+-(.+)', final_url)
            if match:
                slug = match.group(1)
                return slug.replace('-', '_')
    except Exception as e:
        log.error(f"❌ TMDB slug fetch error: {e}")
    return None

def discover_all_new_shows(network_id, start_date, end_date):
    """Discover shows with first_air_date in range"""
    shows = []
    page = 1
    while True:
        try:
            params = {
                "api_key": config.TMDB_API_KEY,
                "with_networks": network_id,
                "language": "en-US",
                "sort_by": "popularity.desc",
                "page": page,
                "first_air_date.gte": start_date.strftime("%Y-%m-%d"),
                "first_air_date.lte": end_date.strftime("%Y-%m-%d"),
            }
            response = http.get(f"{config.TMDB_API_BASE}/discover/tv", params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            shows.extend(data.get("results", []))
            
            if page >= data.get("total_pages", 1):
                break
            page += 1
        except Exception as e:
            log.error(f"Discover error: {e}")
            break
    return shows

def discover_returning_shows(network_id, max_pages=config.UPCOMING_TV_SHOWS_FETCH_PAGES):
    """Fetch shows marked as 'Returning Series'"""
    shows = []
    for page in range(1, max_pages + 1):
        params = {
            "api_key": config.TMDB_API_KEY,
            "with_networks": network_id,
            "with_status": 0,  # 0 = Returning Series
            "page": page
        }
        response = http.get(f"{config.TMDB_API_BASE}/discover/tv", params=params)
        shows.extend(response.json().get("results", []))
    return shows

# fetch_mcu_movies() was removed here (genuinely dead). Need MCU movie data
# for the MCU Phases widget? Use get_mcu_lineup() (filters by the curated
# keyword 180547, not company id — company 420 sweeps in decades of unrelated
# Marvel-branded content).
#
# fetch_marvel_movies_tmdb_only() below is a DIFFERENT case and is RESTORED:
# it was removed in the same cleanup on the belief it was never called, but
# the 🎬 Movie Box Office panel's "Marvel" filter calls it
# (callbacks/boxoffice.py), so ticking Marvel raised AttributeError. Box
# office wants every Marvel film with real box office (vote_count >= 100
# drops the cartoons/specials/shorts the company filter otherwise returns),
# plus the pre-MCU films in config.PRE_MCU_MOVIE_IDS. Restored verbatim from
# the "2. TV Calendar post xlsx" archive. Do NOT use it for MCU Phases.
def fetch_marvel_movies_tmdb_only(pages=5):
    """Fetch Marvel movies from TMDB only (no Box Office Mojo data)"""
    company_id = 420  # Marvel Studios ID
    # 5 discover pages + ~22 pre-MCU lookups ran one after another; they are
    # independent, so they now run side by side (results are merged in order).
    def page_movies(page):
        url = f"{config.TMDB_API_BASE}/discover/movie"
        params = {
            "api_key": config.TMDB_API_KEY,
            "with_companies": company_id,
            "sort_by": "release_date.desc",
            "language": "en-US",
            "page": page
        }
        try:
            response = http.get(url, params=params, timeout=10)
            if response.status_code == 200:
                results = response.json().get("results", [])
                # Filter out unwanted titles and movies without significant vote counts
                return [
                    movie for movie in results
                    if not (
                        movie.get('title', '').lower().startswith('marvel studios assembled') or
                        'marvel one-shot' in movie.get('title', '').lower() or
                        movie.get('vote_count', 0) < 100
                    )
                ]
        except Exception as e:
            log.error(f"Error fetching Marvel movies from TMDB: {e}")
        return []

    def pre_mcu(item):
        title, movie_id = item
        try:
            response = http.get(f"{config.TMDB_API_BASE}/movie/{movie_id}",
                                params={"api_key": config.TMDB_API_KEY}, timeout=5)
            if response.status_code == 200:
                movie_data = response.json()
                if not (
                    movie_data.get('title', '').lower().startswith('marvel studios assembled') or
                    'marvel one-shot' in movie_data.get('title', '').lower()
                ):
                    return [movie_data]
        except Exception as e:
            log.error(f"Error fetching pre-MCU movie {title}: {e}")
        return []

    all_movies = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for batch in pool.map(page_movies, range(1, pages + 1)):
            all_movies.extend(batch)
        for batch in pool.map(pre_mcu, config.PRE_MCU_MOVIE_IDS.items()):
            all_movies.extend(batch)

    # Sort all movies by release date descending
    all_movies.sort(key=lambda m: m.get('release_date', ''), reverse=True)
    return all_movies


def get_movie_details(movie_id):
    """Fetch full movie details to get budget and revenue"""
    url = f"{config.TMDB_API_BASE}/movie/{movie_id}"
    params = {'api_key': config.TMDB_API_KEY}
    try:
        response = http.get(url, params=params, timeout=5).json()
        
        # Get budget and revenue
        budget = response.get('budget', 0)
        revenue = response.get('revenue', 0)
        
        # Skip movies with no budget or revenue
        if budget == 0 or revenue == 0:
            return None

        title = response.get('title', 'Unknown')
        release_date = response.get('release_date', 'Unknown')
        
        # Exclude non-MCU films like documentaries or specials
        if "documentary" in [genre['name'].lower() for genre in response.get('genres', [])] or "special" in title.lower():
            return None

        # Calculate ROI (Return on Investment)
        roi = ((revenue - budget) / budget * 100) if budget > 0 else 0

        return {
            'title': title,
            'release_date': release_date[:4] if release_date != 'Unknown' else 'Unknown',
            'budget': budget,
            'revenue': revenue,
            'profit': revenue - budget,
            'roi': roi,
            'poster_path': response.get('poster_path', ''),
            'id': movie_id
        }
    except Exception as e:
        log.error(f"Error fetching movie details for ID {movie_id}: {e}")
        return None

def get_tmdb_matches(movie_name, max_results=8):
    url = f"{config.TMDB_API_BASE}/search/movie"
    params = {
        "api_key": config.TMDB_API_KEY,
        "query": movie_name,
        "include_adult": False,
        "language": "en-US"  # Changed from region to language filter
    }
    
    try:
        response = http.get(url, params=params, timeout=10)
        response.raise_for_status()  # Check for HTTP errors
        data = response.json()
                
        results = data.get("results", [])
        
        # Simple relevance sorting
        sorted_results = sorted(results,
            key=lambda x: (
                -x.get('popularity', 0),
                -x.get('vote_count', 0)
            ),
            reverse=False
        )
        
        # Basic deduplication (keep first occurrence)
        seen = set()
        unique_results = []
        for movie in sorted_results:
            title = movie.get('title', '').lower()
            if title not in seen:
                seen.add(title)
                unique_results.append(movie)
        
        return unique_results[:max_results]
        
    except Exception as e:
        log.error(f"TMDB search error: {str(e)}")
        return []

@ttl_cache()
def fetch_tmdb_season_episodes(tmdb_id, season_num):
    url = f"{config.TMDB_API_BASE}/tv/{tmdb_id}/season/{season_num}"
    params = {"api_key": config.TMDB_API_KEY}
    resp = http.get(url, params=params, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    episodes = data.get("episodes", [])
    return [
        {
            "Episode": ep.get("episode_number"),
            "Title": ep.get("name"),
            "Air Date": ep.get("air_date"),
            "Season": season_num,
            "Overview": ep.get("overview"),
            "Rating": ep.get("vote_average"),
        }
        for ep in episodes
    ]

@ttl_cache(copy_result=False)
def fetch_movie_release_date(tmdb_id):
    url = f"{config.TMDB_API_BASE}/movie/{tmdb_id}"
    params = {"api_key": config.TMDB_API_KEY}
    try:
        resp = http.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        return data.get("release_date")  # Format: YYYY-MM-DD
    except Exception as e:
        log.error(f"Failed to fetch movie {tmdb_id}: {e}")
        return None

def get_israel_release_date(movie_id: str, tmdb_api_key: str, session: requests.Session) -> str | None:
    """
    Fetches the first Israeli ("IL") release_date for the given TMDb movie_id.
    Returns a YYYY-MM-DD string if found, else None.
    """
    try:
        url = f"https://api.themoviedb.org/3/movie/{movie_id}/release_dates"
        params = {"api_key": tmdb_api_key}
        r = http.get(url, params=params, timeout=5)
        r.raise_for_status()
        data = r.json().get("results", [])
        for entry in data:
            if entry.get("iso_3166_1") == "IL":
                releases = entry.get("release_dates", [])
                if releases:
                    return releases[0].get("release_date", "")[:10]
        return None
    except Exception as e:
        log.error(f"[func.get_israel_release_date] Error: {e}")
        return None

def get_tmdb_id(query_title: str, tmdb_api_key: str, session: requests.Session) -> str | None:
    """
    Searches TMDb for query_title. Returns the first TMDb ID found, or None if not found.
    """
    try:
        url = f"{config.TMDB_API_BASE}/search/movie"
        params = {
            "api_key": tmdb_api_key,
            "query": query_title,
            "language": "en-US",
            "page": 1
        }
        r = http.get(url, params=params, timeout=5)
        r.raise_for_status()
        results = r.json().get("results", [])
        return results[0].get("id") if results else None
    except Exception as e:
        log.error(f"[func.get_tmdb_id] Error: {e}")
        return None

def get_tmdb_trailer_url(tmdb_id: str, tmdb_api_key: str, session: requests.Session, search_type="trailer") -> str | None:
    """
    Fetches TMDb videos for tmdb_id, filters by type (trailer/teaser) & site==“YouTube”,
    official uploads only (studio / distributor channels, not fan re-uploads).
    Returns YouTube watch URL if found, else None.
    """
    try:
        url = f"https://api.themoviedb.org/3/movie/{tmdb_id}/videos"
        params = {"api_key": tmdb_api_key, "language": "en-US"}
        r = http.get(url, params=params, timeout=5)
        r.raise_for_status()
        videos = r.json().get("results", [])
        for v in videos:
            if (v.get("type", "").lower() == search_type and v.get("site", "").lower() == "youtube"
                    and v.get("official") is True):
                key = v.get("key")
                if key:
                    return f"https://www.youtube.com/watch?v={key}"
        return None
    except Exception as e:
        log.error(f"[func.get_tmdb_trailer_url] Error: {e}")
        return None
