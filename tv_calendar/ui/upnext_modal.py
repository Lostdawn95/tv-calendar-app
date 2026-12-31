"""
Up Next & Activity panel.

One opt-in 📺 button opens a tabbed modal:

* **Up Next** — your backlog: the next unwatched aired episode per show.
* **Activity** — a GitHub-style watch heatmap over the last year.
* **By Genre** — the same activity, coloured by each day's dominant TMDB genre.

Compact by construction: a single button, a modal, three tabs.
"""
from __future__ import annotations

from datetime import timedelta

import dash_bootstrap_components as dbc
from dash import dcc, html

from . import badges

from ..domain.upnext import Heatmap, NextUp
from . import tokens

ACCENT = "#4caf50"
ACCENT_ALT = "#2196f3"
WARN = "#ff9800"

# Distinct hues for the genre heatmap. Kept small and readable; anything beyond
# these shares the trailing "Other" colour.
GENRE_COLOURS = {
    "Animation": "#e91e63",
    "Action & Adventure": "#f44336",
    "Action": "#f44336",
    "Comedy": "#ffc107",
    "Drama": "#3f51b5",
    "Sci-Fi & Fantasy": "#9c27b0",
    "Crime": "#607d8b",
    "Mystery": "#795548",
    "Documentary": "#009688",
    "Family": "#4caf50",
    "Reality": "#ff5722",
    "Other": "#9e9e9e",
}


def _shade(level: float, is_dark: bool) -> str:
    """GitHub-style green ramp; ``level`` in 0..1."""
    # CSS variables (ui/window_skin.py), so the ramp follows the theme toggle.
    if level <= 0:
        return "var(--tvc-heat-0)"
    if level < 0.25:
        return "var(--tvc-heat-1)"
    if level < 0.5:
        return "var(--tvc-heat-2)"
    if level < 0.75:
        return "var(--tvc-heat-3)"
    return "var(--tvc-heat-4)"


# ---------------------------------------------------------------------------
# Up Next tab
# ---------------------------------------------------------------------------
def build_up_next(entries: list[NextUp], is_dark: bool, since=None, providers=None) -> html.Div:
    """Render the backlog.

    ``providers`` maps TMDB id to streaming providers (see
    :func:`~tv_calendar.api.watch_providers.bulk_watch_providers`), so each show
    says where you can actually go and watch it. Optional: without it the rows
    render exactly as before.
    """
    providers = providers or {}
    text = tokens.TEXT
    muted = tokens.TEXT_MUTED
    card_bg = tokens.SURFACE

    window_note = (
        html.Div(
            f"Counting episodes aired since {since.strftime('%d %b %Y')} "
            "(set UP_NEXT_SINCE or UP_NEXT_MAX_AGE_DAYS to change).",
            style={'fontSize': '10px', 'color': muted, 'marginBottom': '8px',
                   'fontStyle': 'italic'},
        )
        if since else html.Div()
    )

    if not entries:
        return html.Div([
            window_note,
            html.Div(
                "Nothing waiting — you're all caught up. 🎉",
                style={'fontSize': '13px', 'color': muted, 'padding': '20px',
                       'textAlign': 'center'},
            ),
        ])

    rows = []
    for entry in entries:
        behind_label = (
            f"{entry.behind_by} behind" if entry.behind_by > 1 else "next up"
        )
        behind_colour = WARN if entry.behind_by > 1 else ACCENT
        links = []
        if entry.tmdb_id:
            links.append(html.A("TMDB", href=f"https://www.themoviedb.org/tv/{entry.tmdb_id}",
                                target="_blank", style={'fontSize': '11px', 'color': ACCENT_ALT,
                                                        'textDecoration': 'none', 'marginRight': '10px'}))
        if entry.link:
            links.append(html.A("Link", href=entry.link, target="_blank",
                                style={'fontSize': '11px', 'color': ACCENT_ALT, 'textDecoration': 'none'}))

        rows.append(html.Div([
            html.Div([
                html.Span(entry.name, style={'fontWeight': 'bold', 'fontSize': '13px'}),
                html.Span(behind_label, style={
                    'fontSize': '10px', 'fontWeight': 'bold', 'color': '#fff',
                    'backgroundColor': behind_colour, 'borderRadius': '4px',
                    'padding': '1px 6px', 'marginLeft': '8px',
                }),
            ], style={'display': 'flex', 'alignItems': 'center'}),
            html.Div([
                html.Span(entry.label, style={'fontWeight': 'bold', 'color': ACCENT_ALT, 'fontSize': '12px'}),
                html.Span(f"  on your calendar {entry.calendar_date.strftime('%d %b %Y')} "
                          f"({entry.days_ago}d ago)", style={'fontSize': '11px', 'color': muted}),
            ], style={'marginTop': '2px'}),
            html.Div([
                html.Div(links, style=badges.MARKER_ROW_STYLE) if links else html.Div(),
                badges.provider_badges(providers.get(entry.tmdb_id, ()), muted),
            ], style={'display': 'flex', 'justifyContent': 'space-between',
                      'alignItems': 'center', 'gap': '10px', 'marginTop': '4px'}),
        ], style={
            'padding': '8px 10px', 'backgroundColor': card_bg, 'borderRadius': '6px',
            'marginBottom': '6px', 'color': text,
        }))

    header = html.Div(
        f"{len(entries)} show{'s' if len(entries) != 1 else ''} with unwatched aired episodes",
        style={'fontSize': '11px', 'color': muted, 'marginBottom': '8px'},
    )
    return html.Div([window_note, header, *rows])


