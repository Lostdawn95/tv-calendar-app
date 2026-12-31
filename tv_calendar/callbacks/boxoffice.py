"""Movie Box Office panel."""
from __future__ import annotations

import calendar
import json
import os
import re
import threading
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
from ..domain.schedule import build_tv_and_movie_dicts_by_day_show
from ..excel.repository import repository
from ..excel.service import add_show_to_excel, load_current_data, update_excel_with_air_dates
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.http import session
from ..infra.logging_setup import get_logger
from ..state import state
from ..ui import components, options, theme as style
from ..ui.calendar_view import (
    create_calendar_grid,
    generate_calendar_from_dicts,
    get_checkbox_id,
    shifted_weekdays,
)

log = get_logger(__name__)

def get_movie_details(movie_id):
    url = f"https://api.themoviedb.org/3/movie/{movie_id}"
    params = {
        "api_key": config.TMDB_API_KEY
    }
    response = http.get(url, params=params)
    if response.status_code == 200:
        movie = response.json()
        movie_details = {
            "id": movie_id,
            "title": movie.get("title"),
            "release_date": movie.get("release_date"),
            "budget": movie.get("budget"),
            "revenue": movie.get("revenue"),
            "profit": movie.get("revenue") - movie.get("budget") if movie.get("budget") and movie.get("revenue") else None,
            "poster_path": movie.get("poster_path"),   # ← ADD THIS LINE!
            "imdb_id": movie.get("imdb_id"),           # for the Box Office Mojo link
        }

        return movie_details
    else:
        log.error(f"Failed to fetch details for movie ID {movie_id}: {response.status_code}")
        return None



#: Franchise buttons served from Box Office Mojo's franchise pages.
_BOM_FRANCHISES = {
    'starwars': "Star Wars",
    'avp': "AVP",
    'dc': "DC Universe",
    'jurassic': "Jurassic Park",
    'middleearth': "Middle Earth",
}
BOX_OFFICE_STUDIOS = ('marvel', *_BOM_FRANCHISES)


def _marvel_rows() -> list[dict]:
    results = []
    movies = func.fetch_marvel_movies_tmdb_only()
    with ThreadPoolExecutor(max_workers=16) as executor:
        for details in executor.map(lambda m: get_movie_details(m.get('id')), movies):
            if not details:
                continue
            results.append({
                "title": f"{details['title']} ({details['release_date'][:4]})",
                "poster_url": f"https://image.tmdb.org/t/p/w154{details['poster_path']}" if details.get('poster_path') else None,
                # Keep numeric values for color calculations
                "budget": details['budget'],
                "revenue": details['revenue'],
                "profit": details['profit'],
                # Add formatted versions for display (robust to None or zero)
                "budget_formatted": (
                    f"{details['budget']:,.0f} $" if details.get('budget') and details['budget'] > 0 else "N/A"
                ),
                "revenue_formatted": (
                    f"{details['revenue']:,.0f} $" if details.get('revenue') and details['revenue'] > 0 else "N/A"
                ),
                "profit_formatted": (
                    f"{details['profit']:+,.0f} $" if details.get('profit') is not None else "N/A"
                ),
                "roi": details.get('roi'),
                "tmdb_id": details['id'],
                "imdb_id": details.get('imdb_id'),
                "tmdb_url": f"https://www.themoviedb.org/movie/{details['id']}",
                "release_date": details.get('release_date', ''),
                "tmdb_only": True
            })
    return results


def _franchise_rows(studio: str) -> list[dict]:
    results = []
    df = func.get_franchise_movies_df(_BOM_FRANCHISES[studio])
    for _, row in df.iterrows():
        results.append({
            "title": f"{row['Name']} ({row['Date'][:4] if row['Date'] else 'N/A'})",
            "poster_url": row.get('Poster URL'),
            # Keep numeric values for color calculations
            "budget": row.get('Budget'),
            "revenue": row.get('Worldwide Gross'),
            "profit": row.get('Profit'),
            # Add formatted versions for display
            "budget_formatted": f"{row.get('Budget', 0):,.0f} $" if row.get('Budget', 0) > 0 else "N/A",
            "revenue_formatted": f"{row.get('Worldwide Gross', 0):,.0f} $" if row.get('Worldwide Gross', 0) > 0 else "N/A",
            "profit_formatted": f"{row.get('Profit', 0):+,.0f} $",
            "roi": None,
            "tmdb_id": None,
            "url": row.get("TMDb URL"),
            "release_date": row.get('Date', ''),
            "tmdb_only": False
        })
    return results


