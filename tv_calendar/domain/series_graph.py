"""Episode ratings for the 📊 Ratings window, Series Graph style.

TMDB gives the show (poster, backdrop, genres, years) and every episode (name,
overview, still, runtime, its own score and vote count). IMDb gives the scores
people know: from the local IMDb index when it has been built (rating *and*
vote count), otherwise from OMDb (rating only, one call per season).

Both sources are kept per episode, so the window can switch between them
without another fetch.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any

from .. import config
from ..api import imdb_ratings
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

IMG = "https://image.tmdb.org/t/p"

#: (label, lowest rating, background, text colour), best first. A rating is
#: rounded to one decimal before it is placed, like Series Graph does.
CATEGORIES: tuple[tuple[str, float, str, str], ...] = (
    ("Absolute Cinema", 9.7, "#1f6fd6", "#ffffff"),
    ("Awesome", 9.0, "#17663a", "#ffffff"),
    ("Great", 8.0, "#2fa84f", "#ffffff"),
    ("Good", 7.0, "#f2c230", "#1f1a00"),
    ("Average", 6.0, "#ef8a24", "#ffffff"),
    ("Bad", 5.0, "#dc3b34", "#ffffff"),
    ("Garbage", float("-inf"), "#7b3fa0", "#ffffff"),
)


def category(rating: float | None) -> tuple[str, str, str] | None:
    """``(label, background, text colour)`` for a rating, or None when unrated."""
    if rating is None:
        return None
    try:
        value = round(float(rating), 1)
    except (TypeError, ValueError):
        return None
    for label, low, background, text in CATEGORIES:
        if value >= low:
            return label, background, text
    return None


def mean(values) -> float | None:
    values = [float(v) for v in values if v is not None]
    return round(sum(values) / len(values), 2) if values else None


def runtime_label(minutes: int | float | None) -> str:
    """``2d 22h 32m`` / ``5h 10m`` / ``45m`` (empty for nothing)."""
    minutes = int(minutes or 0)
    if minutes <= 0:
        return ""
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{mins}m")
    return " ".join(parts)


def _tmdb(path: str, **params) -> dict | None:
    return http.get_json(f"{config.TMDB_API_BASE}{path}",
                         params={"api_key": config.TMDB_API_KEY, **params})


def _int(value) -> int | None:
    try:
        return int(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _float(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number


@ttl_cache(ttl=6 * 3600)
def omdb_title(imdb_id: str) -> dict:
    """OMDb's record for one title (overall IMDb rating, votes, other scores)."""
    if not imdb_id or not config.OMDB_API_KEY:
        return {}
    data = http.get_json("https://www.omdbapi.com/",
                         params={"i": imdb_id, "apikey": config.OMDB_API_KEY})
    return data if isinstance(data, dict) and data.get("Response") == "True" else {}


def _years(details: dict) -> str:
    first = (details.get("first_air_date") or "")[:4]
    last = (details.get("last_air_date") or "")[:4]
    if not first:
        return ""
    ended = (details.get("status") or "") in ("Ended", "Canceled")
    if ended and last and last != first:
        return f"{first} - {last}"
    if ended:
        return first
    return f"{first} - "


def _imdb_lookup(imdb_id: str | None, seasons: list[int]) -> tuple[dict, str]:
    """``{(season, episode): EpisodeRating}`` and where it came from."""
    if not imdb_id or config.RATINGS_SOURCE == "tmdb":
        return {}, "none"
    index = imdb_ratings.dataset_index
    if index.exists():
        found = index.ratings_for_series(imdb_id)
        if found:
            return found, "dataset"
    if config.OMDB_API_KEY and seasons:
        found: dict = {}
        with ThreadPoolExecutor(max_workers=min(8, len(seasons))) as pool:
            for part in pool.map(lambda n: imdb_ratings.omdb_season_ratings(imdb_id, n), seasons):
                found.update(part or {})
        if found:
            return found, "omdb"
    return {}, "none"


