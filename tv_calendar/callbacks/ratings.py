"""📊 Ratings window: opens the Series Graph style view of a show or movie.

Opened by the 📊 on each Search Media result. It's one of the card-flip
windows, so it flips in over the calendar like the toolbar windows do.
"""
from __future__ import annotations

import dash
from dash import ALL, Dash, Input, Output
from dash.exceptions import PreventUpdate

from ..domain import series_graph as sg
from ..infra.logging_setup import get_logger
from ..ui import series_graph as view

log = get_logger(__name__)


def render(kind: str, tmdb_id: int | None, title: str):
    """The window's content for one title."""
    if kind == "game":
        return view.message(f"“{title}” is a game. Ratings are for shows and movies.")
    if not tmdb_id:
        return view.message(f"Couldn't find “{title}” on TMDB.")
    try:
        if kind == "movie":
            card = sg.movie_card(tmdb_id)
            return view.movie_view(card) if card else view.message(f"Couldn't load “{title}” from TMDB.")
        status = sg.ensure_imdb_index()
        graph = sg.show_graph(tmdb_id)
        return view.show_view(graph, status) if graph else view.message(f"Couldn't load “{title}” from TMDB.")
    except Exception as exc:  # a network hiccup shouldn't break the window
        log.warning("Ratings for %s %s failed: %s", kind, tmdb_id, exc)
        return view.message(f"Couldn't load the ratings for “{title}” right now. Try again in a moment.")


def register(app: Dash) -> None:
    """Attach this module's callbacks to ``app``."""

    @app.callback(
        Output(view.MODAL_ID, "is_open"),
        Output(view.CONTENT_ID, "children"),
        Input({"type": view.SHOW_BUTTON, "index": ALL}, "n_clicks"),
        prevent_initial_call=True,
    )
    def open_ratings(_show_clicks):
        # Redrawn result cards fire this with no clicks; a real click is
        # exactly one button with n_clicks > 0.
        fired = dash.callback_context.triggered
        trigger = dash.ctx.triggered_id
        if not isinstance(trigger, dict) or len(fired) != 1 or not (fired[0].get("value") or 0) > 0:
            raise PreventUpdate
        try:
            kind, raw_id, title = str(trigger.get("index")).split("|", 2)
        except ValueError:
            raise PreventUpdate
        return True, render(kind, int(raw_id) if raw_id.isdigit() else None, title)