@ttl_cache(ttl=6 * 3600, stale=7 * 24 * 3600)
def studio_rows(studio: str) -> list[dict]:
    """One box-office button's rows, cached.

    Budgets and grosses of past films barely move, yet every click refetched
    them all: ~110 TMDB calls for Marvel (~1.2 s), and for the Box Office Mojo
    franchises a sequential crawl with a 0.3 s pause per film (7–11 s). Cached
    for 6 h; after that the old rows show at once while a refresh runs in the
    background (for up to a week). The app's Refresh still refetches.
    """
    if studio == 'marvel':
        return _marvel_rows()
    if studio in _BOM_FRANCHISES:
        return _franchise_rows(studio)
    return []


def _warm_studios() -> None:
    """Fill the cache for every button, in the background."""
    def warm(studio):
        try:
            studio_rows(studio)
        except Exception as exc:
            log.warning("Box office warm-up failed for %s: %s", studio, exc)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(warm, BOX_OFFICE_STUDIOS))


def register(app: Dash) -> None:
    """Attach this module's callbacks to ``app``."""
    @app.callback(
        Input('toggle-movie-box-office', 'n_clicks'),
        prevent_initial_call=True,
    )
    def warm_box_office_on_open(n_clicks):
        # Opening the panel starts loading every button, so the click that
        # follows a second later usually finds its rows already cached.
        # (On close, or when already cached, this is a cheap no-op.)
        if n_clicks:
            threading.Thread(target=_warm_studios, name="boxoffice-warm", daemon=True).start()

    @app.callback(
        Output('movie-box-office-container', 'children'),
        Input('movie-search-button', 'n_clicks'),
        Input('movie-search-input', 'n_submit'),
        Input('box-office-filter', 'value'),
        State('movie-search-input', 'value')
    )
    def update_movie_box_office(n_clicks, n_submit, studio_filter, movie_name):
        ctx = dash.callback_context
        if not ctx.triggered:
            return []
        triggered_id = ctx.triggered[0]['prop_id'].split('.')[0]

        if triggered_id == 'box-office-filter' and not movie_name:
            if not studio_filter:
                return []

            # Every selected button's rows, fetched side by side (cached).
            with ThreadPoolExecutor(max_workers=6) as executor:
                results = [row for rows in executor.map(studio_rows, studio_filter) for row in rows]

            results.sort(key=lambda m: (m.get('release_date') or '', m.get('title') or ''), reverse=True)
            return func.format_box_office_results(results) if results else html.Div("No movies found", style={'color': '#888'})

        if triggered_id not in ['movie-search-button', 'movie-search-input']:
            return []
        if not movie_name:
            return []

        results = func.search_movie_box_office(movie_name)

        if studio_filter:
            filtered_results = []
            franchise_checks = {
                'marvel': ['marvel', 'mcu'],
                'dcu': ['dc', 'dceu', 'dc universe'],  # Changed from 'dc' to 'dcu'
                'starwars': ['star wars'],
                'avp': ['alien', 'predator', 'avp']
            }
            for res in results:
                title_lower = res['title'].lower()
                for studio in studio_filter:
                    if any(keyword in title_lower for keyword in franchise_checks.get(studio, [])):
                        filtered_results.append(res)
                        break
            results = filtered_results

        if not results:
            return html.Div(
                "🎬 No results found. Please try another title.",
                style={'padding': '12px', 'color': 'red', 'backgroundColor': '#ffeeee', 'borderRadius': '6px', 'marginTop': '10px'}
            )

        return func.format_box_office_results(results)


