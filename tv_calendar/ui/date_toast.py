"""📅 Toast: release dates that moved (domain/date_watch.py).

Sits in the bottom-right toast stack with the new-season one and behaves the same
way: it shows what changed in the last few days (``DATE_CHANGE_NOTIFY_DAYS``,
3 by default) every time the app opens, until those days pass. Colours are
design tokens, so it follows light/dark mode.
"""
from __future__ import annotations

from datetime import date

import dash_bootstrap_components as dbc
from dash import html

from ..domain.date_watch import ChangeGroup
from . import tokens
from .season_toast import BODY_STYLE, ROW_STYLE, TOAST_STYLE

TOAST_ID = "date-toast"
TOAST_BODY_ID = "date-toast-body"

HEADER_STYLE = {
    "background": "linear-gradient(90deg, #0EA5E9 0%, #2563EB 100%)",
    "color": "#ffffff",
    "fontWeight": "bold",
    "fontSize": "14px",
    "border": "none",
    "padding": "10px 12px",
}


def _day(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%a, %b %d").replace(" 0", " ")


def _age(detected_on: str, today: date) -> str:
    days = (today - date.fromisoformat(detected_on)).days
    return "today" if days <= 0 else "yesterday" if days == 1 else f"{days}d ago"


def _row(g: ChangeGroup, today: date) -> html.Div:
    colour = "#DC2626" if g.days > 0 else "#16A34A"
    path = "movie" if g.kind == "movie" else "tv"
    title = f"{g.name} · {g.label}" if g.label and g.kind != "movie" else g.name
    name = (html.A(title, href=f"https://www.themoviedb.org/{path}/{g.tmdb_id}", target="_blank",
                   style={"color": tokens.TEXT, "textDecoration": "none"})
            if g.tmdb_id else title)
    return html.Div([
        html.Div(name, title=title, style={
            "fontSize": "13.5px", "fontWeight": "700", "overflow": "hidden",
            "textOverflow": "ellipsis", "whiteSpace": "nowrap"}),
        html.Div([
            html.Span(g.headline, style={
                "fontSize": "11px", "fontWeight": "700", "color": "#fff",
                "backgroundColor": colour, "borderRadius": "999px",
                "padding": "1px 8px", "whiteSpace": "nowrap"}),
            html.Span([html.S(_day(g.old)), " → ", html.B(_day(g.new))],
                      style={"fontSize": "12px", "color": tokens.TEXT_MUTED}),
            html.Span(_age(g.detected_on, today),
                      style={"fontSize": "11px", "color": tokens.TEXT_FAINT, "marginLeft": "auto"}),
        ], style={"display": "flex", "alignItems": "center", "gap": "8px",
                  "flexWrap": "wrap", "marginTop": "4px"}),
        html.Div(f"TMDB's date. Your calendar keeps the date you set ({_day(g.calendar)}); "
                 "change it with ✏️ if it applies to you.",
                 style={"fontSize": "11px", "color": tokens.TEXT_FAINT, "marginTop": "4px"})
        if g.calendar else None,
    ], style=ROW_STYLE)


def build_body(groups: list[ChangeGroup], days: int, today: date | None = None) -> html.Div:
    today = today or date.today()
    rows = [_row(g, today) for g in groups]
    span = "today" if days <= 1 else f"the last {days} days"
    note = ("the calendar already shows the new dates." if not all(g.calendar for g in groups)
            else "TMDB's dates.")
    rows.append(html.Div(f"Found in {span} · {note}", style={
        "fontSize": "10.5px", "color": tokens.TEXT_FAINT, "marginTop": "8px", "textAlign": "right"}))
    return html.Div(rows)


def header_text(groups: list[ChangeGroup]) -> str:
    if len(groups) == 1:
        g = groups[0]
        return f"📅  {g.name}: {g.headline.lower()}"
    return f"📅  {len(groups)} release dates changed"


def toast() -> dbc.Toast:
    """The (initially hidden) toast, for the layout's toast stack."""
    return dbc.Toast(
        html.Div(id=TOAST_BODY_ID),
        id=TOAST_ID,
        header="📅  Release date changed",
        is_open=False,
        dismissable=True,
        duration=None,
        style=TOAST_STYLE,
        header_style=HEADER_STYLE,
        body_style=BODY_STYLE,
    )
