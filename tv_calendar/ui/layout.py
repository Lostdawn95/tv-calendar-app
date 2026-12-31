"""
Application layout.

The component tree is a verbatim copy of the original ``app.layout``: every
card, collapse, checklist, modal, floating button, icon, inline style dict and
component ``id`` is unchanged, in the same order. Only two things differ:

* it is built by a function so it can run *after* the workbook has been loaded,
  rather than at import time against module globals;
* ``current_year`` / ``calendar_grid`` come from :mod:`tv_calendar.state` and the
  caller instead of module-level names.

"""
from __future__ import annotations

from datetime import date
from typing import Any

import dash_bootstrap_components as dbc
from dash import dcc, html

from .. import config
from ..state import state
from . import options, theme as style
from . import date_toast, season_toast
from .stats_modal import get_stats_modal_layout
from .library_modal import get_library_modal_layout
from .diagnostics_modal import get_diagnostics_modal_layout
from .upnext_modal import get_upnext_modal_layout
from .igdb_modal import get_igdb_modal_layout
from .youtube_trailers import get_youtube_modal_layout
from .series_graph import get_ratings_modal_layout
from . import page_flip, toolbar
from . import calendar_extras
from . import mobile
from . import deals_panel, downloads_panel, recap_panel

# Standalone control kept from the original module scope. The layout also
# defines an inline ``theme-toggle`` checklist in the header; both existed in the
# original file and both are preserved.
theme_toggle = html.Div([
    dcc.Checklist(
        id='theme-toggle',
        options=options.THEME_TOGGLE_OPTIONS,
        value=[],
        style={'color': '#1a1a2e', 'fontSize': '16px'}
    )
], style={
    'padding': '5px 10px',
    'marginLeft': '10px',
    'border': '1px solid #ced4da',
    'borderRadius': '5px',
    'backgroundColor': '#f8f9fa',
    'boxShadow': '0 2px 6px rgba(0,0,0,0.1)'
})

# Original module-level spacing values (kept: referenced by name in the original
# file scope even though the style module also defines them).
padding_inside_widget = '2px'  # Customize as required
gap_between_widgets = '2px'    # Customize as required


def _steam_saved_profile() -> str:
    """The profile you linked, shown in the 🎮 panel's box until you link another."""
    try:
        from ..domain.steam_link import load_link

        return load_link(config.DATA_FILE).get("input") or ""
    except Exception:
        return ""


def _steam_option_defaults() -> list[str]:
    """🎮 panel options: auto-add is on unless the saved link turned it off."""
    try:
        from ..domain.steam_link import load_link

        return [] if load_link(config.DATA_FILE).get("sync") is False else ['sync']
    except Exception:
        return ['sync']


def _media_folders() -> list[str]:
    """💾 The saved downloads folders, shown in the widget's box."""
    try:
        from ..sync.downloads import folders

        return folders()
    except Exception:
        return []


def _deals_min() -> int:
    """🎁 The saved "% off" for Steam top sellers."""
    try:
        from ..sync.game_deals import min_discount

        return min_discount()
    except Exception:
        return 75


def _deals_choices() -> list[int]:
    """The "% off" choices, plus the saved one if it isn't a standard step."""
    from ..sync.game_deals import DISCOUNTS

    return sorted(set(DISCOUNTS) | {_deals_min()})


