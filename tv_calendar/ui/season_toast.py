"""Toast announcing new seasons / premiere dates of shows you track.

Shares the bottom-right toast stack with the moved-dates toast (``TOAST_STACK_ID``
in the layout) so the two never overlap. Colours are design tokens, so it
follows light/dark mode with no callback.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import html

from ..domain.season_watch import (NEW_SEASON, STATUS_CANCELED, STATUS_ENDED, STATUS_REVIVED,
                                   STEAM_DATED, STEAM_DELAYED, STEAM_SALE, SeasonEvent)
from . import tokens

#: One-shot timer that fires the notifications just after the page loads.
TOAST_TIMER_ID = "toast-check"
TOAST_ID = "season-toast"
TOAST_BODY_ID = "season-toast-body"
#: Event keys currently shown (so dismissing can remember them).
SHOWN_STORE_ID = "season-toast-shown"
#: localStorage list of dismissed event keys.
DISMISSED_STORE_ID = "season-toast-dismissed"
#: Fixed bottom-right column holding every toast.
TOAST_STACK_ID = "toast-stack"

TOAST_STYLE = {
    "width": "370px",
    "maxWidth": "calc(100vw - 36px)",
    "borderRadius": "14px",
    "overflow": "hidden",
    "border": f"1px solid {tokens.BORDER}",
    "boxShadow": "0 10px 30px rgba(16,24,40,0.28)",
    "backgroundColor": tokens.SURFACE,
}

HEADER_STYLE = {
    "background": "linear-gradient(90deg, #4F46E5 0%, #7C3AED 100%)",
    "color": "#ffffff",
    "fontWeight": "bold",
    "fontSize": "14px",
    "border": "none",
    "padding": "10px 12px",
}

BODY_STYLE = {
    "backgroundColor": tokens.SURFACE,
    "color": tokens.TEXT,
    "padding": "4px 10px 10px 10px",
    "maxHeight": "320px",
    "overflowY": "auto",
}

ROW_STYLE = {
    "padding": "8px 10px",
    "borderRadius": "9px",
    "backgroundColor": tokens.SURFACE_2,
    "border": f"1px solid {tokens.BORDER}",
    "marginTop": "6px",
}


def event_key(event: SeasonEvent) -> str:
    """Stable id of one announcement (what dismissing remembers)."""
    key = f"{event.show_id}|{event.season}|{event.kind}|{event.premiere or 'tba'}"
    # Each sale is its own announcement (dismissing one doesn't hide the next).
    return f"{key}|{event.label}|{event.detected_on}" if event.kind == STEAM_SALE else key


def badge_colour(kind: str) -> str:
    if kind in (NEW_SEASON, STEAM_DATED, STATUS_REVIVED):
        return "#16A34A"
    if kind in (STEAM_DELAYED, STATUS_CANCELED):
        return "#DC2626"
    if kind == STEAM_SALE:
        return "#7C3AED"
    if kind == STATUS_ENDED:
        return "#64748B"
    return "#D97706"


def _row(event: SeasonEvent) -> html.Div:
    colour = badge_colour(event.kind)
    href =event.url or (f"https://www.themoviedb.org/tv/{event.tmdb_id}" if event.tmdb_id else None)
    label = f"🎮 {event.name}" if event.is_steam else event.name
    name = (html.A(label, href=href, target="_blank",
                   style={"color": tokens.TEXT, "textDecoration": "none"})
            if href else label)
    return html.Div([
        html.Div(name, title=event.name, style={
            "fontSize": "13.5px", "fontWeight": "700", "overflow": "hidden",
            "textOverflow": "ellipsis", "whiteSpace": "nowrap"}),
        html.Div([
            html.Span(event.headline(), style={
                "fontSize": "11px", "fontWeight": "700", "color": "#fff",
                "backgroundColor": colour, "borderRadius": "999px",
                "padding": "1px 8px", "whiteSpace": "nowrap"}),
            html.Span(event.when_text(), style={"fontSize": "12px", "color": tokens.TEXT_MUTED}),
        ], style={"display": "flex", "alignItems": "center", "gap": "8px",
                  "flexWrap": "wrap", "marginTop": "4px"}),
    ], style=ROW_STYLE)


def _footer(events: list[SeasonEvent]) -> str:
    if all(e.kind == STEAM_SALE for e in events):
        return "Prices from the Steam store."
    events = [e for e in events if e.kind != STEAM_SALE]
    if all(e.is_status for e in events):
        return "Show status from TMDB."
    events = [e for e in events if not e.is_status]
    if any(e.premiere for e in events):
        text = "Your calendar now shows the new dates."
    elif all(e.is_steam for e in events):
        text = "Its calendar day stays until you remove it."
    else:
        text = "It will appear on your calendar once TMDB dates it."
    if any(e.kind == STEAM_DELAYED for e in events) and any(e.premiere for e in events):
        text += " A delayed game keeps its old day until you remove it."
    return text


def build_body(events: list[SeasonEvent]) -> html.Div:
    rows = [_row(e) for e in events]
    footer = _footer(events)
    rows.append(html.Div(footer, style={
        "fontSize": "10.5px", "color": tokens.TEXT_FAINT, "marginTop": "8px", "textAlign": "right"}))
    return html.Div(rows)


def header_text(events: list[SeasonEvent]) -> str:
    if len(events) == 1:
        e = events[0]
        icon = "🏷️" if e.kind == STEAM_SALE else "🎮" if e.is_steam else "📺"
        return f"{icon}  {e.name}: {e.headline()}"
    if all(e.kind == STEAM_SALE for e in events):
        return f"🏷️  {len(events)} wishlist games on sale"
    if all(e.is_steam for e in events):
        return f"🎮  {len(events)} updates on your wishlist"
    if any(e.is_steam for e in events):
        return f"🔔  {len(events)} release updates"
    if any(e.is_status for e in events):
        return f"📺  {len(events)} updates for your shows"
    return f"📺  {len(events)} season updates for your shows"


def toast() -> dbc.Toast:
    """The (initially hidden) toast component, for inclusion in the layout."""
    return dbc.Toast(
        html.Div(id=TOAST_BODY_ID),
        id=TOAST_ID,
        header="📺  New season",
        is_open=False,
        dismissable=True,
        duration=None,
        style=TOAST_STYLE,
        header_style=HEADER_STYLE,
        body_style=BODY_STYLE,
    )
