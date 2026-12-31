"""
Workbook-level operations: bootstrap, bulk air-date refresh, row append.

Carried over from ``main.py`` with one substantive change, called out in the
audit: the bulk write no longer goes through
``pd.ExcelWriter(mode="a", if_sheet_exists="replace")``, which dropped and
recreated the worksheet and destroyed its cell styling on every refresh. It now
writes through :class:`~tv_calendar.excel.repository.ShowsRepository`, which
updates cells in place. The resulting *data* is identical; the formatting
survives.
"""
from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta

import pandas as pd

from .. import config
from ..domain.episodes import get_latest_season_by_id, get_show_air_dates_by_id
from ..api.tmdb import is_anime_show
from ..domain.identity import SHOW_ID_COLUMN, assign_show_ids
from ..infra import http
from ..infra.logging_setup import get_logger
from .repository import repository

log = get_logger(__name__)


def _frames_differ(before: pd.DataFrame, after: pd.DataFrame) -> bool:
    """True when a refresh actually changed something.

    Compared as strings so NaN/None and int/float drift do not register as
    spurious differences (which would reintroduce the pointless write).
    """
    try:
        if before.shape != after.shape or list(before.columns) != list(after.columns):
            return True
        return not before.astype(str).equals(after.astype(str))
    except Exception:
        return True  # on doubt, write


def initialize_excel_if_needed() -> None:
    """Create the workbook, add missing columns, and assign stable show ids."""
    repository.initialize()
    migrate_show_ids()


def migrate_show_ids() -> int:
    """Give every row a stable ``Show ID``, backing the workbook up first.

    Additive and idempotent: existing ids are never rewritten, no other column
    is touched, and cell formatting is preserved because the write goes through
    the repository rather than a sheet replace. Returns the number of ids
    assigned (0 on subsequent runs).
    """
    frame = repository.read()
    if frame.empty:
        return 0

    updated, assigned = assign_show_ids(frame)
    if not assigned:
        return 0

    backup_path = repository.backup(".pre-showid.bak")
    if backup_path:
        log.info("Backed up workbook to %s before migration", backup_path)

    repository.write_frame(updated)
    log.info("Assigned %d stable Show IDs", assigned)
    return assigned


def load_current_data() -> pd.DataFrame:
    """Read the latest rows from the workbook."""
    return repository.read()


def drop_upcoming_sheet() -> None:
    """Startup step from the original module scope: remove the cached
    'Upcoming Movies' sheet and clear the Trakt in-memory cache."""
    if not config.DELETE_UPCOMING_SHEET_ON_START:
        return
    if repository.drop_sheet(config.EXCEL_SHEET):
        from ..api import trakt

        trakt.going_cache = None  # force cache clear, as the original did

