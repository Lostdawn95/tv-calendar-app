"""Up Next & Activity modal callbacks: open/close and per-tab rendering."""
from __future__ import annotations

import dash
from dash import Dash, Input, Output, State

from ..api.tmdb import get_media_genres
from ..api.watch_providers import bulk_watch_providers
from ..domain.episodes import get_show_episode_details
from ..domain.upnext import (
    compute_genre_heatmap,
    compute_heatmap,
    compute_up_next,
)
from ..excel.service import load_current_data
from ..infra.logging_setup import get_logger
from ..ui.upnext_modal import (
    build_genre_heatmap,
    build_heatmap,
    build_up_next,
)

log = get_logger(__name__)


def register(app: Dash) -> None:
    """Attach the Up Next & Activity callbacks to ``app``."""

    @app.callback(
        Output("upnext-modal", "is_open"),
        Input("open-upnext-btn", "n_clicks"),
        State("upnext-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_upnext_modal(n_open, is_open):
        return not is_open if n_open else is_open

    @app.callback(
        Output("upnext-content", "children"),
        Input("upnext-modal", "is_open"),
        Input("upnext-tabs", "value"),
        State("theme-toggle", "value"),
        prevent_initial_call=True,
    )
    def render_upnext(is_open, tab, theme_value):
        """Render the active tab. Reads workbook + cached episode/genre data."""
        if not is_open:
            return dash.no_update
        try:
            is_dark = bool(theme_value) and "dark" in theme_value
            frame = load_current_data()

            if tab == "activity":
                return build_heatmap(compute_heatmap(frame), is_dark)
            if tab == "genre":
                return build_genre_heatmap(
                    compute_genre_heatmap(frame, get_media_genres), is_dark
                )
            # default: Up Next
            from datetime import date as _date

            from ..domain.upnext import resolve_since

            cutoff = resolve_since(_date.today())
            entries = compute_up_next(frame, get_show_episode_details, since=cutoff)
            providers = bulk_watch_providers(
                ("tv", e.tmdb_id) for e in entries if e.tmdb_id
            )
            return build_up_next(entries, is_dark, since=cutoff, providers=providers)
        except Exception as exc:
            log.error("Up Next / Activity failed: %s", exc)
            from dash import html

            return html.Div(
                "This view is unavailable right now.",
                style={"color": "#ff9800", "padding": "10px"},
            )
