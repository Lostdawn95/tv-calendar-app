"""📀 Home Releases panel: films reaching digital and DVD/Blu-ray.

➕ on a card adds "<title> (Home Release)" to the calendar on its home-release
date (handled with the other ➕ buttons in callbacks/search.py).
"""
from __future__ import annotations

from datetime import date

from dash import Dash, Input, Output, State, html
from dash.exceptions import PreventUpdate

from .. import config
from ..api.home_releases import fetch_home_releases, select
from ..domain.watchlist import WatchlistIndex
from ..excel.service import load_current_data
from ..infra.logging_setup import get_logger
from ..ui import tokens
from ..ui.home_releases import build_home_release_cards

log = get_logger(__name__)


def _missing_choice(selected) -> str:
    """The hint shown when neither 📅 nor 🆕 is lit ('' otherwise). The format
    buttons only narrow the list, so they never need one lit."""
    if not {"upcoming", "recent"} & set(selected or []):
        return "Select 📅 Coming soon or 🆕 Just out to see releases"
    return ""


def register(app: Dash) -> None:
    @app.callback(
        Output('home-release-container', 'children'),
        Input('collapse-home-releases', 'is_open'),
        Input('home-release-filter', 'value'),
        State('theme-toggle', 'value'),  # State: markup is theme-adaptive (CSS variables)
        Input('home-release-search-button', 'n_clicks'),
        Input('home-release-search-input', 'n_submit'),
        Input('refresh-trigger', 'data'),
        State('home-release-search-input', 'value'),
        prevent_initial_call=True,
    )
    def update_home_releases(is_open, selected, theme_value, _clicks, _submit, _refresh, query):
        # Loaded on first open, not at start-up: it is ~60 TMDB lookups.
        if not is_open:
            raise PreventUpdate
        is_dark = 'dark' in (theme_value or [])
        today = date.today()
        hint = _missing_choice(selected)
        if hint:
            return html.Div(hint, style={'color': tokens.TEXT_MUTED, 'textAlign': 'center',
                                         'padding': '20px', 'fontSize': '14px'})
        try:
            movies = fetch_home_releases()
        except Exception as exc:
            log.warning("Home releases failed: %s", exc)
            return html.Div("Couldn't reach TMDB for home releases — try again in a moment",
                            style={'color': '#e53935', 'textAlign': 'center', 'padding': '20px'})
        rows = select(movies, selected, today, query or "")
        try:
            watchlist = WatchlistIndex(load_current_data())
        except Exception as exc:
            log.warning("Couldn't check the watchlist for home releases: %s", exc)
            watchlist = WatchlistIndex(None)
        return build_home_release_cards(rows, is_dark, watchlist, today=today,
                                        limit=config.upcoming_tv_show_display_count)
