"""My Upcoming Releases panel."""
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
from ..api.howlongtobeat import get_game_times
from ..api.igdb import search_games
from ..api.rottentomatoes import fetch_rt_summary
from ..api.watch_providers import bulk_watch_providers
from ..constants import DAILY_POP_UP_WINDOW_WIDTH
from ..domain.episodes import (
    fetch_tmdb_releases_by_date,
    fetch_upcoming_or_returning_shows,
    get_show_air_dates_by_id,
    get_show_episode_details,
    infer_season_numbers,
)
from ..domain.progress import parse_watched_dates, progress_bar, season_progress
from ..domain.schedule import build_tv_and_movie_dicts_by_day_show
from ..excel.repository import repository
from ..excel.service import add_show_to_excel, load_current_data, update_excel_with_air_dates
from ..infra import http
from ..infra.http import session
from ..infra.logging_setup import get_logger
from ..infra.prefetch import prefetch as _prefetch
from ..state import state
from ..ui import badges, components, israel, options, theme as style, tokens
from ..ui.igdb_modal import _genre_chip, _platform_label
from ..ui.calendar_view import (
    create_calendar_grid,
    generate_calendar_from_dicts,
    get_checkbox_id,
    shifted_weekdays,
)

log = get_logger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Game metadata (moved here from the old standalone "Upcoming Games" panel).
#
# Excel is the source of truth for *which* games appear and *when* — IGDB is
# consulted only for cover art, genres and platform. A failed or unconfigured
# IGDB lookup is non-fatal: the row still renders with its name and countdown.
# ─────────────────────────────────────────────────────────────────────────────
_game_meta_cache: dict[str, dict | None] = {}


def _get_game_meta(name: str) -> dict | None:
    """Best-effort IGDB lookup for a game already on the sheet, memoised by title."""
    key = name.strip().lower()
    if key in _game_meta_cache:
        return _game_meta_cache[key]
    try:
        hits = search_games(name, limit=1)
    except Exception as e:
        log.warning(f"IGDB lookup failed for game '{name}': {e}")
        hits = []
    meta = hits[0] if hits else None
    _game_meta_cache[key] = meta
    return meta


def _safe_playtime(name: str):
    """Playtime for a game, or ``None``.

    ``get_game_times`` is documented never to raise, but it scrapes a site that
    changes without notice — so the one call site that can take the whole panel
    down with it does not rely on that promise.
    """
    if not getattr(config, "SHOW_PLAYTIMES", True):
        return None
    try:
        return get_game_times(name)
    except Exception as e:
        log.warning(f"Playtime lookup failed for {name!r}: {e}")
        return None


def _game_poster(poster_url: str | None) -> html.Div:
    if poster_url:
        return html.Img(src=poster_url, style={
            'width': '46px', 'height': '62px', 'objectFit': 'cover',
            'borderRadius': '6px', 'flexShrink': '0',
            'boxShadow': '0 2px 6px rgba(0,0,0,0.4)',
        })
    return html.Div("🎮", style={
        'width': '46px', 'height': '62px', 'borderRadius': '6px',
        'backgroundColor': '#2a2c3d', 'display': 'flex',
        'alignItems': 'center', 'justifyContent': 'center',
        'fontSize': '22px', 'flexShrink': '0',
    })


def get_upcoming_season(show_name, release_date):
    """
    Determines the correct season number for the upcoming release panel.
    Uses the smart inference logic to detect if a show has been split.
    """
    try:
        # 1) Get show ID from name
        search_url = f"{config.TMDB_API_BASE}/search/tv?api_key={config.TMDB_API_KEY}&query={show_name}"
        r = http.get(search_url, timeout=5)
        r.raise_for_status()
        results = r.json().get('results', [])
        if not results:
            return 1
        show_id = results[0].get("id")
        
        # 2) Get episodes (this call now triggers the split-detection logic)
        episodes = get_show_episode_details(show_id)
        if not episodes:
            return 1
            
        # 3) The correct season number is simply the highest inferred season found
        # (This will be '2' if a split was detected, or the official TMDB number otherwise)
        max_season = max((ep.get("Inferred Season", 1) for ep in episodes), default=1)
                
        return max_season
        
    except Exception as e:
        log.error(f"⚠️ Error in get_upcoming_season for {show_name}: {e}")
        return 1



