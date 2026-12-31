"""🔎 Calendar search box (toolbar row).

Typing lists your matching titles; clicking one (or Enter for the first)
jumps the calendar to its month and highlights it, dimming everything else.
TV results carry season chips (S1 · Mar 2025 …): a chip jumps to that
season's premiere month and shows that season's episodes. While focused, a
banner beside the box offers ◀ / ▶ to step between seasons and ✕ to clear.

The focus lives in the ``calendar-focus`` store; ``callbacks/calendar_cb``
reads it to pick the month, highlight and swap in the season.
"""
from __future__ import annotations

from datetime import date

import dash
from dash import ALL, Dash, Input, Output, State, ctx, html, no_update
from dash.exceptions import PreventUpdate

from ..domain import calendar_search as cs
from ..excel.service import load_current_data
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

KIND_ICON = {"tv": "📺", "anime": "🌸", "movie": "🎬", "game": "🎮"}
PICK = "cal-search-pick"


def _pick_id(kind: str, value: str) -> dict:
    return {"type": PICK, "index": f"{kind}|{value}"}


def _fmt_month(d: date | None) -> str:
    return d.strftime("%b %Y") if d else "TBA"


def result_rows(matches: list[cs.Match]):
    if not matches:
        return html.Div("No title on your calendar matches.", className="tvc-cs-empty")
    rows = []
    for m in matches:
        chips = []
        for s in m.seasons:
            current = s.number == m.current_season
            chips.append(html.Button(
                [f"S{s.number}", html.Span(f" · {_fmt_month(s.premiere)}", className="tvc-cs-chip-date")],
                id=_pick_id("season", f"{s.number}|{m.name}"), n_clicks=0,
                className="tvc-cs-chip" + (" tvc-cs-chip--current" if current else ""),
                title=(f"Season {s.number}: {s.episodes} episodes" if s.episodes else f"Season {s.number}")
                + (" · the season on your calendar" if current else ""),
                disabled=s.premiere is None))
        rows.append(html.Div([
            html.Button([
                html.Span(KIND_ICON.get(m.kind, "📺"), className="tvc-cs-icon"),
                html.Span(m.name, className="tvc-cs-name"),
                html.Span(m.start.strftime("%b %d, %Y").replace(" 0", " ") if m.start else "",
                          className="tvc-cs-date"),
            ], id=_pick_id("title", m.name), n_clicks=0, className="tvc-cs-title",
                title="Jump to it on the calendar"),
            html.Div(chips, className="tvc-cs-chips") if len(chips) > 1 else None,
        ], className="tvc-cs-row"))
    return rows


def banner(focus: dict | None):
    """'🔎 Daredevil · Season 1  ◀ ▶  ✕' beside the box while a title is focused."""
    if not focus:
        return None
    seasons = [n for n, premiere in focus.get("seasons") or [] if premiere]
    season = focus.get("season") or focus.get("current_season")
    children = [html.Span("🔎", style={'fontSize': '12px'}),
                html.Span(focus["name"], className="tvc-cs-focus-name", title=focus["name"])]
    if season and len(seasons) > 1:
        i = seasons.index(season) if season in seasons else -1
        prev_s = seasons[i - 1] if i > 0 else None
        next_s = seasons[i + 1] if 0 <= i < len(seasons) - 1 else None
        children += [
            html.Button("◀", id=_pick_id("season", f"{prev_s}|{focus['name']}"), n_clicks=0,
                        className="tvc-cs-step", disabled=prev_s is None,
                        title=f"Season {prev_s}" if prev_s else "First season"),
            html.Span(f"S{season}", className="tvc-cs-focus-season"),
            html.Button("▶", id=_pick_id("season", f"{next_s}|{focus['name']}"), n_clicks=0,
                        className="tvc-cs-step", disabled=next_s is None,
                        title=f"Season {next_s}" if next_s else "Latest season"),
        ]
    children.append(html.Button("✕", id=_pick_id("clear", "-"), n_clicks=0, className="tvc-cs-step",
                                title="Clear the highlight"))
    return html.Div(children, className="tvc-cs-focus")


def _find(name: str) -> cs.Match | None:
    matches = cs.search(load_current_data(), name, limit=50)
    exact = [m for m in matches if m.name == name]
    return cs.with_seasons(exact[:1])[0] if exact else None


def register(app: Dash) -> None:
    @app.callback(
        Output("calendar-search-results", "children"),
        Output("calendar-search-results", "className"),
        Input("calendar-search", "value"),
        prevent_initial_call=True,
    )
    def show_results(query):
        if not (query or "").strip():
            return None, "tvc-cs-results"
        try:
            matches = cs.with_seasons(cs.search(load_current_data(), query))
        except Exception as exc:
            log.warning("Calendar search failed: %s", exc)
            matches = []
        return result_rows(matches), "tvc-cs-results tvc-cs-results--open"

    @app.callback(
        Output("calendar-focus", "data"),
        Output("calendar-search", "value"),
        Input({"type": PICK, "index": ALL}, "n_clicks"),
        Input("calendar-search", "n_submit"),
        Input("today-btn", "n_clicks"),
        State("calendar-search", "value"),
        State("calendar-focus", "data"),
        prevent_initial_call=True,
    )
    def pick(_clicks, _submit, _today, query, focus):
        trigger = ctx.triggered_id
        if trigger == "today-btn":                            # 📅 Today: back to the plain view
            if focus is None:
                raise PreventUpdate
            return None, ""
        if trigger == "calendar-search":                      # Enter: the first match
            first = cs.search(load_current_data(), query, limit=1)
            if not first:
                raise PreventUpdate
            return cs.make_focus(cs.with_seasons(first)[0], None), ""
        if not isinstance(trigger, dict) or not ctx.triggered[0].get("value"):
            raise PreventUpdate                               # a new button rendering, not a click
        kind, _, rest = str(trigger.get("index", "")).partition("|")
        if kind == "clear":
            return None, no_update
        if kind == "title":
            match = _find(rest)
            return (cs.make_focus(match, None), "") if match else (no_update, no_update)
        if kind == "season":
            number, _, name = rest.partition("|")
            if not number.isdigit():
                raise PreventUpdate
            match = _find(name)
            return (cs.make_focus(match, int(number)), "") if match else (no_update, no_update)
        raise PreventUpdate

    @app.callback(
        Output("calendar-focus-banner", "children"),
        Input("calendar-focus", "data"),
    )
    def show_banner(focus):
        return banner(focus)
