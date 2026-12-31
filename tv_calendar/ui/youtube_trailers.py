from __future__ import annotations

"""YouTube trailer grid.

A plain grid of IGN's Trailer/Teaser uploads -- thumbnail, upload time, and
view count. Each card is a normal link straight to the video on YouTube
(opens in a new tab). No in-app player, no click-to-select state, no
per-card server round trip: clicking a card just navigates, the way any
other thumbnail link on the web does.
"""

import dash_bootstrap_components as dbc
from dash import dcc, html

from .. import branding
from ..domain.youtube_trailers import format_relative_time, format_view_count
from . import tokens

CARD_MIN_WIDTH = "220px"


def youtube_button(button_id: str = "open-youtube-trailers-btn") -> html.Button:
    """The header button that opens the grid -- the existing branding.YOUTUBE
    icon (a real, if small, YouTube-styled mark: red rounded rect, white
    play triangle), not a new one, so there's exactly one YouTube icon
    asset in the whole app rather than two competing versions."""
    return html.Button(
        html.Img(src=branding.YOUTUBE, style={"width": "20px", "height": "20px",
                                               "display": "block"}),
        id=button_id,
        n_clicks=0,
        title="Browse IGN Trailers & Teasers (YouTube)",
        style={
            "position": "absolute", "width": "30px", "height": "30px",
            "top": "5px", "left": "408px",
            "background": "#ffffff", "border": "1px solid #000000",
            "borderRadius": "100%", "cursor": "pointer", "zIndex": 9999,
            "padding": "0", "display": "flex", "alignItems": "center",
            "justifyContent": "center",
            "boxShadow": "0 3px 12px rgba(0,0,0,0.3)",
        },
    )


def _video_card(video: dict, is_dark: bool) -> html.A:
    """One card, styled to match YouTube's own video-card layout: thumbnail,
    then a bold (up to two-line) title, then a single muted metadata line
    of "views · time ago" -- same order, same font stack (Roboto, YouTube's
    own), same middle-dot separator YouTube itself uses. A plain anchor
    pointed at the video's YouTube URL -- no id, no click handler, nothing
    for a callback to own; the browser does all the work of opening it in
    a new tab."""
    text = tokens.TEXT
    muted = tokens.TEXT_MUTED
    font = "'Roboto', 'YouTube Sans', Arial, Helvetica, sans-serif"

    return html.A(
        [
            html.Img(src=video.get("thumbnail_url", ""), style={
                "width": "100%", "aspectRatio": "16/9", "objectFit": "cover",
                "borderRadius": "12px", "display": "block", "marginBottom": "8px",
            }),
            html.Div(video.get("title", ""), style={
                "fontFamily": font, "fontSize": "14px", "fontWeight": "600",
                "color": text, "lineHeight": "20px", "display": "-webkit-box",
                "WebkitLineClamp": "2", "WebkitBoxOrient": "vertical",
                "overflow": "hidden", "marginBottom": "4px", "letterSpacing": "normal",
            }),
            html.Div(
                f"{format_view_count(video.get('view_count'))} • "
                f"{format_relative_time(video.get('published_at', ''))}",
                style={
                    "fontFamily": font, "fontSize": "12px", "fontWeight": "400",
                    "color": muted, "lineHeight": "18px",
                },
            ),
        ],
        href=video.get("url", "#"),
        target="_blank",
        rel="noopener noreferrer",
        style={
            "textDecoration": "none", "display": "block",
        },
    )


def build_trailer_grid(videos: list[dict] | None, is_dark: bool) -> html.Div:
    """The grid itself. ``videos=None`` means the fetch failed outright
    (shown distinctly from a channel that simply has zero matching
    trailers right now, which is an empty list)."""
    muted = tokens.TEXT_MUTED

    if videos is None:
        return html.Div(
            "Couldn't reach YouTube right now -- try again in a moment.",
            style={"textAlign": "center", "padding": "40px", "color": muted},
        )
    if not videos:
        return html.Div(
            "No Trailer or Teaser uploads found right now.",
            style={"textAlign": "center", "padding": "40px", "color": muted},
        )

    return html.Div(
        [_video_card(v, is_dark) for v in videos],
        style={
            "display": "grid",
            "gridTemplateColumns": f"repeat(auto-fill, minmax({CARD_MIN_WIDTH}, 1fr))",
            "gap": "20px 16px",
            "padding": "4px 2px",
        },
    )


def get_youtube_modal_layout() -> dbc.Modal:
    """The modal itself -- just a header and the grid body."""
    return dbc.Modal([
        dbc.ModalHeader(
            dbc.ModalTitle([
                html.Img(src=branding.YOUTUBE, style={"width": "22px", "height": "22px",
                                                       "marginRight": "8px",
                                                       "verticalAlign": "middle"}),
                "IGN — Trailers & Teasers",
            ]),
            close_button=True,
        ),
        dbc.ModalBody(
            dcc.Loading(html.Div(id="youtube-trailers-grid")),
            style={"maxHeight": "80vh", "overflowY": "auto"},
        ),
    ], id="youtube-trailers-modal", size="lg", is_open=False)
