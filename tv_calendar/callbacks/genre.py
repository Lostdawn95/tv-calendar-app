"""Upcoming Movies panel, filtered by franchise universe."""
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
from ..api.franchises import FRANCHISES, fetch_grouped_upcoming
from ..domain.watchlist import WatchlistIndex
from ..ui.upcoming_movies import build_movie_cards, merge_groups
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
from ..infra.http import session
from ..infra.logging_setup import get_logger
from ..state import state
from ..ui import components, options, theme as style, tokens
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
        Output('genre-upcoming-container', 'children'),
        Input('genre-filter', 'value'),
        State('theme-toggle', 'value'),  # State: markup is theme-adaptive (CSS variables)
        Input('movie-upcoming-search-button', 'n_clicks'),
        Input('movie-upcoming-search-input', 'n_submit'),
        Input('refresh-trigger', 'data'),    # keeps "✓ on your list" badges current
        Input('edit-action', 'data'),
        State('movie-upcoming-search-input', 'value'),
    )
    def update_genre_filtered_upcoming(selected_genres, theme_value, _n_clicks, _n_submit,
                                       _refresh, _edit, search_query):
        """Upcoming movies for the selected buttons, as TV-style cards.

        Sourced from TMDB company/keyword metadata via
        :mod:`tv_calendar.api.franchises` (🔥 = films from the major studios).
        Every selected button's films are merged into one date-ordered,
        numbered list; the search box filters it by title, as the TV widget's
        does. The legacy Trakt path is kept as a fallback for an empty result.
        """
        is_dark_theme = bool(theme_value) and 'dark' in theme_value
        muted = tokens.TEXT_MUTED
        if not selected_genres:
            return html.Div("Select a button above to see upcoming movies",
                            style={'color': muted, 'textAlign': 'center', 'padding': '20px',
                                   'fontSize': '14px'})

        query = (search_query or "").strip().lower()
        try:
            grouped = fetch_grouped_upcoming(selected_genres, pages=3)
            failed = False
        except Exception as exc:
            log.warning("Franchise discovery failed (%s); using legacy path.", exc)
            grouped, failed = {}, True

        if not grouped and not failed and not query:
            # TMDB answered: these franchises simply have nothing dated yet
            # (🦖 Jurassic, between sequels). Say so; the old Trakt fallback
            # (403 since 2026) could only add noise or nothing.
            names = ", ".join(FRANCHISES[k].label for k in selected_genres if k in FRANCHISES)
            what = f"{names} films" if names else "movies"
            return html.Div(f"No upcoming {what} with a release date on TMDB yet",
                            style={'color': muted, 'textAlign': 'center', 'padding': '20px',
                                   'fontSize': '14px'})

        if grouped:
            rows = merge_groups(grouped)
            if query:
                rows = [r for r in rows if query in r[0].title.lower()]
            try:
                watchlist = WatchlistIndex(load_current_data())
            except Exception as exc:
                log.warning("Couldn't check the watchlist for movie results: %s", exc)
                watchlist = WatchlistIndex(None)
            return build_movie_cards(rows, is_dark_theme, watchlist,
                                     limit=config.upcoming_tv_show_display_count)

        log.info("Franchise discovery returned nothing; falling back to Trakt path.")
        return _legacy_update_genre_filtered_upcoming(selected_genres, theme_value)

    def _legacy_update_genre_filtered_upcoming(selected_genres, theme_value):
        """Original Trakt + title-keyword implementation, preserved verbatim."""
        if not selected_genres:
            return html.Div("Select a universe to view upcoming movies", style={'color': '#888'})

        # Map “marvel” filter key to the same; pass others through unchanged
        universe_map = {"marvel": "marvel"}
        selected_universes = [universe_map.get(g, g) for g in selected_genres]

        is_dark         = 'dark' in theme_value
        font_color      = config.COLOR_TEXT_DARK   if is_dark else config.COLOR_TEXT_LIGHT
        card_border     = config.COLOR_BORDER_DARK if is_dark else config.COLOR_BORDER_LIGHT
        secondary_color = '#aaa' if is_dark else '#555'
        today           = datetime.now().date()

        all_movies = []
        try:
            # (1) Fetch a DataFrame of upcoming movies
            df = func.fetch_and_group_anticipated_movies(universe_filter=",".join(selected_universes))

            for _, row in df.iterrows():
                original_title = row.get('Title', 'Untitled').strip()
                # Clean title for lookups (strip trailing year, lowercase)
                title_clean_raw = re.sub(r'\s+\d{4}$', '', original_title, flags=re.IGNORECASE).lower()

                # Identify universe (lowercased)
                universe = str(row.get("universe", "")).strip().lower()

                # Normalize poster_url from Trakt
                poster_url = str(row.get('poster_url', '')).strip()
                if poster_url.startswith('//'):
                    poster_url = f"https:{poster_url}"
                elif poster_url.startswith('/'):
                    poster_url = f"https://trakt.tv{poster_url}"
                elif not poster_url.startswith('http'):
                    poster_url = 'https://via.placeholder.com/154x231?text=No+Poster'

                # Default values for non-Marvel entries
                tmdb_id     = row.get('tmdb_id')
                il_release  = row.get('il_release')
                rt_url      = row.get('rt_url')
                trailer_url = row.get('trailer_url')

                # (2) If this movie belongs to Marvel Universe, enrich further
                if "marvel" in universe:
                    # 2.1) Ensure we have a TMDb ID
                    if not tmdb_id or str(tmdb_id).lower() in ("nan", "none", ""):
                        tmdb_id = func.get_tmdb_id(title_clean_raw, config.TMDB_API_KEY, session)

                    # 2.2) IL release date (priority over global)
                    if tmdb_id:
                        il_release = func.get_israel_release_date(tmdb_id, config.TMDB_API_KEY, session)

                    # 2.3) Rotten Tomatoes link (build using slug)
                    rt_url = func.make_rt_url(title_clean_raw)

                    # 2.4) Try to fetch Marvel‐channel video (Trailer > Teaser > Title match)
                    trailer_url = func.fetch_marvel_video_from_html(original_title)

                    # 2.5) If no Marvel‐channel video found, fallback to TMDb “trailer”
                    if not trailer_url and tmdb_id:
                        trailer_url = func.get_tmdb_trailer_url(
                            tmdb_id, config.TMDB_API_KEY, session, search_type="trailer"
                        )

                    # 2.6) If still none, fallback to TMDb “teaser”
                    if not trailer_url and tmdb_id:
                        trailer_url = func.get_tmdb_trailer_url(
                            tmdb_id, config.TMDB_API_KEY, session, search_type="teaser"
                        )

                # (3) Add the movie to our list
                release_date = row.get('Date')
                all_movies.append({
                    "id": tmdb_id,
                    "title": original_title,
                    "release_date": release_date,
                    "poster_url": poster_url,
                    "url": row.get('URL'),
                    "genres": row.get('genres'),
                    "il_release": il_release,
                    "rt_url": rt_url,
                    "trailer_url": trailer_url,
                    "studio": universe
                })

        except Exception as e:
            log.error(f"Fetch error: {e}")

        # (4) If no movies, show a placeholder
        if not all_movies:
            return html.Div("No upcoming movies found", style={'color': secondary_color})

        # --------------------------------------
        # (5) Sort by IL release date first, then by global release date
        # --------------------------------------
        def get_sort_date(movie):
            try:
                if movie.get('il_release'):
                    return datetime.strptime(movie['il_release'], "%Y-%m-%d").date()
                rd = movie['release_date']
                if isinstance(rd, str):
                    return datetime.strptime(rd, "%d/%m/%Y").date()
                return rd
            except:
                return datetime.max.date()

        all_movies.sort(key=lambda x: get_sort_date(x))

        # --------------------------------------
        # (6) Styles for each movie card
        # --------------------------------------
        movie_card_style = {
            'display': 'flex',
            'alignItems': 'center',
            'marginBottom': '15px',
            'padding': '10px',                                    # 10px padding all around
            'borderBottom': f'1px solid {card_border}',
            'backgroundColor': config.COLOR_DARK_PANEL if is_dark else config.COLOR_LIGHT_BG,
            'borderRadius': '8px',
            'position': 'relative'
        }
        add_button_style = {
            'position': 'absolute',
            'top': '8px',
            'right': '10px',                                      # ← now 10px, to match card’s 10px padding
            'cursor': 'pointer',
            'fontSize': '22px',
            'zIndex': 2,
            'color': '#4CAF50',
            'transition': 'transform 0.2s ease',
            ':hover': {
                'transform': 'scale(1.2)'
            }
        }

        # --------------------------------------
        # (7) Build the list of cards
        # --------------------------------------
        items = []
        for movie in all_movies:
            title        = movie.get('title', 'Untitled')
            poster_url   = movie.get('poster_url', 'https://via.placeholder.com/154x231?text=No+Poster')
            if not isinstance(poster_url, str) or not poster_url.startswith('http'):
                poster_url = 'https://via.placeholder.com/154x231?text=No+Poster'

            il_release   = movie.get('il_release')
            release_date = movie.get('release_date')
            trailer_url  = movie.get('trailer_url')
            tmdb_id      = movie.get('id')
            rt_url       = movie.get('rt_url')
            universe     = movie.get('studio', '').lower()

            # (7.1) Compute “days until” and date display (give IL priority)
            try:
                if il_release:
                    countdown_date = datetime.strptime(il_release, "%Y-%m-%d").date()
                    days_until     = (countdown_date - today).days
                    date_str       = countdown_date.strftime('%b %d, %Y')
                    date_children  = [f"🗓 {date_str} (IL)"]
                elif release_date:
                    rd = release_date
                    if isinstance(rd, str):
                        countdown_date = datetime.strptime(rd, "%d/%m/%Y").date()
                    else:
                        countdown_date = rd
                    days_until    = (countdown_date - today).days
                    date_str      = countdown_date.strftime('%b %d, %Y')
                    date_children = [f"🗓 {date_str}"]
                else:
                    date_children = ["🗓 TBA"]
                    days_until    = None
            except:
                date_children = ["🗓 TBA"]
                days_until    = None

            # (7.1b) 🇮🇱 Planet's date beats TMDB's IL date: the countdown follows it
            try:
                from ..api.planet import israel_release
                from ..ui import israel
                rd_year = None
                if release_date:
                    rd_year = (datetime.strptime(release_date, "%d/%m/%Y").year
                               if isinstance(release_date, str) else release_date.year)
                planet = israel_release(movie.get('title') or "", rd_year)
                if planet is not None:
                    days_until = (planet.day - today).days
                    shown = [c for c in date_children if "(IL)" not in str(c)]
                    if shown == [] and release_date:
                        shown = [f"🗓 {(datetime.strptime(release_date, '%d/%m/%Y').date() if isinstance(release_date, str) else release_date).strftime('%b %d, %Y')}"]
                    date_children = [*shown, " ", israel.chip(planet)]
            except Exception:
                pass

            link = movie.get('url') or f"https://www.themoviedb.org/movie/{tmdb_id}"

            # (7.2) Build the row‐2 icons for Marvel movies
            icons_in_row2 = []
            if "marvel" in universe:
                if trailer_url:
                    icons_in_row2.append(
                        html.A(
                            html.Img(
                                src=config.YOUTUBE,
                                style={'height': '20px', 'marginLeft': '8px'}
                            ),
                            href=trailer_url,
                            target='_blank'
                        )
                    )
                if rt_url:
                    icons_in_row2.append(
                        html.A(
                            html.Img(
                                src=config.RottenTomato,
                                style={'height': '20px', 'marginLeft': '8px'}
                            ),
                            href=rt_url,
                            target='_blank'
                        )
                    )

            # (7.3) Make the “details” container flex:1 so Row 2 can stretch to the right edge
            details_div = html.Div([
                # Row 1: Title
                html.Div([
                    html.A(
                        title,
                        href=link,
                        target="_blank",
                        style={
                            'fontWeight': 'bold',
                            'color': font_color,
                            'textDecoration': 'none',
                            'fontSize': '16px'
                        }
                    )
                ], style={'display': 'flex', 'alignItems': 'center'}),

                # Row 2: Date + days on left; icons absolutely positioned at right
                html.Div([
                    # (A) date + days
                    html.Span(
                        date_children,
                        style={'color': secondary_color, 'marginRight': '20px', 'fontSize': '14px'}
                    ),
                    html.Span(
                        f"⏳ {days_until} days" if days_until is not None else "⏳ Date TBA",
                        style={
                            'color': '#4CAF50' if (days_until or 0) >= 0 else '#e53935',
                            'fontSize': '14px',
                            'marginRight': '20px'
                        }
                    ),

                    # (B) icons container: absolutely placed at right: 0 within this Row 2
                    html.Div(
                        icons_in_row2,
                        style={
                            'position': 'absolute',
                            'right': '0',
                            'top': '0',
                            'display': 'flex',
                            'alignItems': 'center'
                        }
                    )
                ],
                style={
                    'margin': '8px 0',
                    'display': 'flex',
                    'alignItems': 'center',
                    'position': 'relative'   # ← needed so the icons’ absolute: right:0 refers to Row 2’s right edge
                }),

                # Row 3: Genres
                html.Div(
                    movie.get('genres', ''),
                    style={
                        'color': secondary_color,
                        'fontSize': '13px',
                        'marginTop': '8px'
                    }
                ) if movie.get('genres') else None

            ], style={'flex': 1})  # ← this “details_div” now fills all space to the card’s right edge

            # (7.4) Assemble the card: plus‐button, poster image, and details_div
            items.append(html.Div([
                # “+” button (absolutely positioned at top-right: 10px)
                html.Div(
                    "➕",
                    id={'type': 'add-show-button', 'index': f"movie|{tmdb_id}|{title}"},
                    n_clicks=0,
                    style=add_button_style
                ),

                # Poster image on the left
                html.Img(
                    src=poster_url,
                    style={
                        'height': '120px',
                        'width': '80px',
                        'objectFit': 'cover',
                        'borderRadius': '8px',
                        'marginRight': '15px',
                        'border': f'1px solid {card_border}'
                    },
                    alt=f"{title} poster"
                ),

                # The details column (flex:1 => spans from after poster to card’s right edge)
                details_div

            ], style=movie_card_style))

        return html.Div(items, style={'paddingTop': '10px'})