# ---------------------------------------------------------------------------
# Heatmap tabs (shared grid builder)
# ---------------------------------------------------------------------------
def _heatmap_grid(heatmap: Heatmap, is_dark: bool, genre_mode: bool) -> html.Div:
    if not heatmap.start or not heatmap.end:
        return html.Div("No activity yet.", style={'fontSize': '12px', 'color': tokens.TEXT_MUTED, 'padding': '16px'})

    muted = tokens.TEXT_MUTED
    # Align the grid to weeks: back up to the Sunday on/before start.
    start = heatmap.start - timedelta(days=(heatmap.start.weekday() + 1) % 7)
    weeks: list[list] = []
    cursor = start
    while cursor <= heatmap.end:
        column = []
        for _ in range(7):
            count = heatmap.count(cursor)
            if genre_mode and count:
                genre = heatmap.dominant_genre(cursor) or "Other"
                colour = GENRE_COLOURS.get(genre, GENRE_COLOURS["Other"])
                tip = f"{cursor.strftime('%d %b %Y')}: {count} — {genre}"
            elif count:
                level = count / (heatmap.max_in_day or 1)
                colour = _shade(level, is_dark)
                tip = f"{cursor.strftime('%d %b %Y')}: {count} watched"
            else:
                colour = _shade(0, is_dark)
                tip = f"{cursor.strftime('%d %b %Y')}: none"
            in_window = heatmap.start <= cursor <= heatmap.end
            column.append(html.Div(title=tip, style={
                'width': '11px', 'height': '11px', 'borderRadius': '2px',
                'backgroundColor': colour if in_window else 'transparent',
            }))
            cursor += timedelta(days=1)
        weeks.append(column)

    columns = [
        html.Div(cells, style={'display': 'flex', 'flexDirection': 'column', 'gap': '3px'})
        for cells in weeks
    ]
    grid = html.Div(columns, style={
        'display': 'flex', 'gap': '3px', 'overflowX': 'auto', 'padding': '4px 0',
    })

    if genre_mode:
        used = sorted(heatmap.by_genre.items(), key=lambda kv: -kv[1])[:8]
        legend = html.Div([
            html.Div([
                html.Div(style={'width': '10px', 'height': '10px', 'borderRadius': '2px',
                                'backgroundColor': GENRE_COLOURS.get(genre, GENRE_COLOURS["Other"]),
                                'marginRight': '5px'}),
                html.Span(f"{genre} ({count})", style={'fontSize': '10px', 'color': muted}),
            ], style={'display': 'flex', 'alignItems': 'center', 'marginRight': '12px'})
            for genre, count in used
        ], style={'display': 'flex', 'flexWrap': 'wrap', 'gap': '4px', 'marginTop': '10px'})
    else:
        legend = html.Div([
            html.Span("Less", style={'fontSize': '10px', 'color': muted, 'marginRight': '4px'}),
            *[html.Div(style={'width': '10px', 'height': '10px', 'borderRadius': '2px',
                              'backgroundColor': _shade(lvl, is_dark), 'marginRight': '3px'})
              for lvl in (0, 0.24, 0.49, 0.74, 1.0)],
            html.Span("More", style={'fontSize': '10px', 'color': muted, 'marginLeft': '2px'}),
        ], style={'display': 'flex', 'alignItems': 'center', 'marginTop': '10px'})

    summary = html.Div(
        f"{heatmap.total} watched in the last year · busiest day {heatmap.max_in_day}",
        style={'fontSize': '11px', 'color': muted, 'marginBottom': '8px'},
    )
    return html.Div([summary, grid, legend])


def build_heatmap(heatmap: Heatmap, is_dark: bool) -> html.Div:
    return _heatmap_grid(heatmap, is_dark, genre_mode=False)


def build_genre_heatmap(heatmap: Heatmap, is_dark: bool) -> html.Div:
    return _heatmap_grid(heatmap, is_dark, genre_mode=True)


# ---------------------------------------------------------------------------
# Modal shell
# ---------------------------------------------------------------------------
def get_upnext_modal_layout() -> dbc.Modal:
    return dbc.Modal([
        dbc.ModalHeader(
            dbc.ModalTitle("📺 Up Next & Activity", style={'fontWeight': 'bold'}),
            close_button=True,
        ),
        dbc.ModalBody([
            dcc.Tabs(id="upnext-tabs", value="up-next", children=[
                dcc.Tab(label="Up Next", value="up-next"),
                dcc.Tab(label="Activity", value="activity"),
                dcc.Tab(label="By Genre", value="genre"),
            ]),
            dcc.Loading(html.Div(id="upnext-content", style={'marginTop': '14px'}), color="#4caf50"),
        ], style={'padding': '18px'}),
    ], id="upnext-modal", is_open=False, scrollable=True, size="lg")
