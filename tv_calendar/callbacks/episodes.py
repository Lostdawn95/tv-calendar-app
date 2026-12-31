"""Episode Details panel."""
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
from ..api.imdb_ratings import attach_imdb_ratings, best_rating
from ..api.filler_list import get_filler_info
from ..api.tmdb import get_media_profile
from ..domain.watchtime import compute_watch_time
from ..domain.episodes import (
    fetch_tmdb_releases_by_date,
    fetch_upcoming_or_returning_shows,
    get_show_air_dates_by_id,
    get_show_episode_details,
    infer_season_numbers,
)
from ..domain.schedule import build_tv_and_movie_dicts_by_day_show
from ..excel.repository import repository
from ..excel.service import add_show_to_excel, load_current_data, update_excel_with_air_dates
from ..infra import http
from ..infra.http import session
from ..infra.logging_setup import get_logger
from ..state import state
from ..ui import components, options, sparkline, theme as style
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
        Output('episode-details-container', 'children'),
        Input('episode-search-input', 'value'),
        Input('episode-search-button', 'n_clicks'),
        State('theme-toggle', 'value'),
        prevent_initial_call=True
    )
    def search_episodes(value, n_clicks, theme_value):

        triggered_id = ctx.triggered_id

        # PreventUpdate unless input value exists
        if not value:
            raise dash.exceptions.PreventUpdate

        is_dark = 'dark' in theme_value
        font_color = config.COLOR_TEXT_DARK if is_dark else config.COLOR_TEXT_LIGHT
        secondary_color = '#aaa' if is_dark else '#555'
    
        tmdb_id = func.get_tmdb_id_from_name(value)
        if not tmdb_id:
            return html.Div("No matching show found.", style={'color': secondary_color, 'textAlign': 'center'})

        # The two most expensive calls here are independent of each other —
        # get_show_episode_details() fans out into one request per season
        # internally, get_media_profile() is a single separate request — so
        # they run concurrently instead of one after the other. On a cold
        # cache (first time this show is opened) this alone roughly halves
        # the wait, since the slower of the two now sets the total time
        # instead of their sum.
        with ThreadPoolExecutor(max_workers=2) as pool:
            episodes_future = pool.submit(get_show_episode_details, tmdb_id)
            profile_future = pool.submit(get_media_profile, tmdb_id, "tv")
            episodes = episodes_future.result()
            profile = profile_future.result()

        if not episodes:
            return html.Div("No episode details found.", style={'color': secondary_color, 'textAlign': 'center'})

        episodes.sort(key=lambda ep: (ep.get('Season', 0), ep.get('Episode', 0)))

        # Watch time: the profile above already carries the accurate episode
        # count and average runtime, without a per-episode fetch (ruinous for
        # a 1000+ episode anime). Anime additionally checks Anime Filler List
        # for how much of that runtime is filler. is_anime_show() reuses the
        # very same cached profile fetched above — no extra request.
        watch_time_block = html.Div()
        try:
            if profile and profile.number_of_episodes:
                minutes = profile.episode_runtime_minutes or 24.0
                measured = profile.episode_runtime_minutes is not None
                filler_episodes = None

                if profile.is_anime:
                    filler = get_filler_info(value)
                    if filler:
                        _, filler_episodes = filler

                watch_time = compute_watch_time(
                    profile.number_of_episodes, minutes, filler_episodes)
                watch_time_block = sparkline.watch_time_card(
                    watch_time, is_dark, measured)
        except Exception as e:
            log.warning(f"Couldn't compute watch time for {value!r}: {e}")

        # Ratings were already being fetched and discarded; attach them so the
        # sparkline can show the shape of the series, and so each row can show
        # the IMDb number rather than TMDB's when one exists.
        try:
            episodes = attach_imdb_ratings(episodes, tmdb_id)
            rating_source = next((e.get('Rating Source') for e in episodes
                                  if e.get('Rating Source') not in (None, 'none')), '')
        except Exception as e:
            log.warning(f"Couldn't attach IMDb ratings: {e}")
            rating_source = ''

        chart = sparkline.build(episodes, is_dark, rating_source)

        rows = []
        for ep in episodes:
            ep_row = html.Div([
                html.Div([
                    html.Strong(f"Season {ep.get('Season', '?')} - Episode {ep.get('Episode', '?')}"),
                    html.Div(f"📅 {ep.get('Air Date', 'Unknown')}", style={'fontSize': '12px', 'color': secondary_color}),
                    html.Div(
                        f"⭐ {best_rating(ep) if best_rating(ep) is not None else 'N/A'}",
                        style={'fontSize': '12px',
                               'color': sparkline.band_colour(best_rating(ep))
                               if best_rating(ep) is not None else secondary_color}),
                    html.Div(ep.get('Title', 'No title'), style={'marginTop': '4px', 'fontWeight': 'bold'}),
                    html.Div(ep.get('Overview', ''), style={'marginTop': '2px', 'fontSize': '13px', 'color': secondary_color})
                ], style={
                    'padding': '10px',
                    'borderBottom': f'1px solid {secondary_color}',
                    'marginBottom': '8px'
                })
            ])
            rows.append(ep_row)

        return html.Div([watch_time_block, chart, html.Div(rows)])


