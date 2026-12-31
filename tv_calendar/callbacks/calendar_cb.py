"""Calendar grid: month navigation, watched checkboxes, the day-release
popup and the days-range inputs."""
from __future__ import annotations

import calendar
import json
import os
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from functools import lru_cache
from urllib.parse import quote_plus

import dash
import dash_bootstrap_components as dbc
import pandas as pd
from bs4 import BeautifulSoup
from dash import ALL, Dash, Input, Output, State, callback_context as ctx
from dash import dash_table, dcc, exceptions, html, no_update
from dash.exceptions import PreventUpdate

from .. import config, func
from ..constants import DAILY_POP_UP_WINDOW_WIDTH
from ..domain.episodes import (
    fetch_tmdb_releases_by_date,
    fetch_upcoming_or_returning_shows,
    get_show_air_dates_by_id,
    get_show_episode_details,
    infer_season_numbers,
)
from ..domain.calendar_search import inject_focus_season
from ..domain.schedule import build_tv_and_movie_dicts_by_day_show
from ..excel.repository import repository
from ..excel.service import add_show_to_excel, load_current_data, update_excel_with_air_dates
from ..infra import http
from ..infra.http import session
from ..infra.logging_setup import get_logger
from ..state import state
from ..ui import calendar_extras, components, options, theme as style
from ..ui.calendar_view import (
    create_calendar_grid,
    generate_calendar_from_dicts,
    get_checkbox_id,
    shifted_weekdays,
)

log = get_logger(__name__)





