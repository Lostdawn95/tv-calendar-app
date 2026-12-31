from __future__ import annotations

"""Season/episode inference — the ``func.py`` variant.

Tags episodes with ``Inferred Season`` / ``Inferred Episode`` (leaving the
official keys intact until ``find_season_by_start_date`` overwrites them),
sorts by air date before gap detection, and uses a fixed 90-day threshold.
"""

from datetime import datetime

import pandas as pd

from .. import config
from ..api.tmdb import fetch_movie_release_date, fetch_tmdb_season_episodes
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

def get_season_breaks(episodes):
    """Returns dict of {season: (first_ep, last_ep)}"""
    seasons = {}
    for ep in episodes:
        season = ep.get("Inferred Season", 1)
        ep_num = ep.get("Inferred Episode", 1)
        if season not in seasons:
            seasons[season] = {"min": ep_num, "max": ep_num}
        else:
            seasons[season]["max"] = max(seasons[season]["max"], ep_num)
    return {s: (v["min"], v["max"]) for s, v in seasons.items()}

def infer_season_numbers(episodes, total_tmdb_seasons=1):
    """
    Detects if 'Season 1' should be split into multiple virtual seasons based on date gaps.
    Used to match the 'Search & Add' functionality logic.
    """
    inferred = []
    prev_date = None
    inferred_season = 1
    inferred_episode = 1
    
    # Threshold: 90 days (standard gap for split seasons)
    threshold = 90 

    # Sort by Air Date to ensure correct gap detection
    def parse_date(ep):
        try:
            return datetime.strptime(ep.get("Air Date", ""), "%Y-%m-%d")
        except:
            return datetime.max
            
    episodes.sort(key=parse_date)

    for ep in episodes:
        # Create a copy to avoid mutating references unexpectedly
        new_ep = ep.copy()
        air_str = new_ep.get("Air Date")
        
        if air_str and air_str not in ["N/A", "Unknown"]:
            try:
                air_date = datetime.strptime(air_str, "%Y-%m-%d")

                # Logic: Only split if official TMDB season count is 1
                if total_tmdb_seasons == 1:
                    if prev_date and (air_date - prev_date).days > threshold:
                        inferred_season += 1
                        inferred_episode = 1
                
                prev_date = air_date
            except:
                pass

        # Inject the inferred values
        new_ep["Inferred Season"] = inferred_season
        new_ep["Inferred Episode"] = inferred_episode
        
        # Increment episode count for the next iteration
        inferred_episode += 1
        inferred.append(new_ep)

    return inferred

@ttl_cache()
def find_season_by_start_date(tmdb_id, start_date):
    url = f"{config.TMDB_API_BASE}/tv/{tmdb_id}"
    params = {"api_key": config.TMDB_API_KEY, "append_to_response": "seasons"}
    
    try:
        resp = http.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        seasons = data.get("seasons", [])
        
        # Calculate total valid seasons (to decide if we need to split Season 1)
        valid_seasons_list = [s for s in seasons if s.get("season_number", 0) > 0]
        total_tmdb_seasons = len(valid_seasons_list)

        candidates = []

        for season in seasons:
            snum = season.get("season_number")
            if snum is None or snum <= 0:
                continue
            
            # Fetch raw episodes
            eps = fetch_tmdb_season_episodes(tmdb_id, snum)
            if not eps:
                continue

            # --- APPLY SMART SPLIT LOGIC HERE ---
            # This calculates S02E01 but stores it in 'Inferred Season'
            eps = infer_season_numbers(eps, total_tmdb_seasons=total_tmdb_seasons)

            # <--- CRITICAL FIX: OVERWRITE RAW DATA --->
            # We must force the "official" Season/Episode keys to match our Inferred values
            # so the Calendar displays them correctly.
            for ep in eps:
                inf_s = ep.get("Inferred Season")
                inf_e = ep.get("Inferred Episode")
                if inf_s and inf_s != ep.get("Season"): 
                    ep["Season"] = inf_s
                    ep["Episode"] = inf_e
            # <--- FIX END --->

            # Check 1: Exact Match on ANY episode in the season
            for ep in eps:
                ep_date_str = ep.get("Air Date")
                if ep_date_str:
                    try:
                        ep_date = datetime.strptime(ep_date_str, "%Y-%m-%d").date()
                        if abs((ep_date - start_date).days) <= 1:
                            return snum, eps
                    except ValueError:
                        continue

            # Check 2: Loose Match on Season Start (7 days tolerance)
            first_ep_date_str = eps[0].get("Air Date")
            if first_ep_date_str:
                try:
                    first_ep_date = datetime.strptime(first_ep_date_str, "%Y-%m-%d").date()
                    diff = abs((first_ep_date - start_date).days)
                    if diff <= 7:
                        return snum, eps
                    candidates.append((diff, snum, eps))
                except ValueError:
                    continue
            
        # Check 3: Fallback to closest match within 30 days
        if candidates:
            candidates.sort(key=lambda x: x[0])
            best_diff, best_snum, best_eps = candidates[0]
            if best_diff <= 30:
                return best_snum, best_eps

    except Exception as e:
        log.error(f"Failed to fetch season info for {tmdb_id}: {e}")
        
    return None, None

