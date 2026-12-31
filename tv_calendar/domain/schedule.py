from __future__ import annotations

"""Per-day show/movie schedule construction — the ``dic_per_show.py`` variant.

This one *overwrites* the official ``Season``/``Episode`` keys (rather than
tagging ``Inferred *``) because the calendar renders those keys directly, uses a
90-day threshold, and only splits when TMDB reports exactly one season.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta

import pandas as pd

from .. import config
from ..infra import http
from .identity import SHOW_ID_COLUMN, row_show_id
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

TMDB_API_KEY = config.TMDB_API_KEY
TMDB_API_BASE = config.TMDB_API_BASE

@ttl_cache(stale=config.CACHE_STALE_SECONDS)  # copy_result=True: infer_season_numbers sorts this list in place
def fetch_tmdb_season_episodes(tmdb_id, season_num):
    url = f"{TMDB_API_BASE}/tv/{tmdb_id}/season/{season_num}"
    params = {"api_key": TMDB_API_KEY}
    try:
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
                # TMDB returns per-episode runtime (minutes). Captured so stats
                # can report real watch time; may be None for unaired episodes,
                # which the stats layer tolerates.
                "Runtime": ep.get("runtime"),
                # "standard" | "finale" | "mid_season" -> the 🏁 / ⏸ badges.
                "Episode Type": ep.get("episode_type"),
            }
            for ep in episodes
        ]
    except Exception as e:
        log.error(f"Error fetching episodes for {tmdb_id} S{season_num}: {e}")
        return []

def infer_season_numbers(episodes, total_tmdb_seasons=1):
    """
    Detects if 'Season 1' should be split into multiple virtual seasons based on date gaps.
    Standard logic: If gap > 90 days, increment Season counter and reset Episode counter.
    """
    inferred = []
    prev_date = None
    inferred_season = 1
    inferred_episode = 1
    threshold = 90  # Days gap to trigger a new season

    # Helper to parse date safely for sorting
    def parse_date(ep):
        try:
            return datetime.strptime(ep.get("Air Date", ""), "%Y-%m-%d")
        except:
            return datetime.max

    # Sort by date ensures correct order (1->2->3)
    episodes.sort(key=parse_date)

    # Determine if we should apply split logic.
    # We apply it if TMDB reports only 1 season OR if we are just checking a single season list.
    apply_split = (total_tmdb_seasons == 1)

    for ep in episodes:
        # Create a full copy so we don't modify the original list ref inadvertently
        new_ep = ep.copy()
        air_str = new_ep.get("Air Date")
        
        if air_str and air_str not in ["N/A", "Unknown"]:
            try:
                air_date = datetime.strptime(air_str, "%Y-%m-%d")

                if apply_split:
                    if prev_date and (air_date - prev_date).days > threshold:
                        inferred_season += 1
                        inferred_episode = 1
                
                prev_date = air_date
            except:
                pass

        # === CRITICAL FIX: Overwrite the official keys ===
        # This ensures the calendar sees "Season 2" instead of "Season 1"
        if apply_split:
            new_ep["Season"] = inferred_season
            new_ep["Episode"] = inferred_episode
        
        # Increment for next loop
        inferred_episode += 1
        inferred.append(new_ep)

    return inferred

@ttl_cache(stale=config.CACHE_STALE_SECONDS)  # returns (snum, eps); eps dicts are mutated by _process_row
def find_season_by_start_date(tmdb_id, start_date):
    url = f"{TMDB_API_BASE}/tv/{tmdb_id}"
    params = {"api_key": TMDB_API_KEY, "append_to_response": "seasons"}
    
    try:
        resp = http.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        seasons = data.get("seasons", [])
        
        # Count actual numbered seasons (exclude S0)
        valid_seasons_list = [s for s in seasons if s.get("season_number", 0) > 0]
        total_tmdb_seasons = len(valid_seasons_list)

        # Iterate all seasons to find the one matching our date
        for season in valid_seasons_list:
            snum = season.get("season_number")
            
            eps = fetch_tmdb_season_episodes(tmdb_id, snum)
            if not eps:
                continue
            
            # --- APPLY SMART SPLIT LOGIC ---
            # 1. Calculate the new season/episode numbers based on gaps
            # We treat every season strictly first; if it's Season 1 of a 1-season show, we check for splits.
            # If it's officially Season 2, 'infer_season_numbers' will mostly just return it as is 
            # (unless we force it, but generally we trust TMDB if count > 1).
            # However, for robustness, if the start_date matches a "Part 2" of Season 1, we MUST split it.
            
            # Forcing split logic on Season 1 if total seasons is 1:
            is_single_season = (total_tmdb_seasons == 1 and snum == 1)
            
            if is_single_season:
                eps = infer_season_numbers(eps, total_tmdb_seasons=1)
            
            # 2. Check if any episode matches start date
            match_found = False
            for ep in eps:
                air_date_str = ep.get("Air Date")
                if not air_date_str:
                    continue
                try:
                    ep_date = datetime.strptime(air_date_str, "%Y-%m-%d").date()
                    # Allow 7 day buffer for timezone/release shifts
                    if abs((ep_date - start_date).days) <= 7:
                        match_found = True
                        break
                except ValueError:
                    continue
            
            if match_found:
                return snum, eps

    except Exception as e:
        log.error(f"Failed to find season for {tmdb_id}: {e}")
            
    return None, None

@ttl_cache(copy_result=False, stale=config.CACHE_STALE_SECONDS)  # returns an immutable date string
def fetch_movie_release_date(tmdb_id):
    url = f"{TMDB_API_BASE}/movie/{tmdb_id}"
    params = {"api_key": TMDB_API_KEY}
    try:
        resp = http.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        return data.get("release_date")
    except Exception as e:
        log.error(f"Failed to fetch movie {tmdb_id}: {e}")
        return None

def _process_row(row, days):
    results = []
    show_name = str(row.get('Name', '')).strip()
    tmdb_id = row.get('TMDB ID')
    type_ = str(row.get('Type', '')).strip().lower() or 'tv'

    # ── Game releases: no TMDB, just place on the Start date ──
    if type_ == 'game':
        start_str = str(row.get('Start date', '')).strip()
        if not start_str:
            return results
        try:
            game_dt = datetime.strptime(start_str, '%d/%m/%Y')
            actual_day = game_dt.strftime('%A')
            results.append((
                'movie', actual_day, show_name, {
                    "release_date": start_str,
                    "isAnime": "",
                    "Day": actual_day,
                    "name": show_name,
                    "TMDB ID": tmdb_id if not pd.isna(tmdb_id) else None,
                    SHOW_ID_COLUMN: row_show_id(row),
                    "is_game": True,
                }
            ))
        except Exception:
            pass
        return results

    if pd.isna(tmdb_id):
        return results
    is_anime = str(row.get('Anime', '') or row.get('isAnime', '')).strip().lower()
    
    if type_ == 'movie':
        updatable = str(row.get("Updatable", "")).strip().lower()
        if updatable == "no":
            release_date_str = str(row.get('Start date', '')).strip()
        else:
            release_date_str = fetch_movie_release_date(int(tmdb_id))
            tmdb_release = release_date_str or None
            if release_date_str:
                try:
                    dt = datetime.strptime(release_date_str, '%Y-%m-%d')
                    if is_anime != 'anime':
                        dt += timedelta(days=1)
                    release_date_str = dt.strftime('%d/%m/%Y')
                except Exception:
                    pass
        
        try:
            movie_dt = datetime.strptime(release_date_str, '%d/%m/%Y')
            actual_day = movie_dt.strftime('%A')
            results.append((
                'movie', actual_day, show_name, {
                    "release_date": release_date_str,
                    "isAnime": is_anime,
                    "Day": actual_day,
                    "name": show_name,
                    "TMDB ID": tmdb_id, # Ensure ID is passed for movies too
                    SHOW_ID_COLUMN: row_show_id(row),
                    # TMDB's date before the shift (None for a hand-set date).
                    "tmdb_release": tmdb_release if updatable != "no" else None,
                }
            ))
        except:
            pass

    else:
        # === TV SHOW LOGIC ===
        start_str = str(row.get('Start date', '')).strip()
        if not start_str:
            return results
        try:
            start_date = datetime.strptime(start_str, "%d/%m/%Y").date()
        except Exception:
            return results
            
        try:
            # This calls the updated function with Gap Detection
            season_num, eps = find_season_by_start_date(int(tmdb_id), start_date)
            
            if season_num and eps:
                # Inject TMDB ID into every episode for safety
                show_id = row_show_id(row)
                for ep in eps:
                    ep['TMDB ID'] = int(tmdb_id)
                    ep[SHOW_ID_COLUMN] = show_id

                df = pd.DataFrame(eps)
                df['Air Date Temp'] = pd.to_datetime(df['Air Date'], errors='coerce')
                # TMDB's own date (before the day shift), for the release-date
                # watch: a ShiftOffset edit must not read as "date changed".
                df['TMDB Air Date'] = df['Air Date']
                                
                # --- RELATIVE SHIFT LOGIC ---
                base_shift = 1 if is_anime != 'anime' else 0
                try:
                    user_val = row.get('ShiftOffset')
                    manual_offset = int(float(user_val)) if (pd.notna(user_val) and user_val != "") else 0
                except:
                    manual_offset = 0

                days_to_shift = base_shift + manual_offset
                df['Air Date Temp'] = df['Air Date Temp'] + timedelta(days=days_to_shift)
                df['Weekday'] = df['Air Date Temp'].dt.day_name()
                df['Air Date'] = df['Air Date Temp'].dt.strftime('%d/%m/%Y')
                df['isAnime'] = is_anime
                
                for weekday, group_df in df.groupby('Weekday'):
                    if weekday in days:
                        clean_df = group_df.drop(columns=['Air Date Temp', 'Weekday'])
                        clean_df['Day'] = weekday
                        results.append(('tv', weekday, show_name, clean_df))
                        
        except Exception as e:
            log.error(f"Error for '{show_name}' (TMDB {tmdb_id}): {e}")
            
    return results

# ---------------------------------------------------------------------------
# Day-map memoisation
# ---------------------------------------------------------------------------
#: The exact set of columns ``_process_row`` reads. Verified against the source:
#: it touches Name, TMDB ID, Type, Anime/isAnime, Start date, Updatable and
#: ShiftOffset - and nothing else. In particular it never reads ``Watched``,
#: which is why ticking a checkbox cannot change the day maps and can safely
#: reuse the previous result.
_DAYMAP_INPUT_COLUMNS = (
    "Name", "TMDB ID", "Type", "Anime", "isAnime",
    "Start date", "Updatable", "ShiftOffset", "Show ID",  # game rows use Start date directly
)


def _daymap_fingerprint(xlsx) -> tuple:
    """Content hash over only the columns that affect the day maps.

    Two frames with the same fingerprint must produce identical output, so the
    cached value can be reused. Edits to ``Watched``, ``Link``, ``End date`` or
    ``Day`` deliberately do not move the fingerprint.
    """
    try:
        if xlsx is None or getattr(xlsx, "empty", True):
            return ("<empty>",)
        columns = [c for c in _DAYMAP_INPUT_COLUMNS if c in xlsx.columns]
        if not columns:
            return ("<no-columns>", len(xlsx))
        subset = xlsx[columns].astype(str)
        return (tuple(columns), tuple(map(tuple, subset.itertuples(index=False, name=None))))
    except Exception:  # never let fingerprinting break the build
        return ("<unhashable>", id(xlsx))


def _clone_day_maps(maps):
    """Structural copy so a caller cannot mutate the cached maps.

    Two different copy strategies, for two different risks:

    * **TV values are DataFrames** - copied with ``deep=False``. That is enough:
      assigning a new column to a shallow copy does not touch the source frame,
      and consumers only ever read (``df.iloc[...]``, ``df.columns``). Deep-copying
      every block would cost more than the work being cached.
    * **Movie values are plain dicts** - these must be copied explicitly. Sharing
      them let a caller writing ``info["x"] = ...`` poison the cached entry, which
      a mutation-isolation test caught.
    """
    tv, movie = maps
    tv_out = {
        day: {name: (df.copy(deep=False) if hasattr(df, "copy") else df)
              for name, df in shows.items()}
        for day, shows in tv.items()
    }
    movie_out = {
        day: {name: (dict(info) if isinstance(info, dict) else info)
              for name, info in shows.items()}
        for day, shows in movie.items()
    }
    return tv_out, movie_out


@ttl_cache(copy_result=False, typed_key=lambda xlsx: _daymap_fingerprint(xlsx))
def _build_day_maps_cached(xlsx):
    days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
    tv_dict_by_day_show = {day: {} for day in days}
    movie_dict_by_day_show = {day: {} for day in days}

    rows = [row for _, row in xlsx.iterrows()]

    with ThreadPoolExecutor(max_workers=config.NUMBER_OF_THREADS) as executor:
        futures = [executor.submit(_process_row, row, days) for row in rows]
        for future in as_completed(futures):
            try:
                results = future.result()
                for rtype, day_of_week, show_name, data in results:
                    if rtype == 'movie':
                        movie_dict_by_day_show[day_of_week][show_name] = data
                    elif rtype == 'tv':
                        if show_name in tv_dict_by_day_show[day_of_week]:
                            existing_df = tv_dict_by_day_show[day_of_week][show_name]
                            combined_df = pd.concat([existing_df, data])
                            # Use 'Season' and 'Episode' which are now overwritten with smart values
                            combined_df = combined_df.drop_duplicates(subset=['Season', 'Episode'])
                            tv_dict_by_day_show[day_of_week][show_name] = combined_df
                        else:
                            tv_dict_by_day_show[day_of_week][show_name] = data
            except Exception as exc:
                log.error(f"Thread error: {exc}")

    return tv_dict_by_day_show, movie_dict_by_day_show


def build_tv_and_movie_dicts_by_day_show(xlsx):
    """Per-weekday TV/movie maps for the calendar.

    Thin caching wrapper: the heavy work (one TMDB season walk plus a pandas
    group-by per show) is memoised on a fingerprint of only the columns that
    feed it, and the result is structurally copied before being handed out.
    Behaviour is identical to the uncached implementation.
    """
    return _clone_day_maps(_build_day_maps_cached(xlsx))
