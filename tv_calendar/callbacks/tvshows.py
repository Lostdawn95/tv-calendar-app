"""Upcoming TV Shows panel (network discovery + search)."""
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
from ..api.anime_seasons import fetch_by_studio
from ..domain.watchlist import WatchlistIndex
from ..excel.service import load_current_data
from ..ui import badges
from ..ui.upcoming_movies import pill_row, title_style, trailer_button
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
from ..infra import http
from ..infra.http import session
from ..infra.logging_setup import get_logger
from ..state import state
from ..ui import components, options, theme as style
from ..ui.hype import hype_meter
from ..ui.calendar_view import (
    create_calendar_grid,
    generate_calendar_from_dicts,
    get_checkbox_id,
    shifted_weekdays,
)

log = get_logger(__name__)


def _mal_id(url) -> str:
    """The MyAnimeList id in a MAL page URL, or '' (e.g. an AniList URL)."""
    m = re.search(r"myanimelist\.net/anime/(\d+)", str(url or ""))
    return m.group(1) if m else ""

def search_tv_shows(selected_filters, search_query):
    results = []
    today = datetime.today().date()
    NEW_SHOW_MAX_SEASONS = 1
    NEW_STATUS = "In Production"

     # Thread worker for fetching show details
    def fetch_show_details(show, network_name, is_marvel=False):  # Now accepts 3 parameters
        try:
            with http.get(f"{config.TMDB_API_BASE}/tv/{show['id']}",
                            params={"api_key": config.TMDB_API_KEY},
                            timeout=5) as response:
                details = response.json()
    
            # Get actual network names from API response
            networks = details.get('networks', [])
            actual_network = networks[0].get('name', 'Unknown') if networks else network_name
            
            # Normalize HBO-related network names
            network_map = {
                'HBO Max': 'MAX',
                'hbo max': 'MAX',
                'HBO': 'HBO',
                'hbomax': 'MAX'
            }
            network_name = network_map.get(actual_network, actual_network)
    
            season_count = details.get('number_of_seasons', 0)
            status = details.get('status', '')
            air_date = datetime.strptime(show['air_date'], "%Y-%m-%d").date() if show.get('air_date') else None
            is_new = "NEW!" if ((air_date and air_date > date.today()) or 
                               (season_count <= 1 and status == "In Production")) else ""
    
            return {
                'title': show.get('title') or show.get('name') or 'Untitled',
                'is_new': bool(is_new),
                'poster': f"https://image.tmdb.org/t/p/w185{show.get('poster_path','')}",
                'air_date': show.get('air_date', ''),
                'type': 'marvel' if is_marvel else 'network',
                'network': network_name.upper(),
                'id': show['id'],
                'seasons': season_count,
                'status': status,
                'overview': details.get('overview', ''),
                'url': f"https://www.themoviedb.org/tv/{show['id']}",
                'popularity': details.get('popularity'),
            }
        except Exception as e:
            log.error(f"Error processing {network_name} show: {str(e)}")
            return None

    # Main processing function for networks
    def process_network(network):
        try:
            # Check if the selected network is HBO to include all related network IDs
            if network == 'hbo':
                 network_ids = [
                     config.NETWORK_IDS['hbo'], 
                     config.NETWORK_IDS['hbomax'], 
                     config.NETWORK_IDS['max']
                 ]
            elif network == 'amazon':
                 network_ids = [
                     config.NETWORK_IDS['amazon'],
                     config.NETWORK_IDS['amazonprimevideo']
                 ]
            else:
                 network_ids = [config.NETWORK_IDS[network]]

            shows = []
            for nid in network_ids:
                # Fetch shows for each network ID
                shows += fetch_upcoming_or_returning_shows([nid])
            
            with ThreadPoolExecutor(max_workers=min(32, os.cpu_count() + 4)) as detail_executor:
                futures = [
                    detail_executor.submit(
                        fetch_show_details, 
                        show,
                        network,
                        network == 'marvel'
                    ) for show in shows
                ]
                
                for future in as_completed(futures):
                    result = future.result()
                    if result:
                        results.append(result)
        except Exception as e:
            log.error(f"{network} API error: {str(e)}")

    # Parallel network processing
    with ThreadPoolExecutor(max_workers=min(32, os.cpu_count() + 4)) as network_executor:
        networks_to_process = []
        if 'marvel' in selected_filters:
            networks_to_process.append('marvel')
        
        other_networks = [
            n for n in selected_filters 
            if n in config.NETWORK_IDS and n != 'marvel'
        ]
        networks_to_process.extend(other_networks)

        network_executor.map(process_network, networks_to_process)

    # MAL scraping (unchanged from original)
    mal_results = []
    if 'mal' in selected_filters:
        try:
            url = "https://myanimelist.net/topanime.php?type=upcoming"
            headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}
            response = http.get(url, headers=headers, timeout=10)
            soup = BeautifulSoup(response.text, 'html.parser')
            
            for index, row in enumerate(soup.select('tr.ranking-list')[:config.number_of_mal_upcoming_results], start=1):
                title_elem = row.select_one('.anime_ranking_h3 a')
                if not title_elem:
                    continue

                title = title_elem.text.strip()
                link = title_elem['href']
                rank = index
                
                poster_url, type_, episodes, status, aired, premiered = func.extract_anime_info(link)

                mal_results.append({
                    'title': f"{title} NEW!",
                    'url': link,
                    'type': 'mal',
                    'media_type': type_,
                    'poster': poster_url.replace('/r/96x136/', '/') if poster_url else 'https://via.placeholder.com/150x200?text=No+Poster',
                    'rank': rank,
                    'details': {
                        'episodes': episodes,
                        'status': status,
                        'aired': aired,
                        'premiered': premiered
                    },
                    'air_date': premiered if premiered != 'N/A' else 'Upcoming',
                    'network': 'MyAnimeList',
                    'seasons': 1,
                    'is_new': "NEW!"
                })
        except Exception as e:
            log.error(f"MAL Scraping Error: {str(e)}")

    # Studio browse: reuses the same anime-card shape ('type': 'mal') as the
    # MAL block above, since these are the same kind of result — a poster-
    # forward anime card with an episode count and a studio name — not a
    # different layout that would need its own renderer.
    studio_results = []
    selected_studios = [s for s in selected_filters if s in
                        {name.lower() for name in config.anime_studios}]
    for studio_key in selected_studios:
        studio_name = next((n for n in config.anime_studios if n.lower() == studio_key), studio_key)
        try:
            records, provider = fetch_by_studio(studio_name)
        except Exception as e:
            log.warning(f"Studio browse failed for {studio_name!r}: {e}")
            continue

        for rank, item in enumerate(records[:config.number_of_mal_upcoming_results], start=1):
            title = (item.get("title_english") or item.get("title") or "Unknown").strip()
            episodes = item.get("episodes")
            score = item.get("score")
            image = (item.get("images") or {}).get("jpg", {}).get("image_url", "")
            broadcast = (item.get("broadcast") or {}).get("string", "")
            studio_results.append({
                'title': title,
                'url': item.get("url", "#"),
                'type': 'mal',
                'media_type': 'anime',
                'poster': image or 'https://via.placeholder.com/150x200?text=No+Poster',
                'rank': rank,
                'details': {
                    'episodes': episodes if episodes else 'N/A',
                    'status': 'N/A',
                    'aired': broadcast or 'N/A',
                    'premiered': broadcast or 'N/A',
                },
                'air_date': broadcast if broadcast else 'Upcoming',
                'network': studio_name,
                'seasons': 1,
                'is_new': '',
                'score': score,
            })

    # Combine and filter results (unchanged from original)
    all_results = mal_results + studio_results + results

    if search_query:
        query_lower = search_query.lower()
        all_results = [r for r in all_results if query_lower in r['title'].lower()]

    non_mal = sorted(
        [r for r in all_results if r['type'] != 'mal'],
        key=lambda x: x.get('air_date', '9999-99-99')
    )
    
    mal_sorted = sorted(
        [r for r in all_results if r['type'] == 'mal'],
        key=lambda x: x['rank']
    )

    return (mal_sorted + non_mal)[:config.upcoming_tv_show_display_count]


