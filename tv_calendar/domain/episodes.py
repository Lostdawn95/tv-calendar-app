from __future__ import annotations

"""Episode/air-date discovery — the ``main.py`` variant.

Differs from :mod:`tv_calendar.domain.seasons` on purpose: it short-circuits when
TMDB already reports multiple seasons, reads its gap threshold from
``config.SEASON_GAP_THRESHOLD_DAYS`` (75), and relies on its caller having
already sorted. ``get_show_episode_details`` is the only consumer.
"""

import calendar
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta

from .. import config
from ..api import tmdb
from ..api.tmdb import get_tmdb_id_from_name, get_tv_network_logo
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

@ttl_cache(stale=config.CACHE_STALE_SECONDS)  # day-popup payload; rendered per click
def fetch_tmdb_releases_by_date(date_str):
    """
    Fetches Movies and TV Shows released on a specific date (YYYY-MM-DD).
    OPTIMIZED: Uses parallel execution for Discovery and Network Logo fetches.
    """
    def fetch_discovery(media_type):
        url = f"{config.TMDB_API_BASE}/discover/{media_type}"
        params = {
            "api_key": config.TMDB_API_KEY,
            "sort_by": "popularity.desc",
            "include_adult": "false"
        }
        if media_type == "movie":
            params["primary_release_date.gte"] = date_str
            params["primary_release_date.lte"] = date_str
        else:
            params["air_date.gte"] = date_str
            params["air_date.lte"] = date_str
            
        try:
            return http.get(url, params=params, timeout=3).json().get("results", [])[:10]
        except Exception:
            return []

    try:
        results = []
        
        # 1. Fetch Movies and TV Shows in parallel
        with ThreadPoolExecutor(max_workers=2) as executor:
            future_movies = executor.submit(fetch_discovery, "movie")
            future_tv = executor.submit(fetch_discovery, "tv")
            
            movies = future_movies.result()
            tv_shows = future_tv.result()

        # Format Movies (Fast, no extra calls)
        for m in movies:
            poster_path = m.get("poster_path")
            poster_url = f"https://image.tmdb.org/t/p/w92{poster_path}" if poster_path else None
            results.append({
                "title": m.get("title"),
                "type": "Movie",
                "overview": m.get("overview", ""),
                "rating": m.get("vote_average", "N/A"),
                "poster": poster_url,
                "network_logo": None
            })

        # 2. Fetch TV Network Logos in parallel (This removes the bottleneck)
        def process_tv_show(t):
            poster_path = t.get("poster_path")
            poster_url = f"https://image.tmdb.org/t/p/w92{poster_path}" if poster_path else None
            # Helper to get logo (cached in func.py usually, but parallelizing helps on cache miss)
            network_logo = get_tv_network_logo(t.get("id"))
            return {
                "title": t.get("name"),
                "type": "TV Show",
                "overview": t.get("overview", ""),
                "rating": t.get("vote_average", "N/A"),
                "poster": poster_url,
                "network_logo": network_logo
            }

        with ThreadPoolExecutor(max_workers=10) as executor:
            tv_results = list(executor.map(process_tv_show, tv_shows))
            results.extend(tv_results)

        return results
    except Exception as e:
        log.error(f"Error fetching date releases: {e}")
        return []

@ttl_cache(copy_result=False, stale=config.CACHE_STALE_SECONDS)  # returns a date or None
def get_latest_season_air_date(show_id):
    """Get air date of latest season's first episode"""
    try:
        # Get show details
        show_response = http.get(f"{config.TMDB_API_BASE}/tv/{show_id}", params={"api_key": config.TMDB_API_KEY}, timeout=5)
        show_response.raise_for_status()
        seasons = [s for s in show_response.json().get("seasons", []) if s.get("season_number", 0) > 0]
        
        if not seasons:
            return None
            
        # Get latest season
        latest_season = max(seasons, key=lambda x: x["season_number"])
        season_response = http.get(
            f"{config.TMDB_API_BASE}/tv/{show_id}/season/{latest_season['season_number']}",
            params={"api_key": config.TMDB_API_KEY},
            timeout=5
        )
        season_response.raise_for_status()
        episodes = season_response.json().get("episodes", [])
        
        if episodes and episodes[0].get("air_date"):
            return datetime.strptime(episodes[0]["air_date"], "%Y-%m-%d").date()
        return None
    except Exception as e:
        log.error(f"Season date error: {e}")
        return None

