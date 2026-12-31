from __future__ import annotations

"""Countdown widget rendering.

Pure rendering — no I/O. The card shows the nearest events first, each as a
compact row: icon, label, the countdown itself, and the date. Urgency is
carried by colour, so the next thing coming up is findable at a glance without
reading any numbers.
"""

from typing import Iterable

from dash import dcc, html

from ..domain.countdown import CountdownEvent
from . import tokens

# Urgency palette, sharing the app's existing accent hues.
URGENT = "#e74c3c"       # today
SOON = "#f39c12"         # within a week
UPCOMING = "#3498db"     # within a month
DISTANT = "#8e8e93"      # further out
PAST = "#6c757d"

ROW_BASE_STYLE = {
    "display": "flex",
    "alignItems": "center",
    "gap": "9px",
    "padding": "8px 9px",
    "borderRadius": "8px",
    "marginBottom": "6px",
    "borderLeft": "3px solid transparent",
}


def urgency_colour(event: CountdownEvent) -> str:
    if event.is_past:
        return PAST
    days = event.days_until
    if days == 0:
        return URGENT
    if days <= 7:
        return SOON
    if days <= 30:
        return UPCOMING
    return DISTANT


def event_row(event: CountdownEvent, is_dark: bool) -> html.Div:
    """One countdown, with a delete button."""
    colour = urgency_colour(event)
    # Theme-adaptive (CSS variables): ``is_dark`` is kept for callers but the
    # markup is identical in both themes, so a theme switch needs no re-render.
    text_colour, muted, background = tokens.TEXT, tokens.TEXT_MUTED, tokens.SURFACE_2

    return html.Div([
        html.Span(event.icon, style={"fontSize": "17px", "flexShrink": "0"}),
        html.Div([
            html.Div(event.label, title=event.label, style={
                "fontSize": "13px", "fontWeight": "600", "color": text_colour,
                "overflow": "hidden", "textOverflow": "ellipsis", "whiteSpace": "nowrap",
            }),
            html.Div(event.when.strftime("%a, %d %b %Y"), style={
                "fontSize": "10px", "color": muted, "marginTop": "1px",
            }),
        ], style={"flex": "1", "minWidth": "0"}),
        html.Span(event.countdown_text, style={
            "fontSize": "11px", "fontWeight": "bold", "color": colour,
            "whiteSpace": "nowrap", "flexShrink": "0",
        }),
        html.Button("✕", id={"type": "countdown-delete", "label": event.label,
                             "show_id": event.show_id},
                    title="Remove this countdown",
                    style={
                        "background": "none", "border": "none", "color": muted,
                        "cursor": "pointer", "fontSize": "12px", "padding": "0 2px",
                        "flexShrink": "0", "lineHeight": "1",
                    }),
    ], style={**ROW_BASE_STYLE, "backgroundColor": background, "borderLeftColor": colour})


def build_list(events: Iterable[CountdownEvent], is_dark: bool) -> html.Div:
    """The card body: every countdown, or a hint when there are none."""
    events = list(events)
    muted = tokens.TEXT_MUTED

    if not events:
        return html.Div(
            "No countdowns yet — add a date or pin something from your list below.",
            style={"fontSize": "12px", "color": muted, "padding": "8px 2px",
                   "lineHeight": "1.5"},
        )
    return html.Div([event_row(e, is_dark) for e in events])


def build_form(show_options: list[dict], is_dark: bool) -> html.Div:
    """The add controls: a custom event on top, a pin-a-show picker below."""
    muted = tokens.TEXT_MUTED
    label_style = {"fontSize": "10px", "color": muted, "fontWeight": "bold",
                   "textTransform": "uppercase", "letterSpacing": "0.4px",
                   "marginBottom": "4px", "display": "block"}
    input_style = {"width": "100%", "padding": "6px 8px", "borderRadius": "6px",
                   "border": f"1px solid {tokens.BORDER_STRONG}",
                   "backgroundColor": tokens.SURFACE,
                   "color": tokens.TEXT,
                   "fontSize": "12px", "boxSizing": "border-box"}
    button_style = {"width": "100%", "padding": "6px", "borderRadius": "6px",
                    "border": "none", "backgroundColor": tokens.ACCENT_SOLID,
                    "color": "#fff", "fontSize": "12px", "fontWeight": "bold",
                    "cursor": "pointer", "marginTop": "6px"}

    return html.Div([
        html.Hr(style={"borderColor": tokens.BORDER,
                       "margin": "10px 0 8px 0"}),

        html.Label("Add your own", style=label_style),
        dcc.Input(id="countdown-label-input", type="text", debounce=True,
                  placeholder="e.g. Mum's birthday", style=input_style),
        html.Div([
            dcc.Input(id="countdown-date-input", type="text", debounce=True,
                      placeholder="DD/MM/YYYY",
                      style={**input_style, "flex": "1"}),
            dcc.Input(id="countdown-icon-input", type="text", debounce=True,
                      placeholder="🎂", maxLength=4,
                      style={**input_style, "width": "52px", "flex": "0 0 52px",
                             "textAlign": "center"}),
        ], style={"display": "flex", "gap": "6px", "marginTop": "6px"}),
        html.Button("Add countdown", id="countdown-add-button", n_clicks=0,
                    style=button_style),

        html.Label("Or pin from your list", style={**label_style, "marginTop": "12px"}),
        dcc.Dropdown(id="countdown-show-dropdown", options=show_options,
                     placeholder="Choose a show, movie or game…",
                     style={"fontSize": "12px", "color": "#222"}),
        html.Button("Pin release date", id="countdown-pin-button", n_clicks=0,
                    style={**button_style, "backgroundColor": "#8e44ad"}),

        html.Div(id="countdown-feedback", style={"fontSize": "11px", "marginTop": "6px",
                                                 "minHeight": "14px"}),
    ])
