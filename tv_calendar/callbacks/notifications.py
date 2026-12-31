"""Notifications shortly after the calendar loads: new seasons and moved dates.

They fire from a one-shot ``dcc.Interval``, so the calendar paints first.
"""
from __future__ import annotations

from datetime import date

from dash import Dash, Input, Output, State, no_update

from .. import config
from ..domain.season_watch import load_store
from ..infra.logging_setup import get_logger
from ..domain import date_watch
from ..ui import date_toast, season_toast
from ..ui.season_toast import TOAST_TIMER_ID

log = get_logger(__name__)


def register(app: Dash) -> None:
    """Attach this module's callbacks to ``app``."""

    # ------------------------------------------------------------------
    # New seasons / premiere dates of tracked shows (domain/season_watch.py).
    # The startup air-date refresh records them; this only reads the file, so
    # it is instant. With FAST_BOOT the boot gate holds this request until
    # that refresh has finished, so today's findings are always included.
    # ------------------------------------------------------------------
    @app.callback(
        Output(season_toast.TOAST_ID, "is_open"),
        Output(season_toast.TOAST_BODY_ID, "children"),
        Output(season_toast.TOAST_ID, "header"),
        Output(season_toast.SHOWN_STORE_ID, "data"),
        Input(TOAST_TIMER_ID, "n_intervals"),
        Input("refresh-trigger", "data"),     # 🔄 refresh / auto-refresh may find news
        Input("steam-sync-trigger", "data"),  # 🎮 a Steam sync found news
        Input("watch-poll", "n_intervals"),   # ... or the background check did
        State(season_toast.DISMISSED_STORE_ID, "data"),
        prevent_initial_call=True,
    )
    def announce_new_seasons(_n_intervals, _refresh, _steam, _poll, dismissed):
        try:
            store = load_store(config.DATA_FILE)
            events = store.recent(date.today(), getattr(config, "NEW_SEASON_NOTIFY_DAYS", 1))
        except Exception as e:
            log.warning(f"New-season notification check failed: {e}")
            return no_update, no_update, no_update, no_update
        if not getattr(config, "NEW_SEASON_NOTIFY", True):
            # Steam release news follows the 🎮 panel's Auto-add switch instead.
            events = [e for e in events if e.is_steam]

        seen = set(dismissed or [])
        events = [e for e in events if season_toast.event_key(e) not in seen]
        if not events:
            return no_update, no_update, no_update, no_update
        return (True, season_toast.build_body(events), season_toast.header_text(events),
                [season_toast.event_key(e) for e in events])

    @app.callback(
        Output(season_toast.DISMISSED_STORE_ID, "data"),
        Input(season_toast.TOAST_ID, "is_open"),
        State(season_toast.SHOWN_STORE_ID, "data"),
        State(season_toast.DISMISSED_STORE_ID, "data"),
        prevent_initial_call=True,
    )
    def remember_dismissed_seasons(is_open, shown, dismissed):
        """Closing the toast (✕) hides those announcements for good — a reload
        later the same day doesn't bring them back."""
        if is_open or not shown:
            return no_update
        merged = list(dict.fromkeys([*(dismissed or []), *shown]))
        return merged[-300:]


    # ------------------------------------------------------------------
    # 📅 Release dates that moved (domain/date_watch.py). Compares the
    # calendar's schedule with the one seen last time, then shows what moved
    # in the last DATE_CHANGE_NOTIFY_DAYS days.
    # ------------------------------------------------------------------
    @app.callback(
        Output(date_toast.TOAST_ID, "is_open"),
        Output(date_toast.TOAST_BODY_ID, "children"),
        Output(date_toast.TOAST_ID, "header"),
        Input(TOAST_TIMER_ID, "n_intervals"),
        Input("refresh-trigger", "data"),     # 🔄 refresh may move dates
        Input("watch-poll", "n_intervals"),   # the page stayed open
        prevent_initial_call=True,
    )
    def announce_date_changes(_n_intervals, _refresh, _poll):
        if not getattr(config, "DATE_CHANGE_NOTIFY", True):
            return no_update, no_update, no_update
        try:
            watch_schedule()
            days = getattr(config, "DATE_CHANGE_NOTIFY_DAYS", 3)
            groups = date_watch.group(date_watch.recent_changes(config.DATA_FILE, date.today(), days))
        except Exception as e:
            log.warning(f"Release-date check failed: {e}")
            return no_update, no_update, no_update
        if not groups:
            return no_update, no_update, no_update
        return True, date_toast.build_body(groups, days), date_toast.header_text(groups)


_last_observed = {"id": None}


def watch_schedule() -> None:
    """Feed the calendar's current schedule to the date watch, once per build
    (the schedule is cached; an unchanged one is skipped)."""
    from ..domain import schedule
    from ..excel.service import load_current_data

    maps = schedule._build_day_maps_cached(load_current_data())   # cached; read only
    if _last_observed["id"] == id(maps):
        return
    tv_maps, movie_maps = maps
    ids = date_watch.fixed_movie_ids(movie_maps)
    movie_dates = {}
    if ids:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=min(8, len(ids))) as pool:   # cached per movie
            movie_dates = dict(zip(ids, pool.map(schedule.fetch_movie_release_date, ids)))
    date_watch.observe_schedule(config.DATA_FILE, tv_maps, movie_maps, movie_dates=movie_dates)
    _last_observed["id"] = id(maps)
