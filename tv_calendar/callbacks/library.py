"""Library search modal callbacks: open/close and live filtering."""
from __future__ import annotations

import dash
from dash import Dash, Input, Output, State

from ..api.watch_providers import bulk_watch_providers
from ..domain.library import search_library
from ..excel.service import load_current_data
from ..infra.logging_setup import get_logger
from ..ui.library_modal import build_results

log = get_logger(__name__)


def register(app: Dash) -> None:
    """Attach the library-search callbacks to ``app``."""

    @app.callback(
        Output("library-modal", "is_open"),
        Input("open-library-btn", "n_clicks"),
        State("library-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_library_modal(n_open, is_open):
        return not is_open if n_open else is_open

    @app.callback(
        Output("library-results", "children"),
        Input("library-modal", "is_open"),
        Input("library-search-input", "value"),
        Input("library-type-filter", "value"),
        Input("library-anime-filter", "value"),
        Input("library-watched-filter", "value"),
        Input("library-sort", "value"),
        State("theme-toggle", "value"),
        prevent_initial_call=True,
    )
    def update_library_results(is_open, query, media, anime, watched, sort, theme_value):
        """Re-filter on open and on any control change.

        Reads the workbook through the cached repository, so this is a local
        computation with no network access.
        """
        if not is_open:
            return dash.no_update
        try:
            is_dark = bool(theme_value) and "dark" in theme_value
            entries = search_library(
                load_current_data(),
                query=query or "",
                media=media or "all",
                anime=anime or "all",
                watched=watched or "all",
                sort=sort or "name",
            )
            providers = bulk_watch_providers(
                (e.media_type if e.media_type in ("tv", "movie") else "tv", e.tmdb_id)
                for e in entries if e.tmdb_id
            )
            return build_results(entries, is_dark, providers=providers)
        except Exception as exc:
            log.error("Library search failed: %s", exc)
            from dash import html

            return html.Div(
                "Search unavailable right now.",
                style={"color": "#ff9800", "padding": "10px"},
            )
