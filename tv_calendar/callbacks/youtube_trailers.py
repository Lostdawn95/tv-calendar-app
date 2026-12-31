"""YouTube trailer grid callback.

Two callbacks, nothing more: one opens/closes the modal, the other fetches
IGN's Trailer/Teaser uploads and renders the plain grid when the modal
opens. There's no in-app player and no card-click state to manage, so
there's no need for the single-owner-callback juggling that used to live
here -- each callback just owns the one thing it renders.
"""
from __future__ import annotations

from dash import Dash, Input, Output, State

from ..api.youtube import get_channel_trailer_videos
from ..infra.logging_setup import get_logger
from ..ui.youtube_trailers import build_trailer_grid

log = get_logger(__name__)

#: The channel this widget browses. A single constant, not a setting, since
#: changing it also means the "IGN -- Trailers & Teasers" modal title and the
#: button's tooltip would need to change to match -- if this ever needs to be
#: configurable, do all three together.
CHANNEL_HANDLE = "IGN"


def register(app: Dash) -> None:
    @app.callback(
        Output("youtube-trailers-modal", "is_open"),
        Input("open-youtube-trailers-btn", "n_clicks"),
        State("youtube-trailers-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_modal(n_clicks, is_open):
        if n_clicks:
            return not is_open
        return is_open

    @app.callback(
        Output("youtube-trailers-grid", "children"),
        Input("youtube-trailers-modal", "is_open"),
        State("theme-toggle", "value"),
        prevent_initial_call=True,
    )
    def render_grid(is_open, theme_value):
        if not is_open:
            return []

        is_dark = "dark" in (theme_value or [])
        try:
            videos = get_channel_trailer_videos(CHANNEL_HANDLE)
        except Exception as exc:
            log.warning("Couldn't load YouTube trailers: %s", exc)
            videos = None

        video_list = list(videos) if videos is not None else None
        return build_trailer_grid(video_list, is_dark)