def update_excel_with_air_dates(file_path):
    """Update air dates for rows with missing 'Start date' using TMDB ID if available."""
    try:
        if not os.path.exists(file_path):
            return pd.DataFrame(columns=['Day', 'Name', 'Link', 'Start date', 'End date', 'Watched', 'Type', 'Anime', 'TMDB ID'])

        # Uses the repository's (mtime, size)-fingerprinted read rather than a
        # fresh parse: a single interaction hits this path more than once and the
        # file cannot change in between.
        workbook = repository.read()
        updated = workbook.copy()

        fetch_list = []
        for i, row in updated.iterrows():
            name = str(row.get("Name", "")).strip()
            start_str = str(row.get("Start date", "")).strip()
            updatable = str(row.get("Updatable", "yes")).strip().lower()
            tmdb_id = row.get("TMDB ID", None)

            if updatable == 'no':
                continue
            
            if tmdb_id or name:
                row_type = str(row.get("Type", "tv") or "tv").strip().lower()
                fetch_list.append((i, tmdb_id, name, row_type))

           # if not start_str and (tmdb_id or name):
           #     fetch_list.append((i, tmdb_id, name))

        # Newest TMDB season number per row (counting undated "TBA" seasons),
        # for the new-season watch below. Filled by fetch_one; one key per row,
        # so concurrent writes from the pool never collide.
        latest_seasons: dict = {}

        def fetch_one(index, tmdb_id, name, row_type="tv"):
            try:
                if tmdb_id and not pd.isna(tmdb_id):
                    # Fetch by TMDB ID
                    season, start_date, end_date, first_ep, last_ep = get_latest_season_by_id(int(tmdb_id))
                    latest_seasons[index] = season
                    # Was hardcoded to "not anime", which silently overwrote the
                    # Anime column on every refresh — so nothing was ever anime.
                    # Now uses the same rule the name-search path always used
                    # (Animation genre + Japanese origin), cached per show.
                    if config.AUTO_DETECT_ANIME:
                        detected = is_anime_show(int(tmdb_id), row_type)
                        if detected is None:
                            is_anime = None  # lookup failed: keep the sheet's value
                        else:
                            is_anime = "anime" if detected else "not anime"
                    else:
                        is_anime = None  # detection off: never touch the column
                else:
                    # Fallback to name search
                    cleaned_name = re.sub(r'\bS\d{1,2}\b|Season\s\d+', '', name, flags=re.IGNORECASE).strip()
                    search_url = f"{config.TMDB_API_BASE}/search/tv?api_key={config.TMDB_API_KEY}&query={cleaned_name}"

                    r = http.get(search_url, timeout=10)
                    if not r.ok or not r.json().get('results'):
                        return index, (None, None, None, None, "not anime")

                    show_data = r.json()['results'][0]
                    show_id = show_data.get('id')
                    genre_ids = show_data.get('genre_ids', [])
                    origin_country = show_data.get("origin_country", [])
                    original_language = show_data.get("original_language", "")

                    is_anime = "anime" if (16 in genre_ids and ("JP" in origin_country or original_language == "ja")) else "not anime"
                    season, start_date, end_date, first_ep, last_ep = get_latest_season_by_id(show_id)
                    latest_seasons[index] = season
                    updated.at[index, "TMDB ID"] = show_id  # Cache it

                # Adjust dates
                if start_date:
                    if is_anime != "anime":
                        start_date += timedelta(days=1)
                        if end_date:
                            end_date += timedelta(days=1)

                return index, (start_date, end_date, first_ep, last_ep, is_anime)

            except Exception as e:
                log.error(f"⚠️ Error fetching TMDB ID={tmdb_id} or Name={name}: {str(e)}")
                return index, (None, None, None, None, "not anime")

        results = []
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(fetch_one, idx, tid, name, rtype)
                       for idx, tid, name, rtype in fetch_list]
            for future in as_completed(futures):
                results.append(future.result())

        for index, (first, last, first_ep, last_ep, anime_status) in results:
            if not first:
                continue

            try:
                updated.at[index, "Start date"] = first.strftime("%d/%m/%Y")
                updated.at[index, "Day"] = first.strftime('%A')
                # Only write when we actually determined something; otherwise
                # leave whatever the user (or a previous run) put there.
                if anime_status is not None:
                    updated.at[index, "Anime"] = anime_status
            except Exception as e:
                log.error(f"Start date error row {index}: {e}")

            if last:
                try:
                    updated.at[index, "End date"] = last.strftime("%d/%m/%Y")
                except Exception as e:
                    log.error(f"End date error row {index}: {e}")

        _watch_new_seasons(updated, fetch_list, latest_seasons, dict(results))

        # PERF: skip the write when the refresh changed nothing. Writing identical
        # values is semantically a no-op, but it costs a workbook save AND moves
        # the file's mtime, which would needlessly invalidate the read cache and
        # make the next interaction re-parse. Any real change still writes.
        if _frames_differ(workbook, updated):
            # Was: pd.ExcelWriter(..., if_sheet_exists='replace'), which deleted
            # the worksheet and rebuilt it, discarding every cell style. The
            # repository writes values into the live cells instead.
            repository.write_frame(updated)
        else:
            log.debug("Air-date refresh produced no changes; skipping workbook write.")

        return updated

    except Exception as e:
        log.error(f"❌ Critical error: {str(e)}")
        if 'workbook' in locals():
            return workbook
        return pd.DataFrame(columns=['Day', 'Name', 'Link', 'Start date', 'End date', 'Watched', 'Type', 'Anime', 'TMDB ID'])

def _watch_new_seasons(updated, fetch_list, latest_seasons, results) -> None:
    """Feed what this refresh saw into the new-season watch (see
    domain/season_watch.py). TV rows only; never lets a failure reach the
    refresh itself."""
    if not getattr(config, "NEW_SEASON_NOTIFY", True):
        return
    try:
        from datetime import date as _date
        from ..domain.season_watch import editing

        today = _date.today()
        # Fetched before taking the memory-file lock, so a slow TMDB never
        # holds up the Steam sync that shares it.
        statuses = _fetch_show_statuses(updated)
        with editing(config.DATA_FILE, today) as store:
            _observe_seasons(store, updated, fetch_list, latest_seasons, results, today)
            for show_id, name, tmdb_id, status, seasons in statuses:
                event = store.observe_status(show_id, name, status, today, tmdb_id, seasons)
                if event:
                    log.info("Show status watch: %s", event.message())
    except Exception as exc:
        log.warning("New-season watch skipped: %s", exc)