#: Last discovery result: ``(key, monotonic_time, shows)``. See
#: ``_shows_for_render`` for why.
_last_search: tuple | None = None


def _shows_for_render(combined_filters, search_query, data_only_trigger: bool):
    """``search_tv_shows`` with a reuse path for data-only re-renders.

    PERF: this panel listens to 'refresh-trigger' / 'watched-trigger' only so
    its "On your list · N watched" badges stay current. The discovery itself
    (TMDB per-network discover + one uncached detail call per show + up to 25
    MyAnimeList page scrapes) does not depend on the data file at all, yet it
    used to re-run in full on every checkbox tick / add / edit. Now, when the
    trigger is data-only and the filters + query are unchanged, the previous
    result is reused (for at most CACHE_TTL_SECONDS) and only the badges are
    rebuilt. The search button, Enter and any filter change always fetch.
    """
    global _last_search
    key = (tuple(combined_filters), search_query or "")
    now = time.monotonic()
    if (data_only_trigger and _last_search is not None and _last_search[0] == key
            and now - _last_search[1] < config.CACHE_TTL_SECONDS):
        return list(_last_search[2])
    shows = search_tv_shows(combined_filters, search_query)
    _last_search = (key, now, list(shows))
    return shows


def register(app: Dash) -> None:
    """Attach this module's callbacks to ``app``."""
    @app.callback(
        Output('tvshow-results-container', 'children'),
        [Input('tvshow-search-button', 'n_clicks'),
         Input('tvshow-search-input', 'n_submit'),
         Input('tvshow-filter', 'value'),
         Input('studio-filter', 'value'),
        Input('refresh-trigger', 'data'),
         Input('watched-trigger', 'data'),   # "· N watched" badges
         Input('edit-action', 'data'),       # ✏️ edits/deletes change badges too
         Input('day-range-trigger', 'data')],  # was delivered via refresh-trigger
        [State('tvshow-search-input', 'value'),
         State('theme-toggle', 'value')]
    )

    def update_tvshow_results(n_clicks, n_submit, selected_filters, selected_studios, refresh_trigger,
                              watched_trigger, edit_action, day_range_trigger, search_query, theme_value):
        ctx = dash.callback_context
        if not ctx.triggered:
            return []
        # 'day-range-trigger' keeps exactly the treatment it had when it
        # arrived as a 'refresh-trigger' bump.
        data_only_trigger = ctx.triggered_id in ('refresh-trigger', 'watched-trigger',
                                                 'edit-action', 'day-range-trigger')

        is_dark = 'dark' in theme_value
        bg_color = config.COLOR_DARK_PANEL if is_dark else config.COLOR_LIGHT_BG
        text_color = config.COLOR_TEXT_DARK if is_dark else config.COLOR_TEXT_LIGHT
        border_color = config.COLOR_BORDER_DARK if is_dark else config.COLOR_BORDER_LIGHT
        secondary_color = '#aaa' if is_dark else '#555'

        # search_tv_shows discriminates network vs 'mal' vs studio values by
        # membership test, so the two checklists' selections simply combine
        # into one list rather than needing a separate parameter.
        combined_filters = list(selected_filters or []) + list(selected_studios or [])
        shows = _shows_for_render(combined_filters, search_query, data_only_trigger)
    
        seen_keys = set()
        deduped_shows = []
        for show in shows:
            key = f"{show.get('title', '').strip().lower()}|{show.get('network', '').strip().lower()}"
            if key not in seen_keys:
                seen_keys.add(key)
                deduped_shows.append(show)
        shows = deduped_shows

        # Which of these are already in the workbook? Built once, not per card.
        try:
            watchlist = WatchlistIndex(load_current_data())
        except Exception as e:
            log.warning(f"Couldn't check the watchlist for TV results: {e}")
            watchlist = WatchlistIndex(None)

        cards = []
        base_card_style = {
            'padding': '12px',
            'marginBottom': '10px',
            'backgroundColor': bg_color,
            'color': text_color,
            'borderRadius': '8px',
            'border': f'1px solid {border_color}',
            'display': 'flex',
            'transition': 'all 0.2s ease',
            'boxShadow': '0 2px 4px rgba(0,0,0,0.1)',
            'position': 'relative',
            'overflow': 'visible'
        }

        image_style = {
            'height': '170px',
            'width': '102px',
            'objectFit': 'cover',
            'borderRadius': '4px',
            'marginRight': '15px',
            'flexShrink': '0'
        }

        network_colors = {
            'MARVEL': {'bg': '#E62429', 'color': 'white'},
            'DISNEY': {'bg': '#26B2AA', 'color': 'white'},
            'NETFLIX': {'bg': '#B00710', 'color': 'white'},
            'HBO': {'bg': '#000000', 'color': 'white'},
            'HBO MAX': {'bg': '#000000', 'color': 'white'},
            'MAX': {'bg': '#000000', 'color': 'white'},
            'HULU': {'bg': '#1CE783', 'color': 'black'},
            'FX': {'bg': '#FFD700', 'color': 'black'},
            'AMAZON': {'bg': '#003366', 'color': 'white'},
            'CW': {'bg': '#FFA500', 'color': 'white'},
            'AMC': {'bg': '#8B4513', 'color': 'white'},
            'HISTORY': {'bg': '#DAA520', 'color': 'white'},
            'APPLE': {'bg': 'white', 'color': 'black', 'border': '1.5px solid rgba(0, 0, 0, 0.7)'},
        }

        for idx, show in enumerate(shows, 1):
            if show.get('type') == 'mal':
                details = show.get('details', {})
                cards.append(
                    html.Div([
                            html.Div(
                                "➕",
                                # MAL cards carry no TMDB id (➕ looks it up by
                                # title) but do carry the MAL id, used for the link.
                                id={'type': 'add-show-button',
                                    'index': f"anime|{_mal_id(show.get('url'))}|{show['title']}"},
                                n_clicks=0,
                                style={
                                    'position': 'absolute',
                                    'top': '8px',
                                    'right': '12px',
                                    'cursor': 'pointer',
                                    'fontSize': '22px',
                                    'zIndex': 2,
                                    'color': '#4CAF50',  # Green color for visibility
                                    ':hover': {'transform': 'scale(1.2)'},
                                    'transition': 'transform 0.2s ease'
                                }
                            ),
                    # Numbering element
                    html.Div(
                        str(idx),
                        style={
                            'position': 'absolute',
                            'bottom': '8px',
                            'right': '12px',
                            'background': 'linear-gradient(135deg, #00C9FF, #92FE9D)',
                            'color': 'black',
                            'borderRadius': '50%',
                            'width': '28px',
                            'height': '28px',
                            'display': 'flex',
                            'alignItems': 'center',
                            'justifyContent': 'center',
                            'fontSize': '13px',
                            'fontWeight': 'bold',
                            'boxShadow': '0 0 6px rgba(0, 201, 255, 0.5)'
                        }
                    ),
                    html.Img(
                        src=show['poster'],
                        style={
                            'height': '170px',
                            'width': '102px',
                            'objectFit': 'cover',
                            'borderRadius': '4px',
                            'marginRight': '15px',
                            'flexShrink': '0'
                        },
                        alt=f"{show['title']} poster"
                    ),
                    html.Div([
                        # The scraped title carries a " NEW!" suffix; the NEW!
                        # pill below already says it.
                        html.A(show['title'].removesuffix(" NEW!"), href=show['url'], target="_blank",
                               style=title_style(text_color)),
                        pill_row([
                            html.Span(f"Rank #{show['rank']}", style={
                                'backgroundColor': '#2E51A2',
                                'color': 'white',
                                'padding': '2px 8px',
                                'borderRadius': '12px',
                                'fontSize': '12px',
                                'whiteSpace': 'nowrap'
                            }),
                            html.Span("Top Upcoming", style={
                                'backgroundColor': '#E84188',
                                'color': 'white',
                                'padding': '2px 8px',
                                'borderRadius': '12px',
                                'fontSize': '12px',
                                'whiteSpace': 'nowrap'
                            }),
                            html.Span("NEW!", style={
                                'background': 'linear-gradient(135deg, #FF6FD8, #3813C2)',
                                'color': 'white',
                                'padding': '2px 8px',
                                'borderRadius': '12px',
                                'fontSize': '12px',
                                'fontWeight': 'bold',
                                'display': 'inline-block',
                                'boxShadow': '0 0 8px rgba(255, 111, 216, 0.6)'
                            }),
                            badges.tracked_badge(
                                watchlist.find(show.get('title', ''), show.get('id')),
                                compact=False,
                            ),
                        ]),
                        html.Div(style={'height': '10px'}),
                        html.Div([
                            html.Div([
                                html.Span("Status: ", style={'fontWeight': 'bold'}),
                                html.Span(details.get('status', 'Unknown'))
                            ], style={'marginBottom': '6px'}),
                            html.Div([
                                html.Span("Date: ", style={'fontWeight': 'bold'}),
                                html.Span(details.get('aired', 'Unknown'))
                            ], style={'marginBottom': '6px'}),
                            html.Div([
                                html.Span("Premiered: ", style={'fontWeight': 'bold'}),
                                html.Span(details.get('premiered', 'Unknown'))
                            ])
                        ], style={
                            'color': secondary_color,
                            'fontSize': '14px',
                            'lineHeight': '1.4',
                            'marginBottom': '12px'
                        }),
                        html.Div([
                            html.Span(f"Episodes: {details.get('episodes', 'Unknown')}", style={
                                'color': '#2196F3',
                                'marginRight': '15px',
                                'fontSize': '14px'
                            }),
                            html.Span(f"Type: {show.get('media_type', 'UNKNOWN').upper()}", style={
                                'color': '#FF9800' if show.get('media_type') == 'movie' else '#4CAF50',
                                'fontSize': '14px',
                                'flex': '1'
                            }),
                            # No TMDB id on MAL cards: ▶ opens a YouTube search.
                            trailer_button("anime", None, show['title'].removesuffix(" NEW!")),
                        ], style={'marginTop': 'auto', 'display': 'flex', 'alignItems': 'center',
                                  'flexWrap': 'wrap', 'gap': '4px', 'paddingRight': '36px'})
                    ], style={'flex': 1, 'display': 'flex', 'flexDirection': 'column', 'minWidth': 0})
                ], style={**base_card_style, 'alignItems': 'flex-start'}))
        
            else:
                try:
                    air_date = datetime.strptime(show['air_date'], "%Y-%m-%d").date()
                    days_until = (air_date - datetime.today().date()).days
                    countdown_text = (
                        f"Airs in {days_until} day{'s' if days_until > 1 else ''}" if days_until > 0 else
                        "Airing now" if days_until == 0 else
                        f"Aired {abs(days_until)} day{'s' if abs(days_until) > 1 else ''} ago"
                    )
                    air_date_str = air_date.strftime("%b %d, %Y")
                except:
                    countdown_text = "TBA"
                    air_date_str = "Coming Soon"

                network = show.get('network', '').upper()
                net_colors = network_colors.get(network, {'bg': '#666', 'color': 'white'})

                cards.append(
                    html.Div([
                       html.Div(
                            "➕",
                            id={'type': 'add-show-button', 'index': f"tv|{show['id']}|{show['title']}"},
                            n_clicks=0,
                            style={
                                'position': 'absolute',
                                'top': '8px',
                                'right': '12px',
                                'cursor': 'pointer',
                                'fontSize': '22px',
                                'zIndex': 2,
                                'color': '#4CAF50',  # Green color for visibility
                                ':hover': {'transform': 'scale(1.2)'},
                                'transition': 'transform 0.2s ease'
                            }
                        ),
                    # Numbering element
                    html.Div(
                        str(idx),
                        style={
                            'position': 'absolute',
                            'bottom': '8px',
                            'right': '12px',
                            'background': 'linear-gradient(135deg, #00C9FF, #92FE9D)',
                            'color': 'black',
                            'borderRadius': '50%',
                            'width': '28px',
                            'height': '28px',
                            'display': 'flex',
                            'alignItems': 'center',
                            'justifyContent': 'center',
                            'fontSize': '13px',
                            'fontWeight': 'bold',
                            'boxShadow': '0 0 6px rgba(0, 201, 255, 0.5)'
                        }
                    ),
                    html.Img(src=show['poster'], style=image_style, alt=f"{show['title']} poster"),
                    html.Div([
                        # Title on its own line; network, NEW! and the
                        # "✓ On your list" badge share the row below it.
                        html.A(show['title'], href=show['url'], target="_blank",
                               style=title_style(text_color)),
                        pill_row([
                            html.Span(network, style={
                                'backgroundColor': net_colors['bg'],
                                'color': net_colors['color'],
                                'padding': '2px 8px',
                                'borderRadius': '12px',
                                'fontSize': '12px',
                                'whiteSpace': 'nowrap',
                                'border': net_colors.get('border', 'none')
                            }),
                            html.Span("NEW!", style={
                                'background': 'linear-gradient(135deg, #FF6FD8, #3813C2)',
                                'color': 'white',
                                'padding': '2px 8px',
                                'borderRadius': '12px',
                                'fontSize': '12px',
                                'fontWeight': 'bold',
                                'display': 'inline-block' if (
                                    show.get('seasons', 0) == 1 and
                                    show.get('status', '') == 'In Production' and
                                    air_date > datetime.today().date()
                                ) else 'none'
                            }),
                            badges.tracked_badge(
                                watchlist.find(show.get('title', ''), show.get('id'))
                            ),
                        ]),
                        html.Div([
                            html.Span(f"📅 {air_date_str}", style={
                                'color': '#2196F3',
                                'marginRight': '15px',
                                'fontSize': '14px',
                                'whiteSpace': 'nowrap'
                            }),
                            html.Span(f"⏳ {countdown_text}", style={
                                'color': '#4CAF50' if days_until >= 0 else '#e53935',
                                'fontSize': '14px',
                                'whiteSpace': 'nowrap'
                            })
                        ], style={'margin': '10px 0 4px', 'display': 'flex', 'flexWrap': 'wrap',
                                  'rowGap': '2px'}),
                        html.Div(hype_meter(show.get('popularity'), "tmdb"),
                                 style={'marginBottom': '8px'}),
                        html.Div(
                            show['overview'],
                            style={
                                'color': secondary_color,
                                'fontSize': '14px',
                                'lineHeight': '1.4',
                                'marginBottom': '12px'
                            }
                        ),
                        html.Div([
                            html.Span(f"Seasons: {show['seasons']}", style={
                                'color': text_color,
                                'marginRight': '15px',
                                'fontSize': '14px'
                            }),
                            html.Span(f"Status: {show['status']}", style={
                                'color': '#FF9800',
                                'fontSize': '14px',
                                'flex': '1'
                            }),
                            trailer_button("tv", show.get('id'), show['title']),
                        ], style={'marginTop': 'auto', 'display': 'flex', 'alignItems': 'center',
                                  'flexWrap': 'wrap', 'gap': '4px', 'paddingRight': '36px'})
                    ], style={'flex': 1, 'display': 'flex', 'flexDirection': 'column', 'minWidth': 0})
                ], style=base_card_style))

        return cards if cards else html.Div(
            "No upcoming shows found",
            style={
                'color': secondary_color,
                'textAlign': 'center',
                'padding': '20px',
                'fontSize': '14px'
            }
        )