def fetch_upcoming_or_returning_shows(network_ids):
    """Main fetch function with two-tier multi-threading."""
    today = datetime.today().date()
    start_date = today + timedelta(days=config.UpcomingPreviousDaysFromToday)
    end_date   = today + timedelta(days=config.UpcomingAheadDaysFromToday)

    # 1) Fetch all networks in parallel
    def fetch_network_shows(network_id):
        try:
            if network_id == 420:  # Marvel special case
                base = tmdb.discover_all_new_shows(2739, start_date, end_date)
                base += tmdb.discover_returning_shows(2739)
                filtered = [s for s in base if tmdb.is_produced_by_marvel(s["id"])]
            else:
                base = tmdb.discover_all_new_shows(network_id, start_date, end_date)
                base += tmdb.discover_returning_shows(network_id)
                filtered = base

            # return tuples so we keep track of network_id later
            return [(s, network_id) for s in filtered]
        except Exception as e:
            log.error(f"Error fetching network {network_id}: {e}")
            return []

    # submit network fetches
    all_show_tuples = []
    with ThreadPoolExecutor(max_workers=config.NUMBER_OF_THREADS) as net_exec:
        net_futs = {net_exec.submit(fetch_network_shows, nid): nid for nid in network_ids}
        for fut in as_completed(net_futs):
            all_show_tuples.extend(fut.result())

    # 2) Process each (show, network_id) in parallel
    def process_show(args):
        show, network_id = args
        try:
            air_date = get_latest_season_air_date(show["id"])
            if not air_date or not (start_date <= air_date <= end_date):
                return None

            return {
                "id":          show["id"],
                "title":       show.get("name", "Untitled"),
                "air_date":    air_date.strftime("%Y-%m-%d"),
                "poster_path": show.get("poster_path"),
                "overview":    show.get("overview", "No description available"),
                "status":      "Returning" if air_date < today else "Upcoming",
                "network_id":  network_id
            }
        except Exception as e:
            log.error(f"Error processing show {show.get('id')} on network {network_id}: {e}")
            return None

    processed = []
    max_workers = min(32, len(all_show_tuples) or 1)
    with ThreadPoolExecutor(max_workers=max_workers) as show_exec:
        for result in show_exec.map(process_show, all_show_tuples):
            if result:
                processed.append(result)

    return processed

def infer_season_numbers(episodes, total_tmdb_seasons=1):
    """
    Detects if 'Season 1' should actually be split into multiple virtual seasons
    based on a gap in air dates (e.g., more than 90 days).
    Only triggers if TMDB officially reports only 1 season.
    """
    # === CRITICAL FIX ===
    # If TMDB already says there are multiple seasons, DO NOT infer anything.
    # Just copy the official Season/Episode to the Inferred fields and return.
    if total_tmdb_seasons > 1:
        return [
            {
                **ep,
                "Inferred Season": ep.get("Season"),
                "Inferred Episode": ep.get("Episode")
            }
            for ep in episodes
        ]
    
    # --- Logic for Single-Season Split starts here ---
    inferred = []
    prev_date = None
    inferred_season = 1
    inferred_episode = 1
    
    # Get threshold from config or default to 90 days
    threshold = getattr(config, 'SEASON_GAP_THRESHOLD_DAYS', 90)

    for ep in episodes:
        air_str = ep.get("Air Date")
        
        if air_str and air_str not in ["N/A", "Unknown"]:
            try:
                air_date = datetime.strptime(air_str, "%Y-%m-%d")

                if prev_date and (air_date - prev_date).days > threshold:
                    inferred_season += 1
                    inferred_episode = 1  # Restart episode count for the virtual season
                
                prev_date = air_date
            except Exception as e:
                log.warning(f"⚠️ Could not parse air date '{air_str}': {e}")

        inferred.append({
            **ep, 
            "Inferred Season": inferred_season, 
            "Inferred Episode": inferred_episode
        })
        inferred_episode += 1

    return inferred