def apply_smart_season_numbering(episodes):
    """
    Sorts episodes by date and detects 'Visual Seasons' based on gaps.
    If consecutive episodes are > 90 days apart, it treats it as a new season.
    Crucially, this OVERWRITES the 'Season' and 'Episode' keys so the UI displays the fix.
    """
    if not episodes:
        return episodes

    # 1. Separate valid dated episodes
    dated_eps = []
    undated_eps = []
    for ep in episodes:
        if ep.get("Air Date") and ep.get("Air Date") not in ["N/A", "Unknown"]:
            dated_eps.append(ep)
        else:
            undated_eps.append(ep)

    # 2. Sort by date (Critical: ensures 1 -> 2 -> 3 order)
    def get_date(e):
        return datetime.strptime(e["Air Date"], "%Y-%m-%d").date()
    
    dated_eps.sort(key=get_date)

    # 3. Apply Gap Logic
    if dated_eps:
        # Start with the official season number of the first episode (e.g., 1)
        current_season = dated_eps[0].get("Season", 1)
        current_episode_num = 1
        
        # We start comparing from the 1st episode
        prev_date = get_date(dated_eps[0])
        
        # Force the first episode to start at Episode 1 (Visual Reset)
        dated_eps[0]['Season'] = current_season
        dated_eps[0]['Episode'] = current_episode_num

        for i in range(1, len(dated_eps)):
            curr_ep = dated_eps[i]
            curr_date = get_date(curr_ep)
            
            # --- THE TACTIC: GAP CHECK ---
            # If gap > 90 days, it's visually a new season
            days_diff = (curr_date - prev_date).days
            
            if days_diff > 90:
                current_season += 1       # Jump to next season (e.g. S1 -> S2)
                current_episode_num = 1   # Reset to Episode 1
            else:
                current_episode_num += 1  # Continue numbering (e.g. E1 -> E2)
            
            # --- CRITICAL: Overwrite the data the Calendar sees ---
            curr_ep['Season'] = current_season
            curr_ep['Episode'] = current_episode_num
            
            prev_date = curr_date

    # 4. Merge back (undated eps go to the end)
    return dated_eps + undated_eps

def build_tv_and_movie_dicts(xlsx):
    """
    Returns dictionaries for Calendar generation.
    Applies the Smart Season Numbering (Gap Tracker) before saving data.
    """
    tv_dict = {}
    movie_dict = {}

    for _, row in xlsx.iterrows():
        show_name = str(row.get('Name', '')).strip()
        tmdb_id = row.get('TMDB ID')
        type_ = str(row.get('Type', '')).strip().lower() or 'tv'
        is_anime = str(row.get('Anime', '') or row.get('isAnime', '')).strip().lower()
        day_of_week = str(row.get('Day', '')).strip()

        if not show_name or pd.isna(tmdb_id):
            continue

        if type_ == 'movie':
            release_date = fetch_movie_release_date(int(tmdb_id))
            movie_dict[show_name] = {
                "release_date": release_date,
                "isAnime": is_anime,
                "Day": day_of_week,
                "TMDB ID": tmdb_id
            }
        else:
            start_str = str(row.get('Start date', '')).strip()
            if not start_str:
                continue
            try:
                start_date = datetime.strptime(start_str, "%d/%m/%Y").date()
            except Exception:
                continue
            try:
                # 1. Fetch the raw TMDB Data
                season_num, eps = find_season_by_start_date(int(tmdb_id), start_date)
                
                if season_num and eps:
                    # 2. Inject TMDB ID (for tracking)
                    for ep in eps:
                        ep['TMDB ID'] = int(tmdb_id)
                    
                    # 3. APPLY THE NEW TACTIC HERE
                    # REMOVED: This is already handled safely in find_season_by_start_date
                    # eps = apply_smart_season_numbering(eps)

                    # 4. Create DataFrame
                    df = pd.DataFrame(eps)
                    df['isAnime'] = is_anime
                    df['Day'] = day_of_week
                    tv_dict[show_name] = df
            except Exception as e:
                log.error(f"Error for '{show_name}' (TMDB {tmdb_id}): {e}")
                
    return tv_dict, movie_dict