def build_layout(calendar_grid: Any, today: date | None = None) -> html.Div:
    """Construct the full application layout.

    Args:
        calendar_grid: Pre-rendered calendar rows for the initial month.
        today: Reference date for the month title. Defaults to ``date.today()``.
    """
    today = today or date.today()

    return html.Div([
        # FLOATING NOTIFICATION (Add / ➕ / 👁 messages): at the top level, so no
        # panel or pop-up can stack above it, and fixed, so it takes no room.
        html.Div(id="notification-output", style=style.NOTIFICATION_OUTPUT_STYLE),
        html.Div(id='themed-content', children=[
            html.Div([

                # === Left Panel ===
                html.Div(id='left-panel', children=[

                    # Search Section
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("🔍 Search Media", id="toggle-search", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            html.Div(style=style.COLLAPSE_DIV_STYLE, children=[
                                dbc.CardBody([
                                    html.Div([
                                        dcc.Input(
                                            id='search-input',
                                            type='text',
                                            # Search as you type: sent once typing pauses
                                            # this long (Enter still sends at once).
                                            debounce=0.35,
                                            placeholder='Search movies, TV shows, or games...',
                                            style=style.SEARCH_INPUT_STYLE
                                        ),
                                        # ➕ on each result adds it now; the old Add button stays
                                        # (hidden) because the add callback still lists it.
                                        html.Button('Add', id='add-button', n_clicks=0, style={'display': 'none'}),
                                    ], style=style.INPUT_BUTTON_ROW_STYLE),

                                    dcc.Checklist(
                                        id='media-type-filter',
                                        options=options.MEDIA_TYPE_OPTIONS,                                  
                                        value=['tv'], # default checkboxes
                                        labelStyle=style.CHECKBOX_LABEL_STYLE,
                                        inputStyle=style.CHECKBOX_INPUT_STYLE
                                    ),

                                    html.Div(id='search-results', style=style.SEARCH_RESULTS_STYLE)
                                ], style=style.CARD_BODY_STYLE)
                            ]),
                            id="collapse-search",
                            is_open=False
                        )
                    ], style=style.SEARCH_CARD_STYLE),

                    # Episode Details
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("📺 Episode Details", id="toggle-episodes", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            html.Div(style=style.COLLAPSE_DIV_STYLE, children=[
                                dbc.CardBody([
                                    html.Div([
                                        dcc.Input(
                                            id='episode-search-input',
                                            type='text',
                                            debounce=True,
                                            n_submit=0,
                                            placeholder='Enter TV show name...',
                                            style=style.EPISODE_SEARCH_INPUT_STYLE
                                        ),
                                        html.Button('Search', id='episode-search-button', n_clicks=0, style=style.EPISODE_SEARCH_BUTTON_STYLE)
                                    ], style=style.INPUT_BUTTON_ROW_STYLE),
                                    html.Div(id='episode-details-container', style=style.EPISODE_DETAILS_CONTAINER_STYLE)
                                ], style=style.CARD_BODY_STYLE)
                            ]),
                            id="collapse-episodes",
                            is_open=False
                        )
                    ], style=style.EPISODE_CARD_STYLE),

                    # Upcoming Releases
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("⏳ My Upcoming Releases", id="toggle-upcoming", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            html.Div(style=style.COLLAPSE_DIV_STYLE, children=[
                                dbc.CardBody([
                                    html.Div([
                                        html.Div([
                                            dcc.Checklist(
                                                id='upcoming-media-filter',
                                                options=options.UPCOMING_MEDIA_FILTER_OPTIONS,
                                                value=['tv', 'movie', 'game', 'include_ongoing'],
                                                labelStyle=style.CHECKBOX_LABEL_STYLE,
                                                inputStyle=style.CHECKBOX_INPUT_STYLE
                                            )
                                        ], style=style.UPCOMING_MEDIA_ROW_STYLE),

                                        html.Div([
                                            html.Span('Links:  ', style=style.LINKS_LABEL_STYLE),
                                            dcc.Checklist(
                                                id='upcoming-link-filter',
                                                options=options.UPCOMING_LINK_FILTER_OPTIONS,
                                                value=['include_tmdb'],
                                                labelStyle=style.CHECKBOX_LABEL_STYLE,
                                                inputStyle=style.CHECKBOX_INPUT_STYLE
                                            )
                                        ], style=style.UPCOMING_LINK_ROW_STYLE)
                                    ], style=style.UPCOMING_FILTER_WRAPPER_STYLE),

                                    html.Div(id='upcoming-releases-container', style=style.UPCOMING_RELEASES_CONTAINER_STYLE)
                                ], style=style.CARD_BODY_STYLE)
                            ]),
                            id="collapse-upcoming",
                            is_open=True
                        )
                    ], style=style.UPCOMING_CARD_STYLE),

                    # 🔔 Updates — 30 days of news about what you follow:
                    # new seasons, cancelled/ended/renewed shows, moved
                    # release dates, Steam wishlist news. The header counts
                    # the new ones (callbacks/watch_panels.py).
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("🔔 Updates", id="toggle-updates", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            html.Div(style=style.TALL_COLLAPSE_DIV_STYLE, children=[
                                dbc.CardBody([html.Div(id='updates-feed')], style=style.CARD_BODY_STYLE)
                            ]),
                            id="collapse-updates",
                            is_open=False
                        )
                    # flexShrink 0: the sidebar is a fixed-height flex column;
                    # without it these unmanaged cards get squashed to a sliver
                    # when the solver-managed widgets are open (it scrolls instead).
                    ], style={**style.MOVIE_BOX_OFFICE_CARD_STYLE, 'flexShrink': '0'}),

                    # 🍿 Watch Planner — shows you're stacking to binge, movies
                    # you need to watch, and shows to catch up on before they
                    # return (callbacks/watch_panels.py).
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("🍿 Watch Planner", id="toggle-planner", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            html.Div(style=style.TALL_COLLAPSE_DIV_STYLE, children=[
                                dbc.CardBody([
                                    dcc.Dropdown(id='planner-add', options=[], value=None,
                                                 placeholder='➕ Search any movie or series to plan…',
                                                 searchable=True, clearable=False, className='tvc-plan-add'),
                                    dcc.Loading(html.Div(id='planner-list'), type='dot', color='#6366F1'),
                                ], style=style.CARD_BODY_STYLE)
                            ]),
                            id="collapse-planner",
                            is_open=False
                        )
                    ], style={**style.TVSHOW_CARD_STYLE, 'flexShrink': '0'}),

                    # 🍥 Filler Guide — an anime's episodes as a canon/filler
                    # matrix with your place in it (callbacks/filler.py).
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("🍥 Filler Guide", id="toggle-filler", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            html.Div(style=style.TALL_COLLAPSE_DIV_STYLE, children=[
                                dbc.CardBody([
                                    dcc.Dropdown(id='filler-show', options=[], value=None,
                                                 placeholder='🔎 Search any anime…', searchable=True,
                                                 clearable=False, persistence=True,
                                                 persistence_type='local', className='tvc-plan-add'),
                                    dcc.Loading(html.Div(id='filler-body'), type='dot', color='#6366F1'),
                                ], style=style.CARD_BODY_STYLE)
                            ]),
                            id="collapse-filler",
                            is_open=False
                        )
                    ], style={**style.TVSHOW_CARD_STYLE, 'flexShrink': '0'}),

                    # 💾 Downloads — your TV/movie folders, scanned in the
                    # background; finds get a 💾 on the calendar (callbacks/downloads.py).
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("💾 Downloads", id=downloads_panel.TOGGLE_ID, style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            html.Div(style=style.TALL_COLLAPSE_DIV_STYLE, children=[
                                dbc.CardBody([
                                    downloads_panel.controls(_media_folders()),
                                    html.Div(id=downloads_panel.BODY_ID),
                                ], style=style.CARD_BODY_STYLE)
                            ]),
                            id=downloads_panel.COLLAPSE_ID,
                            is_open=False
                        )
                    ], style={**style.TVSHOW_CARD_STYLE, 'flexShrink': '0'}),

                    # Upcoming TV Shows
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("📺 Upcoming TV Shows", id="toggle-tvshows", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            dbc.CardBody([
                                html.Div([
                                    dcc.Input(
                                        id='tvshow-search-input',
                                        type='text',
                                        debounce=True,
                                        placeholder='Search TV shows...',
                                        style=style.TVSHOW_SEARCH_INPUT_STYLE
                                    ),
                                    html.Button('Search', id='tvshow-search-button', n_clicks=0, style=style.TVSHOW_SEARCH_BUTTON_STYLE)
                                ], style=style.INPUT_BUTTON_ROW_STYLE),

                                dcc.Checklist(
                                    id='tvshow-filter',
                                    options=options.tvshow_options,
                                    value=[],
                                    style={'display': 'grid', 'gridTemplateColumns': f'repeat({config.num_columns}, 1fr)', 'gridTemplateRows': 'auto auto', 
                                           'gap': '3px', 'padding': '3px 0', 'width': '100%', 'justifyItems': 'center', 'alignItems': 'center'},
                                    labelStyle={'display': 'flex', 'justifyContent': 'center', 'alignItems': 'center', 'margin': '0'},
                                    inputStyle={'display': 'none'}
                                ),

                                html.Div("ANIME STUDIOS", style={
                                    'fontSize': '9px', 'fontWeight': 'bold', 'color': '#888',
                                    'letterSpacing': '0.5px', 'marginTop': '6px', 'marginBottom': '2px',
                                    'textAlign': 'center',
                                }),
                                dcc.Checklist(
                                    id='studio-filter',
                                    options=options.anime_studio_options,
                                    value=[],
                                    style={'display': 'grid', 'gridTemplateColumns': f'repeat({config.studio_columns}, 1fr)',
                                           'gap': '3px', 'padding': '3px 0', 'width': '100%', 'justifyItems': 'center', 'alignItems': 'center'},
                                    labelStyle={'display': 'flex', 'justifyContent': 'center', 'alignItems': 'center', 'margin': '0'},
                                    inputStyle={'display': 'none'}
                                ),
                            
                                html.Div(id='tvshow-results-container', style=style.TVSHOW_RESULTS_CONTAINER_STYLE)
                            ], style=style.CARD_BODY_STYLE),
                        
                            id="collapse-tvshows",
                            is_open=False
                        )
                    ], style=style.TVSHOW_CARD_STYLE),
                              
                    # Upcoming Movies — same layout as Upcoming TV Shows: search
                    # row, logo grid, numbered poster cards.
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("🎯 Upcoming Movies", id="toggle-genre-filter", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            dbc.CardBody([
                                html.Div([
                                    dcc.Input(
                                        id='movie-upcoming-search-input',
                                        type='text',
                                        debounce=True,
                                        placeholder='Search upcoming movies...',
                                        style=style.TVSHOW_SEARCH_INPUT_STYLE
                                    ),
                                    html.Button('Search', id='movie-upcoming-search-button', n_clicks=0,
                                                style=style.TVSHOW_SEARCH_BUTTON_STYLE)
                                ], style=style.INPUT_BUTTON_ROW_STYLE),

                                dcc.Checklist(
                                    id='genre-filter',
                                    options=options.GENRE_FILTER_OPTIONS,
                                    # Big releases (AA/AAA) on by default, so the
                                    # panel answers "what's coming?" without a click.
                                    value=['anticipated'],
                                    style={'display': 'flex', 'flexWrap': 'wrap', 'gap': '6px 10px',
                                           'padding': '6px 0 2px', 'width': '100%',
                                           'justifyContent': 'center', 'alignItems': 'center'},
                                    labelStyle={'display': 'flex', 'justifyContent': 'center',
                                                'alignItems': 'center', 'margin': '0'},
                                    inputStyle={'display': 'none'}
                                ),

                                html.Div(id='genre-upcoming-container', style=style.TVSHOW_RESULTS_CONTAINER_STYLE)
                            ], style=style.CARD_BODY_STYLE),
                            id="collapse-genre-filter",
                            is_open=False
                        )
                    ], style=style.GENRE_FILTER_CARD_STYLE),

                    # Home Releases — when films reach digital and DVD/Blu-ray.
                    # Same layout as Upcoming Movies; ➕ puts the home release
                    # on the calendar.
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("📀 Home Releases", id="toggle-home-releases", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            dbc.CardBody([
                                html.Div([
                                    dcc.Input(
                                        id='home-release-search-input',
                                        type='text',
                                        debounce=True,
                                        placeholder='Search home releases...',
                                        style=style.TVSHOW_SEARCH_INPUT_STYLE
                                    ),
                                    html.Button('Search', id='home-release-search-button', n_clicks=0,
                                                style=style.TVSHOW_SEARCH_BUTTON_STYLE)
                                ], style=style.INPUT_BUTTON_ROW_STYLE),

                                dcc.Checklist(
                                    id='home-release-filter',
                                    options=options.HOME_FILTER_OPTIONS,
                                    # 📅/🆕 choose the period; 💻/📀 only narrow
                                    # it (none lit = both formats).
                                    value=['upcoming'],
                                    style={'display': 'flex', 'flexWrap': 'wrap', 'gap': '6px 10px',
                                           'padding': '6px 0 2px', 'width': '100%',
                                           'justifyContent': 'center', 'alignItems': 'center'},
                                    labelStyle={'display': 'flex', 'justifyContent': 'center',
                                                'alignItems': 'center', 'margin': '0'},
                                    inputStyle={'display': 'none'}
                                ),

                                html.Div(id='home-release-container', style=style.TVSHOW_RESULTS_CONTAINER_STYLE)
                            ], style=style.CARD_BODY_STYLE),
                            id="collapse-home-releases",
                            is_open=False
                        )
                    ], style=style.GENRE_FILTER_CARD_STYLE),

                    # 🎮 Steam Wishlist — your public wishlist; games with an
                    # exact Steam date go on the calendar (see callbacks/steam_wishlist.py).
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("🎮 Steam Wishlist", id="toggle-steam-wishlist", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            html.Div(style=style.TALL_COLLAPSE_DIV_STYLE, children=[
                                dbc.CardBody([
                                    html.Div([
                                        dcc.Input(
                                            id='steam-profile-input',
                                            type='text',
                                            n_submit=0,
                                            value=_steam_saved_profile(),
                                            placeholder='Steam profile link or custom URL name...',
                                            style=style.TVSHOW_SEARCH_INPUT_STYLE
                                        ),
                                        html.Button('Link', id='steam-link-button', n_clicks=0,
                                                    style=style.TVSHOW_SEARCH_BUTTON_STYLE),
                                    ], style=style.INPUT_BUTTON_ROW_STYLE),
                                    html.Div(id='steam-link-status'),
                                    html.Div([
                                        dcc.Checklist(
                                            id='steam-options',
                                            options=[
                                                {'label': ' 📅 Auto-add dated games to my calendar', 'value': 'sync'},
                                                {'label': ' Show released', 'value': 'released'},
                                                {'label': ' 🏷️ On sale only', 'value': 'sale'},
                                            ],
                                            value=_steam_option_defaults(),
                                            persistence=True, persistence_type='local',
                                            className='tvc-steam-options',
                                            style={'display': 'flex', 'flexWrap': 'wrap', 'gap': '2px 14px',
                                                   'fontSize': '12px'},
                                            labelStyle={'display': 'flex', 'alignItems': 'center',
                                                        'gap': '4px', 'margin': 0, 'cursor': 'pointer'},
                                        ),
                                        html.Div([
                                            html.Button('🔄', id='steam-refresh-button', n_clicks=0,
                                                        title='Reload the wishlist from Steam',
                                                        className='tvc-steam-mini-btn'),
                                            html.Button('Unlink', id='steam-unlink-button', n_clicks=0,
                                                        title='Forget this Steam profile (calendar games stay)',
                                                        className='tvc-steam-mini-btn'),
                                        ], style={'display': 'flex', 'gap': '6px', 'marginLeft': 'auto'}),
                                    ], style={'display': 'flex', 'alignItems': 'center', 'gap': '8px',
                                              'flexWrap': 'wrap', 'margin': '2px 2px 8px'}),
                                    dcc.Loading(html.Div(id='steam-wishlist-container'), type='dot',
                                                color='var(--tvc-accent)'),
                                ], style=style.CARD_BODY_STYLE)
                            ]),
                            id="collapse-steam-wishlist",
                            is_open=False
                        )
                    ], style=style.GENRE_FILTER_CARD_STYLE),

                    # 🎁 Free & Deals — Epic/Steam giveaways and Steam top sellers
                    # on sale, checked in the background (callbacks/deals.py).
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("🎁 Free Games & Deals", id=deals_panel.TOGGLE_ID, style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            html.Div(style=style.TALL_COLLAPSE_DIV_STYLE, children=[
                                dbc.CardBody([
                                    deals_panel.controls(_deals_min(), _deals_choices()),
                                    html.Div(id=deals_panel.BODY_ID),
                                ], style=style.CARD_BODY_STYLE)
                            ]),
                            id=deals_panel.COLLAPSE_ID,
                            is_open=False
                        )
                    ], style=style.GENRE_FILTER_CARD_STYLE),

                    # Movie Box Office
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("🎬 Movie Box Office", id="toggle-movie-box-office", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            html.Div(style=style.COLLAPSE_DIV_STYLE, children=[
                                dbc.CardBody([
                                    html.Div([
                                        dcc.Input(
                                            id='movie-search-input',
                                            type='text',
                                            debounce=True,
                                            n_submit=0,
                                            placeholder='Enter Movie name...',
                                            style=style.MOVIE_SEARCH_INPUT_STYLE
                                        ),
                                        html.Button('Search', id='movie-search-button', n_clicks=0, style=style.MOVIE_SEARCH_BUTTON_STYLE)
                                    ], style=style.INPUT_BUTTON_ROW_STYLE),
                                    dcc.Checklist(
                                        id='box-office-filter',
                                        options=options.BOX_OFFICE_FILTER_OPTIONS,
                                        value=[],
                                        style=style.MOVIE_FILTER_CONTAINER_STYLE,
                                        labelStyle=style.MOVIE_FILTER_LABEL_STYLE,
                                        inputStyle={"display": "none"} 
                                    ),
                                    html.Div(id='movie-box-office-container', style=style.MOVIE_BOX_OFFICE_CONTAINER_STYLE)
                                ], style=style.CARD_BODY_STYLE)
                            ]),
                            id="collapse-movie-box-office",
                            is_open=False
                        )
                    ], style=style.MOVIE_BOX_OFFICE_CARD_STYLE),

                    # Countdown — custom dates plus pinned shows/movies/games
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("⏱️ Countdown", id="toggle-countdown", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            html.Div(style=style.COLLAPSE_DIV_STYLE, children=[
                                dbc.CardBody([
                                    html.Div(id='countdown-list'),
                                    html.Div(id='countdown-form'),
                                ], style=style.CARD_BODY_STYLE)
                            ]),
                            id="collapse-countdown",
                            is_open=False
                        )
                    ], style=style.MOVIE_BOX_OFFICE_CARD_STYLE),

                    # MCU Phase-by-Phase — every movie/show, matched against
                    # your own library, one card per phase
                    dbc.Card([
                        dbc.CardHeader(
                            html.Button("🧤 MCU Phases", id="toggle-mcu-phases", style=style.TOGGLE_BUTTON_STYLE),
                            style=style.CARD_HEADER_STYLE
                        ),
                        dbc.Collapse(
                            html.Div(style=style.TALL_COLLAPSE_DIV_STYLE, children=[
                                dbc.CardBody([
                                    html.Div(id='mcu-phases-container'),
                                ], style=style.CARD_BODY_STYLE)
                            ]),
                            id="collapse-mcu-phases",
                            is_open=False
                        )
                    ], style=style.MOVIE_BOX_OFFICE_CARD_STYLE),

                ], style=style.LEFT_PANEL_STYLE),

            
                # === Right Panel ===
                html.Div(
                    id='right-panel',
                    style={**style.RIGHT_PANEL_STYLE, 'position': 'relative'},
                    children=[
            
            
                        # Collapsible header content
                        html.Div(
                            id="right-header-panel",
                            children=[
                                html.Div([
                                    # Centered Month Nav
                                    html.Div([
                                        html.Button("← Previous", id="previous-month", n_clicks=0, style=style.NAV_BUTTON_STYLE),
                                        html.H1(f"{today.strftime('%B')} {state.current_year}", id="month-title", style=style.MONTH_TITLE_STYLE),
                                        html.Button("Next →", id="next-month", n_clicks=0, style=style.NAV_BUTTON_STYLE)
                                    ], style={
                                        'display': 'flex',
                                        'alignItems': 'center',
                                        'gap': '10px',
                                        'width': 'fit-content'
                                    }),

                                    # RIGHT: range, theme switch, refresh (same row, wraps when narrow)
                                    html.Div([
                                        html.Span("Days Range:", style=style.DAY_LABEL_STYLE),
                                        dcc.Input(
                                            id='previous-days-input',
                                            type='number',
                                            value=config.UpcomingPreviousDaysFromToday,
                                            min=-365,
                                            max=365,
                                            style=style.DAY_INPUT_STYLE,
                                            placeholder="Start days (negative for past)",
                                            debounce=True
                                        ),
                                        html.Span("to", style=style.DAY_LABEL_STYLE),
                                        dcc.Input(
                                            id='ahead-days-input',
                                            type='number',
                                            value=config.UpcomingAheadDaysFromToday,
                                            min=1,
                                            max=365,
                                            style=style.DAY_INPUT_STYLE,
                                            placeholder="End days",
                                            debounce=True
                                        ),
                                        html.Div([
                                            html.Span("Dark Mode", style=style.THEME_TOGGLE_LABEL_STYLE),
                                            dcc.Checklist(
                                                id='theme-toggle',
                                                options=[{'label': '', 'value': 'dark'}],
                                                value=[],
                                                style=style.THEME_TOGGLE_CHECKLIST_STYLE
                                            ),
                                        ], id='theme-toggle-wrap', style=style.THEME_TOGGLE_CONTAINER_STYLE),
                                        html.Button(
                                            '🔄 Refresh Updatable Dates',
                                            id='refresh-updatable-button',
                                            style={
                                                'marginLeft': '10px',
                                                'padding': '5px 10px',
                                                'borderRadius': '5px',
                                                'backgroundColor': '#4CAF50',
                                                'color': 'white',
                                                'border': 'none',
                                                'cursor': 'pointer'
                                            }
                                        ),
                                        # 📱 phone-sync status (callbacks/app_control.py)
                                        html.Span('', id='phone-sync-chip',
                                                  className='tvc-sync-chip tvc-sync-chip--off'),
                                        *([dcc.ConfirmDialogProvider(
                                            html.Button('Close', id='close-app-btn', className='tvc-close-btn',
                                                        title='Close TV Calendar completely'),
                                            id='close-app-confirm',
                                            message='Close TV Calendar?\n\nThe app shuts down completely.',
                                        )] if config.ALLOW_SHUTDOWN else []),
                                    ], style={
                                        'display': 'flex',
                                        'alignItems': 'center',
                                        'gap': '12px',
                                        'flexWrap': 'wrap',
                                        'background': 'none',
                                    }),
                                ], style={
                                    # Starts below the floating toolbar (was drawn
                                    # underneath it) and lays the month nav and the
                                    # controls out side by side instead of
                                    # absolutely stacking them on top of each other.
                                    'display': 'flex',
                                    'alignItems': 'center',
                                    'justifyContent': 'space-between',
                                    'flexWrap': 'wrap',
                                    'gap': '10px 16px',
                                    'minHeight': '44px',
                                    'width': '100%',
                                    'padding': '48px 14px 2px 14px',
                                    'boxSizing': 'border-box',
                                }),
                            ],
                            style={
                                **style.HEADER_ROW_STYLE,
                                # Always open: the bar above the page-flip stage
                                # (see ui/page_flip.py).
                                "display": "block",
                                "marginBottom": "0"
                            }
                        ),
            
                        # Calendar and other stuff BELOW header
                        dcc.Interval(id="auto-refresh", interval=config.refresh_time, n_intervals=0, disabled=not config.AUTO_REFRESH),
                        dcc.Interval(id="notification-hide-interval", interval=config.NOTIFICATION_YELLOW_BAR_TIMEOUT*1000, n_intervals=0, disabled=True),
            
                        html.Div(
                            html.Table(id="calendar-grid", children=calendar_grid, style=style.CALENDAR_GRID_STYLE),
                            id=page_flip.CALENDAR_PAGE_ID,
                            style=style.CALENDAR_CONTAINER_STYLE
                        ),
                        dcc.Store(id="right-header-collapsed", data=False),
                        dcc.Store(id='edit-action', data=0),
                        dcc.Store(id='selected-search-index'),
                        # The clicked search result itself (see search.py's
                        # unified_search_input_handler for why the index alone
                        # could go stale).
                        dcc.Store(id='selected-search-entry'),
                        # Day-range changes; only panels that use the range
                        # listen (see calendar_cb.update_day_ranges).
                        dcc.Store(id='day-range-trigger', data=0),
                        dcc.Store(id='input-source-store', data='user'),
                        dcc.Store(id='search-data-store'),
                        # Titles whose Rotten Tomatoes scores fill in after the results show.
                        dcc.Store(id='search-rt-store'),
                        dcc.Store(id='refresh-trigger', data=0),
                        dcc.Store(id='steam-sync-trigger', data=0),
                        dcc.Store(id='radar-background-trigger', data=0),   # 👁 tracked anime added
                        dcc.Store(id='steam-background-trigger', data=0),
                        dcc.Store(id='calendar-focus', data=None),
                        # The month/year wheel on the month title (calendar_extras).
                        calendar_extras.month_jump_store(),
                        # Bumped by a calendar "watched" tick only. Feeds just the
                        # panels that DISPLAY watched state (Upcoming progress bars,
                        # Upcoming TV "· N watched" badges) — see calendar_cb.
                        dcc.Store(id='watched-trigger', data=0),
                        dcc.Store(id='episode-data-store', data=[]),
                        dcc.Store(id='countdown-refresh', data=0),
                        # 🍥 Filler Guide: anime not on the filler site + any notice.
                        dcc.Store(id='filler-meta'),
                        # 🩺 List health: bumped by a fix or an ignore.
                        dcc.Store(id='health-version', data=0),
                        # 💾 Downloads: bumped when a scan changes what's on disk.
                        dcc.Store(id=downloads_panel.VERSION_ID, data=0),
                        # 🎁 Free & Deals: bumped when a check or a ✔ changes it.
                        dcc.Store(id=deals_panel.VERSION_ID, data=0),

                        # Notifications: fires once, ~1.2s after
                        # load, so the calendar renders before the check runs.
                        dcc.Interval(id=season_toast.TOAST_TIMER_ID,
                                     interval=1200, n_intervals=0, max_intervals=1),
                        # Picks up news found in the background (Steam release
                        # dates) while the page stays open.
                        dcc.Interval(id='watch-poll', n_intervals=0,
                                     interval=max(30, int(config.WATCH_POLL_SECONDS)) * 1000),
                        # Bottom-right toast stack: new seasons above moved dates,
                        # so two notifications never sit on top of each other.
                        html.Div([season_toast.toast(), date_toast.toast()],
                                 id=season_toast.TOAST_STACK_ID),
                        dcc.Store(id=season_toast.SHOWN_STORE_ID, data=[]),
                        dcc.Store(id=season_toast.DISMISSED_STORE_ID, storage_type='local'),

                        html.Div(id="dummy-output"),
                        html.Div(id="edit-modal-dummy-output", style={"display": "none"}),
                        # ⏻ Close (callbacks/app_control.py)
                        html.Div(id='close-app-overlay', className='tvc-close-overlay'),
                        dcc.Store(id='close-app-done', data=False),
                        # 🔔 Updates already seen (this browser) / 🍿 planner edits
                        dcc.Store(id='updates-seen', storage_type='local'),
                        dcc.Store(id='planner-version', data=0),
                        html.Div(id='close-app-dummy', style={"display": "none"}),
                        # 📱 chip: quick refreshes for the first 2 minutes, to
                        # show the day's sync that runs ~20 s after start.
                        dcc.Interval(id='phone-sync-poll', interval=15000, n_intervals=0, max_intervals=8),
            
                        # ---------------- 🧭 TOOLBAR (ui/toolbar.py) ----------------
                        # Calendar · Edit | Anime · Film & TV · Games · Trailers |
                        # Up next · Stats · Library | Health
                        *toolbar.buttons(),
                        # 📱 Phone only: opens the widget drawer (ui/mobile.py).
                        mobile.drawer_button(),

                        # ---------------- 🔎 CALENDAR SEARCH (toolbar row) ----------------
                        html.Div([
                            html.Button('📅 Today', id='today-btn', n_clicks=0, className='tvc-today-btn',
                                        title="Back to this month (clears a search highlight)"),
                            *calendar_extras.filter_controls(),
                            dcc.Input(id='calendar-search', type='text', debounce=False, n_submit=0,
                                      placeholder='🔎 Find on calendar…', autoComplete='off',
                                      className='tvc-cs-input'),
                            html.Div(id='calendar-search-results', className='tvc-cs-results'),
                            html.Div(id='calendar-focus-banner'),
                        ], id='calendar-search-wrap', className='tvc-cs'),


                        # ----------- PENCIL EDIT EXCEL SECTION -----------
                        html.Div([
                            html.Div([
                                html.H3("Edit Show/Movie Entry", style={'marginBottom': 10}),
                                dcc.Dropdown(
                                    id='edit-row-dropdown',
                                    options=[],
                                    placeholder="Select a show/movie",
                                    style={'marginBottom': 8}
                                ),
                                dcc.Input(id='edit-url', placeholder='URL', style={'width': '100%', 'marginBottom': 8}),
                                dcc.Input(id='edit-start-date', placeholder='Start date DD/MM/YYYY', style={'width': '100%', 'marginBottom': 8}),
                                dcc.Input(id='edit-end-date', placeholder='End date DD/MM/YYYY', style={'width': '100%', 'marginBottom': 8}),
                                html.Label("Day Shift (e.g., 1 or -1):", style={'fontSize': '12px', 'marginBottom': '2px'}),
                                dcc.Input(id='edit-offset', type='number', placeholder='Days Shift', style={'width': '100%', 'marginBottom': 10}),
                                dcc.Dropdown( id='edit-updatable',
                                    options=[{'label': 'Yes', 'value': 'yes'}, {'label': 'No', 'value': 'no'}],
                                    placeholder="Updatable?",
                                    style={'width': '100%', 'marginBottom': 10}
                                ),
                                html.Button("Save", id="edit-save-btn", style={'marginRight': 10, 'backgroundColor': '#4CAF50', 'color': 'white'}),
                                html.Button("Cancel", id="edit-cancel-btn", style={'backgroundColor': '#B71C1C', 'color': 'white'}),
                                html.Button(
                                    "Delete",
                                    id="edit-delete-btn",
                                    style={
                                        'backgroundColor': '#B71C1C',
                                        'color': 'white',
                                        'marginTop': 10,
                                        'width': '100%'
                                    }
                                )
                            ], style={
                                'background': 'var(--tvc-surface)',
                                'color': 'var(--tvc-text)',
                                'border': '1px solid var(--tvc-border)',
                                'padding': 22,
                                'borderRadius': 10,
                                'width': 360,
                                'boxShadow': '0 4px 24px rgba(0,0,0,0.18)'
                            })
                        ], id="edit-modal", style={
                            'display': 'none',
                            'position': 'fixed',
                            'top': 40,
                            'left': 0,
                            'width': '100vw',
                            'height': '100vh',
                            'background': 'rgba(0,0,0,0.3)',
                            'zIndex': 20000,
                            'justifyContent': 'center',
                            'alignItems': 'flex-start'
                        }),
                        # ----------- END MODAL -----------

                        # ----------- NEW DATE RELEASES MODAL -----------
                        html.Div(id="date-releases-modal", style={'display': 'none'}, children=[
                            # Transparent Backdrop
                            html.Div(id="date-releases-backdrop", n_clicks=0, style={
                                'position': 'fixed', 'top': 0, 'left': 0, 'width': '100vw', 'height': '100vh',
                                'backgroundColor': 'rgba(0,0,0,0.6)', 'zIndex': '99998'
                            }),
                            # Content Box
                            html.Div(id="date-releases-content", style={
                                'position': 'fixed', 'top': '50%', 'left': '50%',
                                'transform': 'translate(-50%, -50%)',
                                'backgroundColor': '#fff', 'padding': '20px', 'borderRadius': '10px',
                                'zIndex': '99999', 'width': '400px', 'maxHeight': '80vh',
                                'overflowY': 'auto', 'boxShadow': '0 4px 15px rgba(0,0,0,0.3)',
                                'color': '#000'
                            })
                        ]),
                    
                        # --- MAL Season Modal ---
                        dbc.Modal([
                            dbc.ModalHeader(
                                dbc.ModalTitle("🌸 Anime Radar"),
                                close_button=True,
                            ),
                            dbc.ModalBody([
                                # Static controls (the tabs/body below are built
                                # when the modal opens; see callbacks/mal.py).
                                html.Div([
                                    html.Span("Sort", style={'fontWeight': 600}),
                                    dcc.RadioItems(
                                        id='anime-chart-sort',
                                        options=[{'label': ' 🔥 Hype', 'value': 'hype'},
                                                 {'label': ' 📅 Premiere', 'value': 'date'},
                                                 {'label': ' ⭐ Score', 'value': 'score'}],
                                        # A new persistence key drops the "Premiere" a
                                        # browser saved before: 🔥 Hype is the default.
                                        value='hype', inline=True, persistence='hype-default',
                                        persistence_type='local'),
                                    html.Span("Show", style={'fontWeight': 600, 'marginLeft': '8px'}),
                                    dcc.RadioItems(
                                        id='anime-chart-format',
                                        options=[{'label': ' All', 'value': 'all'},
                                                 {'label': ' 📺 Series', 'value': 'tv'},
                                                 {'label': ' 🎬 Films & specials', 'value': 'other'}],
                                        value='tv', inline=True, persistence=True,
                                        persistence_type='local'),
                                    dcc.Checklist(
                                        id='anime-chart-quiet',
                                        options=[{'label': ' 🤫 Show quiet ones', 'value': 'quiet'}],
                                        value=[], inline=True, persistence=True,
                                        persistence_type='local'),
                                ], id='anime-chart-controls', className='tvc-anime-controls',
                                   style={'display': 'none'}),
                                dcc.Loading(
                                    # An empty tab strip and body until the window opens: the
                                    # tab callback's Input and Output then always exist (a ➕
                                    # anywhere fires refresh-trigger, which it listens to).
                                    html.Div([dbc.Tabs(id="mal-season-tabs", children=[]),
                                              html.Div(id="mal-season-body")], id="mal-season-content"),
                                    type="dot",
                                    color="#8B85FF",
                                    # A redraw inside (👁 Track / ➕ Add) must not hide
                                    # or flash the window; only slow loads spin.
                                    overlay_style={"visibility": "visible"},
                                    delay_show=1200,
                                ),
                            ], style={'padding': '16px 20px', 'minHeight': '400px'}),
                            dbc.ModalFooter(
                                dbc.Button("Close", id="close-mal-modal", className="ms-auto", n_clicks=0, color="secondary"),
                            ),
                        ], id="mal-season-modal", size="xl", is_open=False, scrollable=True, backdrop=False,
                           enforceFocus=False, class_name=page_flip.STAGE_CLASS),
                        # -----------------------------------------------

                        # --- 🎬 Movie & TV Radar (callbacks/screen_radar.py) ---
                        dbc.Modal([
                            dbc.ModalHeader(dbc.ModalTitle("🎬 Movie & TV Radar"), close_button=True),
                            dbc.ModalBody([
                                html.Div([
                                    html.Span("Show", style={'fontWeight': 600}),
                                    dcc.RadioItems(
                                        id='screen-radar-show',
                                        options=[{'label': ' All', 'value': 'all'},
                                                 {'label': ' 🎬 Films', 'value': 'movie'},
                                                 {'label': ' 📺 Series', 'value': 'tv'}],
                                        value='all', inline=True, persistence=True, persistence_type='local'),
                                ], className='tvc-anime-controls'),
                                dcc.Loading(
                                    html.Div(id="screen-radar-content", style={"minHeight": "120px"}),
                                    type="dot", color="#F59E0B",
                                    # ➕ / 👁 redraws keep the window as it is; only slow loads spin.
                                    overlay_style={"visibility": "visible"},
                                    delay_show=1200,
                                ),
                            ], style={'padding': '16px 20px', 'minHeight': '400px'}),
                            dbc.ModalFooter(
                                dbc.Button("Close", id="close-screen-radar-modal", className="ms-auto", n_clicks=0,
                                           color="secondary"),
                            ),
                        ], id="screen-radar-modal", size="xl", is_open=False, scrollable=True, backdrop=False,
                           enforceFocus=False, class_name=page_flip.STAGE_CLASS),

                        # --- Stats Modal ---
                        page_flip.stage_window(get_stats_modal_layout()),

                        # --- Library Search Modal ---
                        page_flip.stage_window(get_library_modal_layout()),

                        # --- Diagnostics Modal ---
                        page_flip.stage_window(get_diagnostics_modal_layout()),

                        # --- Up Next & Activity Modal ---
                        page_flip.stage_window(get_upnext_modal_layout()),

                        # --- IGDB Game Releases Modal ---
                        page_flip.stage_window(get_igdb_modal_layout()),
                        page_flip.stage_window(get_youtube_modal_layout()),

                        # --- 📊 Episode Ratings (Series Graph style) ---
                        page_flip.stage_window(get_ratings_modal_layout()),

                        # --- 📼 Recap before a premiere ---
                        page_flip.stage_window(recap_panel.modal()),


                    ] # Close children of right-panel
                ) # Close right-panel

            ], style=style.MAIN_CONTAINER_STYLE)
        ], style=style.THEMED_CONTENT_STYLE)
    ], style=style.MAIN_DIV_STYLE)