@ttl_cache(stale=config.CACHE_STALE_SECONDS)  # list of dicts; apply_smart_season_numbering rewrites them
def get_show_episode_details(tmdb_id):
    """Fetches all episodes, detects Anime, and applies the Smart Split logic."""
    episodes = []
    try:
        # 1) Get main show info to check for Anime and get the official TMDB season count
        show_url = f"{config.TMDB_API_BASE}/tv/{tmdb_id}?api_key={config.TMDB_API_KEY}&append_to_response=seasons"
        r = http.get(show_url, timeout=6)
        r.raise_for_status()
        show_data = r.json()
        
        # Improved anime detection (preserved from your code)
        origin_country = show_data.get("origin_country", [])
        original_language = show_data.get("original_language", "")
        genre_ids = show_data.get("genre_ids", [])
        is_anime = (16 in genre_ids) and ("JP" in origin_country or original_language == "ja")

        # Get official season count (excluding Season 0/Specials)
        valid_seasons = [s for s in show_data.get("seasons", []) if s.get("season_number", 0) > 0]
        tmdb_season_count = len(valid_seasons)

        # 2) Threaded fetch for each season
        def fetch_season(season_number):
            season_url = f"{config.TMDB_API_BASE}/tv/{tmdb_id}/season/{season_number}?api_key={config.TMDB_API_KEY}"
            try:
                sr = http.get(season_url, timeout=6)
                sr.raise_for_status()
                season_data = sr.json()
                return season_data.get("episodes", []), season_number
            except Exception as e:
                log.error(f"❌ Season {season_number} fetch failed: {e}")
                return [], season_number

        with ThreadPoolExecutor(max_workers=min(32, os.cpu_count() + 4)) as executor:
            futures = [executor.submit(fetch_season, s.get("season_number")) for s in valid_seasons]
            for future in futures:
                season_eps, season_number = future.result()
                for ep in season_eps:
                    ep_data = {
                        "Season": season_number,
                        "Episode": ep.get("episode_number"),
                        "Title": ep.get("name"),
                        "Air Date": ep.get("air_date") or "Unknown",
                        "Overview": ep.get("overview") or "",
                        "Rating": ep.get("vote_average"),
                        "Runtime": ep.get("runtime"),  # minutes; may be None if unaired
                        "IsAnime": is_anime  # Keep your anime flag
                    }
                    episodes.append(ep_data)

        # 3) Sort by air date so the gap detection works correctly
        episodes = sorted(episodes, key=lambda x: (x["Air Date"] if x["Air Date"] != "Unknown" else "9999-99-99"))

        # 4) ✅ Apply inferred logic using the pre-calculated TMDB season count
        # This is where 'Season 1' split into 'Season 2' happens if total_tmdb_seasons == 1
        episodes = infer_season_numbers(episodes, total_tmdb_seasons=tmdb_season_count)

    except Exception as e:
        log.error(f"❌ Error fetching episodes for TMDB ID {tmdb_id}: {e}")

    return episodes

def find_next_episode_number(show_name, air_day_name):
    try:
        tmdb_id = get_tmdb_id_from_name(show_name)
        if not tmdb_id:
            return None

        episodes = get_show_episode_details(tmdb_id)
        if not episodes:
            return None

        # Calculate next airing date
        today = date.today()
        today_idx = today.weekday()
        target_idx = list(calendar.day_name).index(air_day_name)
        days_until = (target_idx - today_idx) % 7
        days_until = 7 if days_until == 0 else days_until
        next_air_date = today + timedelta(days=days_until)

        # Find the episode that airs on this date
        for ep in episodes:
            air_date_str = ep.get("Air Date")
            if air_date_str and air_date_str != "Unknown":
                try:
                    ep_date = datetime.strptime(air_date_str, "%Y-%m-%d").date()
                    if abs((ep_date - next_air_date).days) <= 1:
                        # Use inferred episode number if available
                        return ep.get("Inferred Episode", ep.get("Episode"))
                except:
                    continue
        return None
    except:
        return None