def _fetch_show_statuses(frame) -> list[tuple]:
    """``(show_id, name, tmdb_id, status, seasons)`` for every TV show in your
    list with a TMDB id, pinned rows (Updatable "no") included: TMDB's
    "Returning Series" / "Ended" / "Canceled" for the cancelled / ended /
    renewed alerts. One cached request per show, run concurrently."""
    if not getattr(config, "SHOW_STATUS_NOTIFY", True) or frame is None or frame.empty:
        return []
    from ..api.tmdb import get_media_profile
    from ..domain.identity import row_show_id

    rows = []
    for _, row in frame.iterrows():
        if str(row.get("Type", "") or "tv").strip().lower() != "tv":
            continue
        try:
            tmdb_id = int(float(row.get("TMDB ID")))
        except (TypeError, ValueError):
            continue
        name = str(row.get("Name", "") or "").strip()
        rows.append(((row_show_id(row) or f"tv-{tmdb_id}"), name, tmdb_id))
    if not rows:
        return []

    def profile(tmdb_id):
        try:
            return get_media_profile(tmdb_id, "tv")
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        profiles = list(pool.map(profile, [r[2] for r in rows]))
    return [(sid, name, tid, p.status, p.number_of_seasons)
            for (sid, name, tid), p in zip(rows, profiles) if p and p.status]


def _observe_seasons(store, updated, fetch_list, latest_seasons, results, today) -> None:
    if True:
        for index, _tmdb_id, name, row_type in fetch_list:
            if row_type != "tv" or index not in latest_seasons:
                continue
            row = updated.loc[index]
            tmdb_id = row.get("TMDB ID")
            try:
                tmdb_id = int(float(tmdb_id))
            except (TypeError, ValueError):
                tmdb_id = None
            raw_id = row.get(SHOW_ID_COLUMN)
            show_id = ("" if raw_id is None or pd.isna(raw_id) else str(raw_id).strip()) or (
                f"tv-{tmdb_id}" if tmdb_id else name)
            first = (results.get(index) or (None,))[0]
            event = store.observe(show_id, name, latest_seasons[index],
                                  first.date() if first else None, today, tmdb_id)
            if event:
                log.info("New-season watch: %s", event.message())


def add_show_to_excel(show_name, start_date, end_date, link, media_type='tv', is_anime=False, tmdb_id=None):
    try:
        existing_names = repository.existing_names()

        normalized_existing = [str(name).strip().lower() for name in existing_names]
        base_name = show_name.strip()
        clean_name = base_name
        suffix_num = 1

        while clean_name.lower() in normalized_existing:
            suffix = f" (Live Action)" if suffix_num == 1 else f" (Live Action {suffix_num})"
            clean_name = base_name + suffix
            suffix_num += 1

        show_name = clean_name

        # --- Default Shift Logic ---
        # If it's Anime or Movie -> 0 days shift
        # If it's Standard TV -> 1 day shift
        if is_anime or media_type in ('movie', 'game'):
            default_shift = 0
        else:
            default_shift = 1
        
        # --- Adjust date and updatable for movies ---
        if media_type in ("movie", "game") and start_date:
            # Apply shift immediately for static movie dates
            start_date += timedelta(days=default_shift)
            if end_date:
                end_date += timedelta(days=default_shift)
            updatable_flag = "no"
        else:
            updatable_flag = "yes"

        day_of_week = start_date.strftime('%A') if start_date else ""

        repository.append_show([
            day_of_week,
            show_name,
            tmdb_id,
            link,
            start_date.strftime("%d/%m/%Y") if start_date else "",
            end_date.strftime("%d/%m/%Y") if end_date else "",
            "",
            media_type,
            "anime" if is_anime else "not anime",
            updatable_flag,
            0  # <--- Initialize ShiftOffset to 0 (Relative Mode)
        ])

        return True, "Show added successfully!"
    except Exception as e:
        log.error(f"Error adding show: {e}")
        return False, "Error adding show to calendar"
