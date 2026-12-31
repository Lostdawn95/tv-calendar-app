"""📼 Recap window: opened by the 📼 beside a 🎬 Premiere badge on the calendar."""
from __future__ import annotations

import dash
from dash import ALL, Dash, Input, Output
from dash.exceptions import PreventUpdate

from ..domain.recap import build_recap
from ..infra.logging_setup import get_logger
from ..ui import recap_panel as view

log = get_logger(__name__)


def parse_key(key: str) -> tuple[int, int, int, int, str] | None:
    """"tmdb|season|episode|shown season|name" (see calendar_view._recap_key)."""
    try:
        tmdb, season, episode, shown, name = str(key).split("|", 4)
        return int(tmdb), int(season), int(episode), int(shown), name
    except (TypeError, ValueError):
        return None


def render(key: str):
    parsed = parse_key(key)
    if parsed is None:
        return "📼 Recap", view.message("Couldn't tell which show this is.")
    tmdb, season, episode, shown, name = parsed
    title = f"📼 Recap · {name}"
    try:
        return title, view.view(build_recap(tmdb, season, episode, shown, name))
    except Exception as exc:  # a network hiccup shouldn't break the window
        log.warning("Recap for %s failed: %s", name, exc)
        return title, view.message("Couldn't load the recap right now. Try again in a moment.")


def register(app: Dash) -> None:

    @app.callback(
        Output(view.MODAL_ID, "is_open"),
        Output(view.TITLE_ID, "children"),
        Output(view.CONTENT_ID, "children"),
        Input({"type": view.BUTTON_TYPE, "index": ALL}, "n_clicks"),
        prevent_initial_call=True,
    )
    def open_recap(_clicks):
        # A redrawn calendar fires this with no clicks; a real click is
        # exactly one button with n_clicks > 0.
        fired = dash.callback_context.triggered
        trigger = dash.ctx.triggered_id
        if not isinstance(trigger, dict) or len(fired) != 1 or not (fired[0].get("value") or 0) > 0:
            raise PreventUpdate
        title, body = render(str(trigger.get("index")))
        return True, title, body