def register(app: Dash) -> None:
    """Attach this module's callbacks to ``app``."""
    @app.callback(
        Output('upcoming-releases-container', 'children'),
        Input('upcoming-media-filter', 'value'),
        Input('upcoming-link-filter', 'value'),
        State('theme-toggle', 'value'),  # State: markup is theme-adaptive (CSS variables)
        Input('refresh-trigger', 'data'),
        Input('previous-days-input', 'value'),
        Input('ahead-days-input', 'value'),
        Input('watched-trigger', 'data'),   # season-progress bars show ticks
        # FIX: ✏️ edit/delete only refreshed the calendar, so this panel kept
        # showing the old row (or a deleted one) until something else fired.
        Input('edit-action', 'data'),
        # Output of update_day_ranges: Dash holds this callback until that one
        # has written config.UpcomingAheadDaysFromToday, which the
        # ``ahead_days or config...`` fallback below reads (cleared field / 0).
        # Before pass 2 the same ordering came from refresh-trigger.
        Input('day-range-trigger', 'data'),
        prevent_initial_call=False
    )
    def update_upcoming_releases(media_filter_values, link_filter_values, theme_value, _, prev_days, ahead_days,
                                 _watched=None, _edited=None, _day_range=None):
        # LOAD FRESH DATA
        df = load_current_data()

        # Ensure xlsx is loaded
        if df.empty or "Start date" not in df.columns:
            return html.Div("No upcoming releases found", style={'color': '#888'})

        media_types = [v for v in media_filter_values if v in ["tv", "movie", "game"]]
        show_tmdb = 'include_tmdb' in link_filter_values
        show_rt = 'include_rt' in link_filter_values
        show_mal = 'include_mal' in link_filter_values

        today = date.today()
        # Use user-defined or default day ranges from config
        start_range = today + timedelta(days=(prev_days or config.UpcomingPreviousDaysFromToday))
        end_range = today + timedelta(days=(ahead_days or config.UpcomingAheadDaysFromToday))

        upcoming_items = []

        # Theme-adaptive markup: colours are CSS variables / classes that the
        # stylesheet flips with the toggle, so this (slow) panel renders the
        # same in both themes and no longer re-runs on a theme switch.
        is_dark = False
        secondary_color = tokens.TEXT_MUTED

        # =========================================================
        # PREFETCH — PHASE 1
        #
        # Only the lookups that decide *whether a row appears at all*: a show's
        # episode list, and the cover art for games already inside the date
        # window. Running them concurrently up front means the render loop
        # below reads warm caches instead of blocking request by request.
        #
        # Everything cosmetic (network logos, RT scores, MAL links) is
        # deliberately left to phase 2, once the surviving rows are known —
        # fetching those here would mean paying for rows that get filtered out.
        # =========================================================
        def _rt_url_for(row_name: str, row_media_type: str) -> str:
            return (f"https://www.rottentomatoes.com/"
                    f"{'tv' if row_media_type == 'tv' else 'm'}/{func.slugify(row_name)}")

        def _excel_date_in_window(raw: str) -> bool:
            """Cheap, offline inclusion test for the movie/game rows."""
            try:
                parsed = datetime.strptime(raw, "%d/%m/%Y").date()
            except (ValueError, TypeError):
                return False
            return today <= parsed <= end_range

        tv_ids: list[int] = []
        game_names: list[str] = []

        for _, row in df.iterrows():
            name = str(row.get('Name', '')).strip()
            media_type = str(row.get('Type', 'tv')).strip().lower()
            if not name or media_type not in media_types:
                continue

            tmdb_id = row.get('TMDB ID')
            if media_type == 'tv' and tmdb_id is not None and not pd.isna(tmdb_id):
                tv_ids.append(int(tmdb_id))
            elif media_type == 'game' and _excel_date_in_window(str(row.get('Start date', '')).strip()):
                game_names.append(name)

        # Episode details are the heaviest call, so they get the widest pool.
        _prefetch(get_show_episode_details, tv_ids, workers=12, label="episode details")
        _prefetch(_get_game_meta, game_names, workers=6, label="game metadata")
        if getattr(config, "SHOW_PLAYTIMES", True):
            _prefetch(_safe_playtime, game_names, workers=4, label="playtimes")

        # Iterate over FRESH dataframe
        for _, row in df.iterrows():
            name = str(row.get('Name', '')).strip()
            start_str = str(row.get('Start date', '')).strip()
            media_type = str(row.get('Type', 'tv')).strip().lower()
            link = str(row.get('Link', '')).strip()
            anime_flag = str(row.get('Anime', 'not anime')).strip().lower()
            tmdb_id = row.get('TMDB ID')

            # Basic validation
            if not name or media_type not in media_types:
                continue

            is_anime = anime_flag == "anime"
            is_game = media_type == 'game'

            # Metadata URLs. RT scores, MAL links and network logos are all
            # filled in by phase 2 below, once we know which rows survived —
            # they are placeholders here. Games have no TMDB / Rotten Tomatoes
            # / MyAnimeList presence, so they are skipped entirely.
            rt_url = _rt_url_for(name, media_type) if (show_rt and not is_game) else None
            rt_exists = False
            critics_score = "N/A"
            mal_url = None
            tmdb_url = None

            if show_tmdb and not is_game and tmdb_id and not pd.isna(tmdb_id):
                tmdb_url = f"https://www.themoviedb.org/{media_type}/{int(tmdb_id)}"

            # =========================================================
            # LOGIC: TV Shows (Scans API Episodes)
            # =========================================================
            if media_type == 'tv':
                if not tmdb_id or pd.isna(tmdb_id):
                    continue
            
                try:
                    episodes = get_show_episode_details(int(tmdb_id))
                    if not episodes:
                        continue

                    # PERF: the season slice, its episode total and its
                    # progress were recomputed for EVERY upcoming episode of
                    # the show (and season_progress re-parses every episode's
                    # date). All three depend only on (show, season), so they
                    # are computed once per season here — same function, same
                    # arguments, same results.
                    watched_dates = parse_watched_dates(row.get('Watched'))
                    _season_cache: dict = {}

                    def _season_info(inf_season):
                        if inf_season not in _season_cache:
                            season_eps = [e for e in episodes if e.get("Inferred Season") == inf_season]
                            _season_cache[inf_season] = (
                                max((e.get("Inferred Episode", 0) for e in season_eps), default=0),
                                season_progress(season_eps, watched_dates, season=inf_season),
                            )
                        return _season_cache[inf_season]

                    for ep in episodes:
                        air_str = ep.get("Air Date")
                        if air_str and air_str != "Unknown":
                            try:
                                ep_air_date = datetime.strptime(air_str, "%Y-%m-%d").date()
                            
                                # 1. APPLY DATE SHIFT FOR NON-ANIME (Match Calendar Logic)
                                if not is_anime:
                                    ep_air_date += timedelta(days=1)

                                # 2. FILTER: Strictly Today onwards (and within end_range)
                                if today <= ep_air_date <= end_range:
                                
                                    current_inf_season = ep.get("Inferred Season", 1)
                                
                                    # 3. EPISODE NUMBER FIX: Use raw "Episode" (e.g., 1153) instead of "Inferred" (e.g., 1)
                                    episode_num = ep.get("Inferred Episode", ep.get("Episode"))
                                
                                    # Total count for "Ep X/Y" display
                                    total_in_season, season_prog = _season_info(current_inf_season)

                                    days_until = (ep_air_date - today).days

                                    upcoming_items.append({
                                        'name': name,
                                        'media_type': 'tv',
                                        'start_date': ep_air_date,
                                        'days_until': days_until,
                                        'link': link,
                                        'rt_url': rt_url,
                                        'rt_exists': rt_exists,
                                        'critics_score': critics_score,
                                        'season_number': current_inf_season,
                                        'is_rolling': True,
                                        'next_ep_days': days_until,
                                        'network_logo': None,   # phase 2
                                        'tmdb_id': int(tmdb_id),
                                        'is_anime': is_anime,
                                        'mal_url': mal_url,
                                        'tmdb_url': tmdb_url,
                                        'episode_number': episode_num, 
                                        'total_episodes': total_in_season,
                                        # Season progress: how many of this
                                        # season's aired episodes are ticked.
                                        'progress': season_prog,
                                    })
                            except ValueError:
                                continue
                except Exception as e:
                    log.error(f"Error processing TV show {name}: {e}")
                    continue

            # =========================================================
            # LOGIC: Movies (Excel Date)
            # =========================================================
            elif media_type == 'movie':
                if not start_str:
                    continue
                try:
                    m_start_date = datetime.strptime(start_str, "%d/%m/%Y").date()
                
                    # Movies usually already shifted in Excel, but we enforce the "Today" filter strictly
                    if today <= m_start_date <= end_range:
                        days_until = (m_start_date - today).days
                        upcoming_items.append({
                            'name': name,
                            'media_type': 'movie',
                            'start_date': m_start_date,
                            'days_until': days_until,
                            'link': link,
                            'rt_url': rt_url,
                            'rt_exists': rt_exists,
                            'critics_score': critics_score,
                            'season_number': None,
                            'is_rolling': False,
                            'next_ep_days': None,
                            'network_logo': None,
                            'is_anime': is_anime,
                            'mal_url': mal_url,
                            'tmdb_url': tmdb_url,
                            'episode_number': None,
                            'total_episodes': None,
                            'tmdb_id': int(tmdb_id) if (tmdb_id is not None and not pd.isna(tmdb_id)) else None,
                        })
                except ValueError:
                    continue

            # =========================================================
            # LOGIC: Games (Excel Date — same shape as Movies)
            # =========================================================
            elif media_type == 'game':
                if not start_str:
                    continue
                try:
                    g_start_date = datetime.strptime(start_str, "%d/%m/%Y").date()

                    if today <= g_start_date <= end_range:
                        meta = _get_game_meta(name)
                        upcoming_items.append({
                            'name': name,
                            'media_type': 'game',
                            'start_date': g_start_date,
                            'days_until': (g_start_date - today).days,
                            'link': link,
                            'rt_url': None,
                            'rt_exists': False,
                            'critics_score': "N/A",
                            'season_number': None,
                            'is_rolling': False,
                            'next_ep_days': None,
                            'network_logo': None,
                            'is_anime': False,
                            'mal_url': None,
                            'tmdb_url': None,
                            'episode_number': None,
                            'total_episodes': None,
                            'poster_url': meta['cover_url'] if meta else None,
                            'genres': meta['genres'] if meta else (),
                            'platform': meta['platforms'] if meta else '',
                            'playtime': _safe_playtime(name),
                        })
                except ValueError:
                    continue

        # Final Sort
        upcoming_items.sort(key=lambda x: (x['start_date'], x['name']))

        if not upcoming_items:
            return html.Div("No upcoming releases found", style={'color': secondary_color})

        # =========================================================
        # PREFETCH — PHASE 2, then fill in
        #
        # The cosmetic lookups, now that we know exactly which rows render.
        # A show with a rolling schedule contributes one entry per upcoming
        # episode, so these lists are deduplicated inside _prefetch and the
        # fill-in loop below is pure cache reads.
        # =========================================================
        _prefetch(
            fetch_rt_summary,
            [i['rt_url'] for i in upcoming_items if i.get('rt_url')],
            workers=8, label="RT pages",
        )
        _prefetch(
            func.get_mal_anime_url,
            [i['name'] for i in upcoming_items if show_mal and i['is_anime']],
            workers=4, label="MAL lookups",
        )
        _prefetch(
            func.get_tv_network_logo,
            [i.get('tmdb_id') for i in upcoming_items if i['media_type'] == 'tv'],
            workers=12, label="network logos",
        )

        # Streaming availability, fetched concurrently for the whole list.
        providers_by_id = bulk_watch_providers(
            (i['media_type'], i['tmdb_id']) for i in upcoming_items if i.get('tmdb_id')
        )

        for item in upcoming_items:
            if item.get('rt_url'):
                # One request per page, not two: existence and score together.
                item['rt_exists'], item['critics_score'] = fetch_rt_summary(item['rt_url'])
            if show_mal and item['is_anime']:
                item['mal_url'] = func.get_mal_anime_url(item['name'])
            if item['media_type'] == 'tv' and item.get('tmdb_id'):
                item['network_logo'] = func.get_tv_network_logo(item['tmdb_id'])
            if item.get('tmdb_id'):
                item['providers'] = providers_by_id.get(item['tmdb_id'], ())

        # =========================================================
        # GUI RENDERING
        # =========================================================
        rendered_items = []
        for item in upcoming_items:
            is_game_item = item['media_type'] == 'game'
            if is_game_item:
                left_icon = "🎮"
            else:
                left_icon = "📺" if item['media_type'] == 'tv' else "🎬"
                if item['is_anime']:
                    left_icon = "🍥"
        
            start_str = item['start_date'].strftime('%b %d, %Y')
    
            # PERF: every style below used to be an inline dict, re-serialised
            # on every one of ~80 cards and re-sent on each tick/add/theme
            # change (~120 KiB of a ~530 KiB refresh). They are now classes
            # whose rules (UPCOMING_CSS in ui/assets_css.py) carry exactly
            # the same values. <a> colours stay inline on purpose: the
            # dark-mode stylesheet has a broad ``a { color }`` rule that inline
            # styles beat and a plain class would not.
            name_display = html.Div(f"{left_icon} {item['name']}", className="tvc-upc-name")

            new_tag = None
            if not item['is_rolling'] and item['days_until'] > 0:
                new_tag = html.Span("🆕 NEW", className="tvc-upc-new")

            row1 = html.Div([
                name_display,
                html.Div([
                    html.Span(f"Season {item['season_number']}", className="tvc-upc-season")
                    if item['season_number'] else "",
                    new_tag if new_tag else ""
                ], className="tvc-flex-center")
            ], className="tvc-row-between")

            countdown_content = []
            if item['is_rolling'] and item['next_ep_days'] is not None:
                countdown_content.append(
                    html.Span(f"Next ep in {item['next_ep_days']} days", className="tvc-upc-next")
                )
                if item['episode_number']:
                    # Modified Display for Absolute Numbers (Exxxx)
                    countdown_content.append(
                        html.Span([
                            " ・ Ep ",
                            html.Span(str(item['episode_number']), className="tvc-upc-epnum"),
                            # Only show total if it's a standard season format (small numbers)
                            # otherwise strictly show the absolute number
                            html.Span(f"/{item['total_episodes']}" if (item['total_episodes'] and int(item['episode_number']) < 100) else "", className="tvc-upc-ep")
                        ], className="tvc-upc-ep")
                    )
            else:
                countdown_text = f"In {item['days_until']} days" if item['days_until'] > 0 else "Today"
                countdown_content.append(
                    html.Span(countdown_text, className="tvc-upc-countdown")
                )

            row2 = html.Div([
                html.Div(countdown_content, className="tvc-flex-gap6"),
                html.Div(f"Starts {start_str}", className="tvc-upc-starts")
            ], className="tvc-row-between-mt2")
    
            # Markers all come from ui.badges so they share one scale and sit
            # on the same baseline here, in My Library and in Up Next.
            network_el = badges.network_logo(item['network_logo'], secondary_color)

            icons = []
            if show_mal and item['is_anime'] and item['mal_url']:
                icons.append(badges.mal_icon(item['mal_url']))
            if show_rt and item['rt_exists']:
                icons.append(badges.rt_icon(item['rt_url']))
            if show_tmdb and item.get("tmdb_url"):
                icons.append(badges.tmdb_icon(item['tmdb_url']))
    
            if is_game_item:
                # Games carry genre chips + platform + their IGDB link in place
                # of the network logo and the TMDB/RT/MAL icon strip.
                meta_children = []
                genre_chips = [_genre_chip(g) for g in item.get('genres', ())]
                if genre_chips:
                    meta_children.append(html.Div(genre_chips, style={'display': 'flex', 'flexWrap': 'wrap'}))
                if item.get('platform'):
                    meta_children.append(_platform_label(item['platform'], secondary_color))
                playtime = item.get('playtime')
                if playtime and playtime.headline:
                    meta_children.append(html.A(
                        f"⏳ {playtime.headline}",
                        href=playtime.url, target='_blank', title=playtime.tooltip,
                        style={'fontSize': '11px', 'color': '#f0c419',
                               'fontWeight': 'bold', 'textDecoration': 'none'}))
                if item.get('link'):
                    meta_children.append(html.A("🔗 Link", href=item['link'], target='_blank', style={
                        'fontSize': '11px', 'color': secondary_color, 'textDecoration': 'none',
                    }))
                row3 = html.Div(meta_children, style={
                    'display': 'flex', 'alignItems': 'center', 'gap': '10px',
                    'flexWrap': 'wrap', 'marginTop': '4px',
                })
            else:
                row3 = html.Div([
                    badges.marker_row([
                        network_el,
                        badges.provider_badges(item.get('providers', ()), secondary_color),
                    ]),
                    badges.marker_row(icons),
                ], className="tvc-upc-row3")
    
            # Compact season progress bar (TV only; movies have no seasons).
            progress_el = (
                progress_bar(item['progress'], is_dark)
                if item.get('media_type') == 'tv' and item.get('progress') is not None
                else html.Div()
            )

            if is_game_item:
                card_children = [html.Div([
                    _game_poster(item.get('poster_url')),
                    html.Div([row1, row2, row3], style={'flex': '1', 'minWidth': '0'}),
                ], style={'display': 'flex', 'gap': '10px', 'alignItems': 'flex-start'})]
            else:
                card_children = [row1, row2, progress_el, row3]
                if item['media_type'] == 'movie':
                    # 🇮🇱 Planet's release in Israel, when it has one
                    il = israel.chip_for(item['name'], item['start_date'].year)
                    if il is not None:
                        card_children.insert(2, html.Div(il, className="tvc-upc-il"))

            rendered_items.append(html.Div(
                card_children,
                className=f"tvc-upc-card tvc-upc-card-{'dark' if is_dark else 'light'}",
            ))

        return rendered_items