def register(app: Dash) -> None:
    """Attach this module's callbacks to ``app``."""
    @app.callback(
        [Output("calendar-grid", "children"), Output("month-title", "children")],
        [
            Input("previous-month", "n_clicks"),
            Input("next-month", "n_clicks"),
            Input("auto-refresh", "n_intervals"),
            Input("refresh-trigger", "data"),
            Input("edit-action", "data"),
            # 🎮 Steam wishlist sync wrote games: redraw from disk, no air-date pass.
            Input("steam-sync-trigger", "data"),
            # 🔎 search pick: jump to its month, highlight it, maybe swap season
            Input("calendar-focus", "data"),
            Input("today-btn", "n_clicks"),         # 📅 back to this month
            Input(calendar_extras.MONTH_JUMP_ID, "data"),  # month/year wheel
            # 💾 a downloads scan changed what's on disk: redraw the badges only.
            Input("downloads-version", "data"),
            # 👁 a tracked anime got its date and was added in the background.
            Input("radar-background-trigger", "data"),
        ],
        # State, not Input: the grid's colours come from the stylesheet
        # (CSS variables flip with the toggle), so a theme switch no longer
        # needs a full calendar rebuild — that rebuild was most of the lag.
        State("theme-toggle", "value"),
    )
    def update_calendar(prev_clicks, next_clicks, n_intervals, refresh_trigger, edit_action, _steam_sync, focus,
                        _today_clicks, month_jump, _downloads, _radar_added, theme_value):

        # NOTE: We removed 'global xlsx' here because we will use a local fresh copy.

        triggered_id = ctx.triggered_id

        if triggered_id == "previous-month":
            state.current_month -= 1
            if state.current_month < 1:
                state.current_month = 12
                state.current_year -= 1
        elif triggered_id == "next-month":
            state.current_month += 1
            if state.current_month > 12:
                state.current_month = 1
                state.current_year += 1
        elif triggered_id == "today-btn":
            today = date.today()
            state.current_year, state.current_month = today.year, today.month
            focus = None            # the pick callback clears the stored focus too
        elif triggered_id == calendar_extras.MONTH_JUMP_ID:
            picked = calendar_extras.parse_jump(month_jump)
            if picked:
                state.current_year, state.current_month = picked
        elif triggered_id == "calendar-focus" and focus and focus.get("month"):
            try:
                year, month = (int(x) for x in str(focus["month"]).split("-"))
                state.current_year, state.current_month = year, month
            except ValueError:
                pass

        # Load fresh data from disk
        current_data = load_current_data()
    
        # If this was triggered by a refresh/edit, you might also want to run the update logic:
        if triggered_id in ["auto-refresh", "refresh-trigger", "edit-action"]:
            try:
                 # This function likely updates the Excel file with new air dates before we read it
                 # But if update_excel_with_air_dates returns the DF, use that.
                 current_data = update_excel_with_air_dates(config.DATA_FILE)
            except Exception as e:
                 log.error(f"Update error in calendar: {e}")

        # Determine the current theme ('dark' or 'light')
        theme = 'dark' if 'dark' in theme_value else 'light'
    
        # Rebuild dicts using the FRESH data
        tv_dict_by_day, movie_dict_by_day = build_tv_and_movie_dicts_by_day_show(current_data)
        try:
            inject_focus_season(tv_dict_by_day, focus)
        except Exception as exc:
            log.warning("Couldn't show the focused season: %s", exc)
    
        # Generate calendar
        schedule, days = generate_calendar_from_dicts(state.current_year, state.current_month, tv_dict_by_day, movie_dict_by_day, current_data)
        grid = create_calendar_grid(schedule, days, state.current_year, state.current_month, theme,
                                    focus_name=(focus or {}).get("name"))

        month_name = date(state.current_year, state.current_month, 1).strftime('%B')
        return grid, f"{month_name} {state.current_year}"

    # PERF: a tick used to bump 'refresh-trigger', which re-ran FIVE callbacks:
    # the whole calendar grid (plus an air-date refresh pass), Upcoming, the
    # Upcoming TV Shows discovery, Countdowns and MCU Phases. The checkbox the
    # user clicked already shows its new state client-side, and Countdowns /
    # MCU / the calendar never display Watched data — so they were pure
    # overhead (and the grid rebuild replaced every checkbox under the
    # cursor). A dedicated 'watched-trigger' now feeds only the two panels
    # that DO show watched state: Upcoming (season progress) and Upcoming TV
    # Shows ("On your list · N watched").
    @app.callback(
        Output("dummy-output", "children"),
        Output('watched-trigger', 'data'),
        Input({'type': 'watch-checkbox', 'index': ALL}, 'value'),
        State({'type': 'watch-checkbox', 'index': ALL}, 'id'),
        State('watched-trigger', 'data'),
        prevent_initial_call=True
    )
    def update_watched(values, ids, current_refresh):
        try:
            # Build (token, date, is_watched) triples from every checkbox that
            # actually changed, then apply them in one read-modify-write pass —
            # same batching the openpyxl version did, now against the YAML
            # store via ShowsRepository.apply_watched_updates.
            updates: list[tuple[str, str, bool]] = []
            for val, id_obj in zip(values, ids):
                raw = id_obj.get("index", "")
                if "_" not in raw:
                    continue
                try:
                    # Split on the last underscore only to preserve show names
                    # with underscores in them.
                    show_name, date_str = raw.rsplit("_", 1)
                    # Checkbox id carries dd-mm-yyyy; the store uses dd/mm/yyyy.
                    str_date = date_str.replace("-", "/")
                except Exception:
                    continue
                updates.append((show_name.strip(), str_date, "watched" in val))

            if updates and repository.apply_watched_updates(updates):
                # Ticking "watched" cannot change any air date, so the TMDB
                # caches are deliberately left intact — that is what makes the
                # resulting calendar rebuild instant instead of a few hundred
                # HTTP calls.
                repository._drop_cache()
                state.xlsx = repository.read()
                return "", (current_refresh or 0) + 1

        except PermissionError:
            log.warning("⚠️ Could not save the data file. Please close it if it is open.")
        except Exception as e:
            log.error(f"⚠️ Error updating watched status: {e}")

        return "", dash.no_update

    @app.callback( 
        Output("date-releases-modal", "style"),
        Output("date-releases-content", "children"),
        Output("date-releases-content", "style"),
        Input({'type': 'calendar-date-cell', 'index': ALL}, 'n_clicks'),
        Input("date-releases-backdrop", "n_clicks"),
        State({'type': 'calendar-date-cell', 'index': ALL}, 'id'),
        State('theme-toggle', 'value'),
        prevent_initial_call=True
    )
    def handle_date_click_popup(date_clicks, backdrop_click, date_ids, theme_value):
        ctx = dash.callback_context
        if not ctx.triggered:
            return {'display': 'none'}, dash.no_update, dash.no_update

        triggered_id = ctx.triggered[0]['prop_id']
        triggered_value = ctx.triggered[0]['value']

        if "date-releases-backdrop" in triggered_id:
            return {'display': 'none'}, dash.no_update, dash.no_update

        if "calendar-date-cell" in triggered_id:
            if not triggered_value: # Fixes the startup pop-up error
                return {'display': 'none'}, dash.no_update, dash.no_update

            try:
                json_str = triggered_id.split('.')[0]
                clicked_date = json.loads(json_str)['index']
            except:
                return {'display': 'none'}, dash.no_update, dash.no_update
        
            releases = fetch_tmdb_releases_by_date(clicked_date)
            is_dark = 'dark' in theme_value
        
            content_box_style = {
                'position': 'fixed', 'top': '50%', 'left': '50%',
                'transform': 'translate(-50%, -50%)',
                'backgroundColor': '#222' if is_dark else '#fff', 
                'padding': '20px', 'borderRadius': '10px', 'zIndex': '99999', 
                'width': DAILY_POP_UP_WINDOW_WIDTH, 
                'maxHeight': '80vh', 'overflowY': 'auto', 
                'boxShadow': '0 4px 15px rgba(0,0,0,0.5)',
                'color': '#fff' if is_dark else '#000'
            }

            if not releases:
                content_list = html.Div("No releases found.", style={'textAlign': 'center', 'color': '#888'})
            else:
                items = []
                for item in releases:
                    icon, color = ("🎬", "#e91e63") if item['type'] == "Movie" else ("📺", "#2196f3")
                    net_logo = html.Img(src=item['network_logo'], style={'height': '15px', 'marginLeft': '10px'}) if item['network_logo'] else None
                
                    items.append(html.Div([
                        html.Img(src=item['poster'] or "", style={'width': '60px', 'borderRadius': '4px', 'marginRight': '15px'}),
                        html.Div([
                            html.Div([
                                html.Span(f"{icon} {item['title']}", style={'fontWeight': 'bold'}),
                                net_logo,
                                html.Span(f" ⭐ {item['rating']}", style={'color': '#fbc02d', 'marginLeft': 'auto'})
                            ], style={'display': 'flex', 'alignItems': 'center'}),
                            html.P(item['overview'][:140] + "...", style={'fontSize': '12px', 'color': '#aaa', 'margin': '5px 0'})
                        ], style={'flex': 1})
                    ], style={'display': 'flex', 'marginBottom': '15px', 'borderBottom': '1px solid #444', 'paddingBottom': '10px'}))
                content_list = html.Div(items)

            return {'display': 'block'}, content_list, content_box_style

        return {'display': 'none'}, dash.no_update, dash.no_update

    # PERF: this used to bump 'refresh-trigger', which re-ran the calendar
    # grid (plus a full air-date refresh pass), Countdowns, MCU Phases, the
    # Upcoming TV Shows panel AND Upcoming — which ALSO listens to these two
    # inputs directly, so it rendered twice. The window only matters to
    # Upcoming (reads the inputs itself) and to Upcoming TV Shows' discovery
    # (reads the config values set below), so a dedicated store now feeds
    # just the latter. The config side effect is unchanged.
    @app.callback(
        Output('day-range-trigger', 'data'),
        Input('previous-days-input', 'value'),
        Input('ahead-days-input', 'value'),
        prevent_initial_call=True
    )
    def update_day_ranges(previous_days, ahead_days):
        # Use default if empty
        config.UpcomingPreviousDaysFromToday = previous_days or 7
        config.UpcomingAheadDaysFromToday = ahead_days or 180

        # Return any value to trigger refresh
        return datetime.now().timestamp()