def safe_parse(date_str):
    try:
        return datetime.strptime(date_str, "%Y-%m-%d")
    except:
        return None

def get_show_air_dates(show_name):
    cleaned_name = re.sub(r'\bS\d{1,2}\b|Season\s\d+', '', show_name, flags=re.IGNORECASE).strip()

    # Search TMDB
    search_url = f"{config.TMDB_API_BASE}/search/tv?api_key={config.TMDB_API_KEY}&query={cleaned_name}"
    r = http.get(search_url)
    if not r.ok or not r.json().get('results'):
        return None, None, None, None

    show_data = r.json()['results'][0]
    show_id = show_data.get('id')
    episodes = get_show_episode_details(show_id)

    if not episodes:
        return None, None, None, None

    # Get valid seasons
    valid_seasons = [s for s in {ep.get('Season') for ep in episodes} if s and s > 0]
    if not valid_seasons:
        return None, None, None, None

    latest_season = max(valid_seasons)
    latest_season_eps = [ep for ep in episodes if ep.get('Season') == latest_season]

    # Filter valid episodes with parseable dates
    eps_with_valid = [
        ep for ep in latest_season_eps
        if ep.get('Air Date') not in [None, "Unknown"] and safe_parse(ep.get('Air Date'))
    ]
    if not eps_with_valid:
        return None, None, None, None

    first_ep = min(eps_with_valid, key=lambda x: x['Air Date'])
    last_ep = max(eps_with_valid, key=lambda x: x['Air Date'])

    start_date = safe_parse(first_ep['Air Date'])
    end_date = safe_parse(last_ep['Air Date'])

    return start_date, end_date, first_ep.get('Episode'), last_ep.get('Episode')

def latest_season_window(episodes):
    """``(season, start, end, first_ep, last_ep)`` for the newest season.

    ``season`` counts undated ("TBA") episodes too, so a season TMDB has just
    added is seen even before its premiere is dated. The dates come only from
    dated episodes, so they are all ``None`` until a premiere date exists.
    """
    if not episodes:
        return None, None, None, None, None

    # Get valid seasons (positive integers only)
    valid_seasons = [s for s in {ep.get('Season') for ep in episodes} if s and s > 0]
    if not valid_seasons:
        return None, None, None, None, None

    latest_season = max(valid_seasons)
    latest_season_eps = [ep for ep in episodes if ep.get('Season') == latest_season]

    # Filter valid episodes with parseable dates
    eps_with_valid = [
        ep for ep in latest_season_eps
        if ep.get('Air Date') not in [None, "Unknown"] and safe_parse(ep.get('Air Date'))
    ]
    if not eps_with_valid:
        return latest_season, None, None, None, None

    first_ep = min(eps_with_valid, key=lambda x: x['Air Date'])
    last_ep = max(eps_with_valid, key=lambda x: x['Air Date'])

    start_date = safe_parse(first_ep['Air Date'])
    end_date = safe_parse(last_ep['Air Date'])

    return latest_season, start_date, end_date, first_ep.get('Episode'), last_ep.get('Episode')


@ttl_cache(copy_result=False, stale=config.CACHE_STALE_SECONDS)  # tuple of scalars
def get_latest_season_by_id(show_id):
    """:func:`latest_season_window` for a TMDB show id (cached episode list)."""
    return latest_season_window(get_show_episode_details(show_id))


@ttl_cache(copy_result=False, stale=config.CACHE_STALE_SECONDS)  # tuple of scalars
def get_show_air_dates_by_id(show_id):
    _season, start_date, end_date, first_ep, last_ep = get_latest_season_by_id(show_id)
    return start_date, end_date, first_ep, last_ep