@ttl_cache(ttl=6 * 3600)
def show_graph(tmdb_id: int) -> dict | None:
    """Everything the ratings grid shows for one TV show, or None if TMDB has
    no such show."""
    details = _tmdb(f"/tv/{int(tmdb_id)}", append_to_response="external_ids")
    if not details or not details.get("id"):
        return None

    numbers = sorted(
        int(s["season_number"]) for s in details.get("seasons") or []
        if (s.get("season_number") or 0) > 0 and (s.get("episode_count") or 0) > 0
    )
    seasons: dict[int, dict] = {}
    if numbers:
        with ThreadPoolExecutor(max_workers=min(8, len(numbers))) as pool:
            for number, data in zip(numbers, pool.map(
                    lambda n: _tmdb(f"/tv/{int(tmdb_id)}/season/{n}"), numbers)):
                if data:
                    seasons[number] = data

    imdb_id = (details.get("external_ids") or {}).get("imdb_id") or None
    imdb, imdb_source = _imdb_lookup(imdb_id, numbers)

    today = date.today().isoformat()
    default_runtime = next(iter(details.get("episode_run_time") or []), None)
    episodes: list[dict[str, Any]] = []
    for number in numbers:
        for ep in (seasons.get(number) or {}).get("episodes") or []:
            e = _int(ep.get("episode_number"))
            if not e:
                continue
            air = ep.get("air_date") or ""
            found = imdb.get((number, e))
            imdb_rating = found.rating if found else None
            tmdb_votes = _int(ep.get("vote_count")) or 0
            tmdb_rating = _float(ep.get("vote_average")) if tmdb_votes else None
            if (not air or air > today) and imdb_rating is None:
                continue  # not out yet
            still = ep.get("still_path")
            episodes.append({
                "s": number, "e": e,
                "name": ep.get("name") or f"Episode {e}",
                "overview": (ep.get("overview") or "").strip(),
                "still": f"{IMG}/w300{still}" if still else "",
                "air": air,
                "runtime": _int(ep.get("runtime")) or default_runtime or 0,
                "imdb": round(imdb_rating, 1) if imdb_rating is not None else None,
                "imdb_votes": found.votes if found else None,
                "tmdb": round(tmdb_rating, 1) if tmdb_rating else None,
                "tmdb_votes": tmdb_votes or None,
            })

    omdb = omdb_title(imdb_id) if imdb_id else {}
    poster = details.get("poster_path")
    backdrop = details.get("backdrop_path")
    tmdb_count = _int(details.get("vote_count")) or 0
    return {
        "kind": "tv",
        "tmdb_id": int(tmdb_id),
        "imdb_id": imdb_id,
        "title": details.get("name") or "",
        "years": _years(details),
        "genres": [g.get("name") for g in details.get("genres") or [] if g.get("name")],
        "poster": f"{IMG}/w342{poster}" if poster else "",
        "backdrop": f"{IMG}/w1280{backdrop}" if backdrop else "",
        "runtime": runtime_label(sum(ep["runtime"] or 0 for ep in episodes)),
        "imdb": {"rating": _float(omdb.get("imdbRating")), "votes": _int(omdb.get("imdbVotes"))},
        "tmdb": {"rating": round(_float(details.get("vote_average")) or 0, 1) if tmdb_count else None,
                 "votes": tmdb_count or None},
        "imdb_source": imdb_source,
        "episodes": episodes,
        "seasons": sorted({ep["s"] for ep in episodes}),
    }


def season_averages(graph: dict, source: str) -> dict[int, float | None]:
    """Mean rating per season for ``source`` ("imdb" or "tmdb")."""
    out: dict[int, list] = {}
    for ep in graph.get("episodes") or []:
        out.setdefault(ep["s"], []).append(ep.get(source))
    return {season: mean(values) for season, values in out.items()}


def has_source(graph: dict, source: str) -> bool:
    return any(ep.get(source) is not None for ep in graph.get("episodes") or [])


@ttl_cache(ttl=6 * 3600)
def movie_card(tmdb_id: int) -> dict | None:
    """A movie's scores: IMDb, TMDB, Rotten Tomatoes and Metacritic."""
    details = _tmdb(f"/movie/{int(tmdb_id)}", append_to_response="external_ids")
    if not details or not details.get("id"):
        return None
    imdb_id = details.get("imdb_id") or (details.get("external_ids") or {}).get("imdb_id")
    omdb = omdb_title(imdb_id) if imdb_id else {}
    others = {r.get("Source"): r.get("Value") for r in omdb.get("Ratings") or []}
    poster = details.get("poster_path")
    backdrop = details.get("backdrop_path")
    tmdb_count = _int(details.get("vote_count")) or 0
    return {
        "kind": "movie",
        "tmdb_id": int(tmdb_id),
        "imdb_id": imdb_id,
        "title": details.get("title") or "",
        "years": (details.get("release_date") or "")[:4],
        "genres": [g.get("name") for g in details.get("genres") or [] if g.get("name")],
        "poster": f"{IMG}/w342{poster}" if poster else "",
        "backdrop": f"{IMG}/w1280{backdrop}" if backdrop else "",
        "runtime": runtime_label(details.get("runtime")),
        "overview": (details.get("overview") or "").strip(),
        "imdb": {"rating": _float(omdb.get("imdbRating")), "votes": _int(omdb.get("imdbVotes"))},
        "tmdb": {"rating": round(_float(details.get("vote_average")) or 0, 1) if tmdb_count else None,
                 "votes": tmdb_count or None},
        "rotten": others.get("Rotten Tomatoes"),
        "metacritic": others.get("Metacritic"),
    }


# ---------------------------------------------------------------------------
# The local IMDb index (vote counts), built once in the background
# ---------------------------------------------------------------------------
_build_lock = threading.Lock()
_build_thread: threading.Thread | None = None


def index_status() -> str:
    """"ready", "building", or "missing"."""
    if imdb_ratings.dataset_index.exists():
        return "ready"
    if _build_thread is not None and _build_thread.is_alive():
        return "building"
    return "missing"


def ensure_imdb_index() -> str:
    """Start building the IMDb index in the background if it's missing (and
    allowed). Returns :func:`index_status` after the call."""
    global _build_thread
    if (not config.IMDB_INDEX_AUTO_BUILD or config.RATINGS_SOURCE == "tmdb"
            or imdb_ratings.dataset_index.exists()):
        return index_status()
    with _build_lock:
        if _build_thread is None or not _build_thread.is_alive():
            def build():
                try:
                    imdb_ratings.dataset_index.build()
                    show_graph.cache_clear()   # the next open gets vote counts
                except Exception as exc:       # network down, disk full, ...
                    log.warning("Couldn't build the IMDb ratings index: %s", exc)

            _build_thread = threading.Thread(target=build, name="imdb-index", daemon=True)
            _build_thread.start()
    return index_status()
