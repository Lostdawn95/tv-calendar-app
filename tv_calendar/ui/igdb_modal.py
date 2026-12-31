"""
Game Releases browser — Top 50 (default) and All Upcoming.

A 🕹️ button opens a modal with two tabs. The modal opens on **Top 50**,
which loads a single fast IGDB page (no full scan needed). Switching to
**All Games** fetches the full paginated list lazily, only then. Both
respect the "search window" days control (default 365, editable down before
searching). A "Refresh" button in the footer force-refetches, bypassing
cache.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from ..api.igdb import DEFAULT_DAYS, GameRelease
from . import tokens

ACCENT = "#8e44ad"       # game purple, matching the calendar cells
ACCENT_TOP = "#e67e22"   # amber for top-50 highlights

PLATFORM_PC_COLOR = "#ff3b3b"    # bold red
PLATFORM_PS_COLOR = "#2f7dff"    # bold blue

#: Cover thumbnails, at 2x the original 64x86 / 132x62 so the key art is
#: actually legible in the list rather than a postage stamp.
COVER_W = "128px"
COVER_H = "172px"

#: Wide store capsules (Steam's header art) are roughly 2.1:1. Rendering them
#: in the portrait box above and cropping to fill cut the titles in half, so
#: they get their own box at their own aspect ratio.
COVER_WIDE_W = "264px"
COVER_WIDE_H = "124px"
COVER_PLACEHOLDER_BG = "var(--tvc-surface-3)"

# Curated colors for common IGDB genres. Anything not listed here falls back
# to a deterministic color from FALLBACK_GENRE_PALETTE, keyed by name so the
# same genre always renders the same color.
GENRE_COLORS: dict[str, str] = {
    "shooter": "#e74c3c",
    "role-playing (rpg)": "#9b59b6",
    "rpg": "#9b59b6",
    "adventure": "#27ae60",
    "platform": "#f39c12",
    "puzzle": "#16a085",
    "racing": "#2980b9",
    "sport": "#1abc9c",
    "strategy": "#8e44ad",
    "simulator": "#34495e",
    "fighting": "#c0392b",
    "indie": "#7f8c8d",
    "arcade": "#d35400",
    "hack and slash/beat 'em up": "#a93226",
    "turn-based strategy (tbs)": "#6c3483",
    "real time strategy (rts)": "#5b2c6f",
    "music": "#e91e63",
    "point-and-click": "#00897b",
    "visual novel": "#ec407a",
    "tactical": "#455a64",
    "quiz/trivia": "#fbc02d",
    "pinball": "#8d6e63",
    "card & board game": "#00acc1",
    "moba": "#5e35b1",
}
FALLBACK_GENRE_PALETTE = [
    "#546e7a", "#6d4c41", "#00838f", "#558b2f", "#ad1457",
    "#4527a0", "#2e7d32", "#c62828", "#4e342e", "#00695c",
]


def _color_for_genre(genre: str) -> str:
    key = genre.strip().lower()
    if key in GENRE_COLORS:
        return GENRE_COLORS[key]
    idx = sum(ord(c) for c in key) % len(FALLBACK_GENRE_PALETTE)
    return FALLBACK_GENRE_PALETTE[idx]


def _genre_chip(genre: str) -> html.Span:
    return html.Span(genre, style={
        "display": "inline-block", "fontSize": "10px", "fontWeight": "bold",
        "color": "#ffffff", "backgroundColor": _color_for_genre(genre),
        "borderRadius": "8px", "padding": "1px 7px",
        "marginRight": "4px", "marginTop": "3px",
    })


def _platform_label(platform: str, muted: str) -> html.Span:
    p = platform.lower()
    if "pc" in p or "windows" in p:
        style = {"color": PLATFORM_PC_COLOR, "fontWeight": "bold", "fontSize": "11px"}
    elif "playstation" in p or "ps5" in p:
        style = {"color": PLATFORM_PS_COLOR, "fontWeight": "bold", "fontSize": "11px"}
    else:
        style = {"color": muted, "fontSize": "11px"}
    return html.Span(platform, style=style)


def _poster(game: GameRelease) -> html.Div:
    """The thumbnail, sized to whichever art shape the source provided."""
    landscape = getattr(game, "art_landscape", False)
    width = COVER_WIDE_W if landscape else COVER_W
    height = COVER_WIDE_H if landscape else COVER_H

    if game.cover_url:
        return html.Img(src=game.cover_url, alt=game.name, style={
            # "contain" over "cover": these are wordmark-heavy key art, and
            # cropping to fill slices the title off. Letterboxing keeps the
            # whole image readable.
            "width": width, "height": height, "objectFit": "contain",
            "backgroundColor": COVER_PLACEHOLDER_BG,
            "borderRadius": "6px", "flexShrink": "0",
            "boxShadow": "0 2px 6px rgba(0,0,0,0.4)",
        })
    return html.Div("🎮", style={
        "width": width, "height": height, "borderRadius": "6px",
        "backgroundColor": COVER_PLACEHOLDER_BG, "display": "flex",
        "alignItems": "center", "justifyContent": "center",
        "fontSize": "52px", "flexShrink": "0",
    })


def _add_buttons(game: GameRelease, is_dark: bool):
    """"Add to calendar" / "Add countdown" for a game with a known date.

    Only rendered when the release has a real date. Steam and IGDB both list
    plenty of titles as "Coming soon" or "Q1 2027", and neither the calendar
    nor a countdown can do anything useful with those — offering the button
    anyway would just produce a row with a blank date.
    """
    if not game.release_timestamp:
        return html.Div()

    key = {"name": game.name[:80], "ts": int(game.release_timestamp)}
    base = {
        "fontSize": "11px", "fontWeight": "bold", "border": "none",
        "borderRadius": "6px", "padding": "4px 10px", "cursor": "pointer",
        "color": "#ffffff", "whiteSpace": "nowrap",
    }

    return html.Div([
        html.Button("📅 Calendar", id={"type": "igdb-add-calendar", **key},
                    n_clicks=0, title=f"Add {game.name} to your calendar",
                    style={**base, "backgroundColor": "#4caf50"}),
        html.Button("⏱️ Countdown", id={"type": "igdb-add-countdown", **key},
                    n_clicks=0, title=f"Add a countdown for {game.name}",
                    style={**base, "backgroundColor": "#8e44ad"}),
    ], style={"display": "flex", "gap": "6px", "marginTop": "6px",
              "flexWrap": "wrap"})


def _game_row(game: GameRelease, rank: int | None, is_dark: bool) -> html.Div:
    text = tokens.TEXT
    muted = tokens.TEXT_MUTED
    card_bg = tokens.SURFACE
    accent = ACCENT_TOP if rank is not None else ACCENT

    children = []
    if rank is not None:
        children.append(html.Div(
            str(rank),
            style={
                "width": "26px", "height": "26px", "borderRadius": "50%",
                "backgroundColor": accent, "color": "#fff", "display": "flex",
                "alignItems": "center", "justifyContent": "center",
                "fontWeight": "bold", "fontSize": "11px", "flexShrink": "0",
                "marginTop": "2px",
            },
        ))
    children.append(_poster(game))

    anticipation_badge = []
    if game.anticipation > 0:
        anticipation_badge = [html.Span(
            f"🔥 {game.anticipation:,}",
            style={
                "fontSize": "10px", "fontWeight": "bold", "color": "#fff",
                "backgroundColor": ACCENT_TOP, "borderRadius": "10px",
                "padding": "1px 8px", "marginLeft": "8px",
            },
        )]

    children.append(html.Div([
        html.Div([
            html.Span(game.name, style={
                "fontWeight": "bold", "fontSize": "14px", "color": text,
            }),
            *anticipation_badge,
        ], style={"display": "flex", "alignItems": "center", "flexWrap": "wrap"}),
        html.Div([
            html.Span(f"📅 {game.release_date_human}", style={
                "fontSize": "12px", "color": accent, "fontWeight": "bold",
            }),
            html.Span("  ·  ", style={"fontSize": "11px", "color": muted}),
            _platform_label(game.platform, muted),
        ], style={"marginTop": "3px", "display": "flex", "alignItems": "center"}),
        # Genres and studio are omitted rather than rendered empty: the Steam
        # tab's source doesn't expose either, and a bare "🏢" reads as a bug.
        html.Div([_genre_chip(g) for g in game.genres], style={
            "marginTop": "3px", "display": "flex", "flexWrap": "wrap",
        }) if game.genres else html.Div(),
        html.Div(f"🏢 {game.studios}", style={
            "fontSize": "11px", "color": muted, "marginTop": "3px",
        }) if game.studios else html.Div(),
        _add_buttons(game, is_dark),
    ], style={"flex": "1", "minWidth": "0"}))

    return html.Div(children, style={
        "display": "flex", "alignItems": "flex-start", "gap": "10px",
        "padding": "10px 12px", "backgroundColor": card_bg,
        "borderRadius": "8px", "marginBottom": "6px",
        "borderLeft": f"4px solid {accent}",
    })


def build_games_list(
    games: list[GameRelease],
    is_dark: bool,
    ranked: bool = False,
) -> html.Div:
    """Render a list of games, optionally with rank numbers."""
    muted = tokens.TEXT_MUTED

    if not games:
        return html.Div(
            "No games found. Try widening the search window or click Refresh.",
            style={"color": muted, "textAlign": "center", "padding": "30px", "fontSize": "13px"},
        )

    header = html.Div(
        f"{len(games)} game{'s' if len(games) != 1 else ''}",
        style={"fontSize": "11px", "color": muted, "marginBottom": "8px"},
    )
    rows = [
        _game_row(game, rank=(i + 1) if ranked else None, is_dark=is_dark)
        for i, game in enumerate(games)
    ]
    return html.Div([header, *rows])


def get_igdb_modal_layout() -> dbc.Modal:
    """The modal shell — contents filled by the callback on open."""
    return dbc.Modal([
        dbc.ModalHeader(
            dbc.ModalTitle("🕹️ Upcoming Game Releases", style={"fontWeight": "bold"}),
            close_button=True,
        ),
        dbc.ModalBody([
            html.Div([
                html.Span("Search window:", style={
                    "fontSize": "12px", "marginRight": "8px", "fontWeight": "bold",
                }),
                dcc.Input(
                    id="igdb-days-input", type="number", value=DEFAULT_DAYS,
                    min=1, max=730, step=1,
                    style={"width": "72px", "marginRight": "6px"},
                ),
                html.Span("days ahead", style={
                    "fontSize": "12px", "marginRight": "12px", "color": tokens.TEXT_MUTED,
                }),
                dbc.Button("Search", id="igdb-search-btn", n_clicks=0,
                           size="sm", color="primary", outline=True),
            ], style={
                "display": "flex", "alignItems": "center", "marginBottom": "12px",
            }),
            dcc.Tabs(id="igdb-tabs", value="steam", children=[
                dcc.Tab(label="🎯 Top 50 Wishlisted (Steam)", value="steam"),
                dcc.Tab(label="🔥 Top 50 Most Anticipated", value="top50"),
                dcc.Tab(label="All Upcoming (PC & PS5)", value="all"),
            ]),
            html.Div(id="igdb-add-feedback", style={
                "fontSize": "12px", "fontWeight": "bold", "minHeight": "18px",
                "marginTop": "8px",
            }),
            dcc.Loading(
                html.Div(id="igdb-content", style={"marginTop": "14px", "minHeight": "120px"}),
                color="#8e44ad",
            ),
        ], style={"padding": "18px"}),
        dbc.ModalFooter([
            dbc.Button("Refresh", id="igdb-refresh-btn", n_clicks=0,
                       color="primary", size="sm"),
            dbc.Button("Close", id="close-igdb-modal", className="ms-auto",
                       n_clicks=0, color="secondary", size="sm"),
        ]),
    ], id="igdb-modal", is_open=False, scrollable=True, size="lg")
