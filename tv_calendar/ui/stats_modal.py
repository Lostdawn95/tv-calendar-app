"""
Statistics panel.

Deliberately opt-in: a single 📊 button alongside the existing floating actions,
opening a modal. Nothing is added to the always-visible layout, so the calendar
is exactly as uncluttered as before — the numbers are one click away rather than
competing for attention.

Inside, the density is front-loaded: four headline pills, then a 12-month bar
sparkline, then supporting detail. Scannable in a second, explorable if you want.
"""
from __future__ import annotations

from typing import Any

import dash_bootstrap_components as dbc
from dash import dcc, html

from ..domain.stats import LibraryStats
from . import tokens

ACCENT = "#4caf50"
ACCENT_ALT = "#2196f3"
WARN = "#ff9800"


def _pill(value: str, label: str, colour: str, is_dark: bool) -> html.Div:
    return html.Div([
        html.Div(value, style={
            'fontSize': '22px', 'fontWeight': 'bold', 'color': colour, 'lineHeight': '1.1',
        }),
        html.Div(label, style={
            'fontSize': '11px', 'color': tokens.TEXT_MUTED, 'marginTop': '2px',
        }),
    ], style={
        'flex': '1', 'minWidth': '90px', 'textAlign': 'center', 'padding': '10px 6px',
        'backgroundColor': tokens.SURFACE, 'borderRadius': '8px',
    })


def _sparkline(per_month: list[tuple[str, int]], is_dark: bool) -> html.Div:
    """Twelve-month activity, as plain divs — no chart library, no payload."""
    if not per_month:
        return html.Div("No watch history yet.", style={
            'fontSize': '12px', 'color': tokens.TEXT_MUTED, 'padding': '8px 0',
        })

    peak = max(count for _, count in per_month) or 1
    bars = []
    for month, count in per_month:
        height = max(3, int(count / peak * 46))
        bars.append(html.Div([
            html.Div(style={
                'height': f'{height}px', 'backgroundColor': ACCENT_ALT,
                'borderRadius': '2px 2px 0 0', 'width': '100%',
            }),
            html.Div(month[5:], style={
                'fontSize': '9px', 'color': tokens.TEXT_MUTED, 'marginTop': '3px', 'textAlign': 'center',
            }),
        ], title=f"{month}: {count} watched",
            style={'flex': '1', 'display': 'flex', 'flexDirection': 'column',
                   'justifyContent': 'flex-end', 'minWidth': '0'})
        )

    return html.Div(bars, style={
        'display': 'flex', 'gap': '3px', 'alignItems': 'flex-end',
        'height': '68px', 'marginTop': '4px',
    })


def _section(title: str, body: Any, is_dark: bool) -> html.Div:
    return html.Div([
        html.Div(title, style={
            'fontSize': '11px', 'fontWeight': 'bold', 'letterSpacing': '0.5px',
            'textTransform': 'uppercase', 'color': tokens.TEXT_MUTED, 'marginBottom': '4px',
        }),
        body,
    ], style={'marginTop': '14px'})


def _rank_rows(items: list[tuple[str, int]], is_dark: bool) -> Any:
    if not items:
        return html.Div("Nothing yet.", style={'fontSize': '12px', 'color': tokens.TEXT_MUTED})
    peak = max(count for _, count in items) or 1
    rows = []
    for name, count in items:
        rows.append(html.Div([
            html.Div(name, style={
                'flex': '1', 'fontSize': '12px', 'whiteSpace': 'nowrap',
                'overflow': 'hidden', 'textOverflow': 'ellipsis',
            }, title=name),
            html.Div(style={
                'width': f'{int(count / peak * 90)}px', 'height': '6px',
                'backgroundColor': ACCENT, 'borderRadius': '3px', 'margin': '0 8px',
            }),
            html.Div(str(count), style={
                'fontSize': '11px', 'color': tokens.TEXT_MUTED, 'width': '24px', 'textAlign': 'right',
            }),
        ], style={'display': 'flex', 'alignItems': 'center', 'marginBottom': '4px'}))
    return html.Div(rows)


def _breakdown_rows(entries, is_dark: bool) -> Any:
    """Like ``_rank_rows`` but with a share percentage instead of a raw
    count — genre/decade/network numbers mean little on their own (2 titles
    is either everything or nothing depending on library size); the
    percentage is the number worth reading at a glance."""
    if not entries:
        return html.Div("No genre data yet — open a few shows once so it can "
                        "be fetched.", style={'fontSize': '12px', 'color': tokens.TEXT_MUTED})
    peak = max(e.share for e in entries) or 1.0
    rows = []
    for entry in entries:
        rows.append(html.Div([
            html.Div(entry.label, style={
                'flex': '1', 'fontSize': '12px', 'whiteSpace': 'nowrap',
                'overflow': 'hidden', 'textOverflow': 'ellipsis',
            }, title=entry.label),
            html.Div(style={
                'width': f'{int(entry.share / peak * 90)}px', 'height': '6px',
                'backgroundColor': ACCENT_ALT, 'borderRadius': '3px', 'margin': '0 8px',
            }),
            html.Div(f'{round(entry.share * 100)}%', style={
                'fontSize': '11px', 'color': tokens.TEXT_MUTED, 'width': '32px', 'textAlign': 'right',
            }),
        ], style={'display': 'flex', 'alignItems': 'center', 'marginBottom': '4px'}))
    return html.Div(rows)


def _breakdown_section(breakdown, is_dark: bool) -> Any:
    """The genre / decade / network panel: what you actually watch, not just
    how much. Network is omitted entirely when nothing has one (an
    all-movies or all-anime library, say) rather than showing an empty list."""
    if breakdown is None or breakdown.titles_covered == 0:
        return html.Div()

    columns = [("Genres", breakdown.genres), ("Decade", breakdown.decades)]
    if breakdown.networks:
        columns.append(("Network", breakdown.networks))

    blocks = [html.Div([
        html.Div(title, style={'fontSize': '10px', 'fontWeight': 'bold',
                               'color': tokens.TEXT_MUTED, 'marginBottom': '6px',
                               'textTransform': 'uppercase', 'letterSpacing': '0.4px'}),
        _breakdown_rows(entries, is_dark),
    ], style={'flex': '1', 'minWidth': '140px'}) for title, entries in columns]

    section = html.Div(blocks, style={'display': 'flex', 'gap': '18px', 'flexWrap': 'wrap'})

    note = breakdown.coverage_note
    if note:
        section = html.Div([section, html.Div(note, style={
            'fontSize': '10px', 'color': tokens.TEXT_MUTED, 'marginTop': '6px', 'fontStyle': 'italic',
        })])

    return _section("What You Actually Watch", section, is_dark)


def build_stats_body(stats: LibraryStats, is_dark: bool, breakdown=None) -> html.Div:
    """Render the modal contents for a computed :class:`LibraryStats`.

    ``breakdown`` is an optional :class:`~tv_calendar.domain.media_breakdown.MediaBreakdown`
    — omitted, the panel simply doesn't show the genre/decade/network section,
    so a TMDB outage degrades this to exactly what the panel looked like
    before that feature existed.
    """
    text = tokens.TEXT
    muted = tokens.TEXT_MUTED

    headline = html.Div([
        _pill(str(stats.total_watched), "episodes watched", ACCENT, is_dark),
        _pill(
            f"{stats.estimated_hours:g}h",
            "time watched" if stats.runtime_is_measured else "time watched (est.)",
            ACCENT_ALT, is_dark,
        ),
        _pill(str(stats.total_titles), "titles tracked", text, is_dark),
        _pill(str(stats.watched_this_month), "this month", WARN, is_dark),
    ], style={'display': 'flex', 'gap': '8px', 'flexWrap': 'wrap'})

    facts = [
        ("This year", f"{stats.watched_this_year} episodes"),
        ("Last 7 days", f"{stats.watched_last_7_days} episodes"),
        ("Busiest day", f"{stats.busiest_day[0]} ({stats.busiest_day[1]})" if stats.busiest_day else "—"),
        ("Longest streak", f"{stats.longest_streak} days"),
        ("Current streak", f"{stats.current_streak} days"),
        ("Tracking since", stats.first_watch.strftime("%d %b %Y") if stats.first_watch else "—"),
        ("Library", f"{stats.tv_titles} TV · {stats.movie_titles} movies"),
        ("Not started", f"{len(stats.never_watched)} titles"),
    ]
    fact_grid = html.Div([
        html.Div([
            html.Span(label, style={'color': muted, 'fontSize': '12px'}),
            html.Span(value, style={'color': text, 'fontSize': '12px', 'fontWeight': 'bold'}),
        ], style={'display': 'flex', 'justifyContent': 'space-between', 'padding': '3px 0'})
        for label, value in facts
    ], style={'display': 'grid', 'gridTemplateColumns': '1fr 1fr', 'columnGap': '20px'})

    children = [
        headline,
        _section("Last 12 months", _sparkline(stats.per_month, is_dark), is_dark),
        _section("At a glance", fact_grid, is_dark),
        _section("Most watched", _rank_rows(stats.top_shows, is_dark), is_dark),
    ]

    if stats.duplicates:
        warnings = []
        for entry in stats.duplicates:
            names = " / ".join(entry["names"])
            warnings.append(html.Div(
                f"TMDB {entry['tmdb_id']} appears {entry['count']}× — {names}",
                style={'fontSize': '11px', 'color': WARN, 'marginBottom': '3px'},
            ))
        children.append(_section(
            "Possible duplicates",
            html.Div(warnings + [html.Div(
                "These rows render the same episodes twice in the calendar. "
                "Remove one with the ✏️ editor if it was added by mistake.",
                style={'fontSize': '11px', 'color': muted, 'marginTop': '4px'},
            )]),
            is_dark,
        ))

    children.append(_breakdown_section(breakdown, is_dark))

    if stats.runtime_is_measured:
        footnote = (
            f"Time watched uses real TMDB episode runtimes for "
            f"{stats.matched_runtime_shows} show(s); any others fall back to "
            "~42 min/episode or ~115 min/film."
        )
    else:
        footnote = (
            f"Time watched is an estimate ({stats.total_watched} entries × "
            "~42 min per episode / ~115 min per film). Open a show once so its "
            "runtimes are fetched, and this becomes exact."
        )
    children.append(html.Div(
        footnote,
        style={'fontSize': '10px', 'color': muted, 'marginTop': '16px', 'fontStyle': 'italic'},
    ))

    return html.Div(children, style={'color': text})


def get_stats_modal_layout() -> dbc.Modal:
    """The modal shell. Contents are filled in by the callback on open."""
    return dbc.Modal([
        dbc.ModalHeader(
            dbc.ModalTitle("📊 My Stats", style={'fontWeight': 'bold'}),
            close_button=True,
        ),
        dbc.ModalBody(
            dbc.Tabs([
                dbc.Tab(dcc.Loading(html.Div(id="stats-modal-content"), color="#4caf50"),
                        label="📊 Stats", tab_id="stats"),
                # 🩺 List health (ui/health_panel.py, callbacks/health.py)
                dbc.Tab([
                    html.Div(id="health-feedback", className="tvc-hc-feedback"),
                    dcc.Loading(html.Div(id="health-content"), color="#4caf50"),
                ], label="🩺 List health", tab_id="health", id="stats-tab-health"),
            ], id="stats-tabs", active_tab="stats", className="tvc-stats-tabs"),
            style={'padding': '18px'},
        ),
        dbc.ModalFooter(
            dbc.Button("Close", id="close-stats-modal", className="ms-auto",
                       n_clicks=0, color="secondary", size="sm"),
        ),
    ], id="stats-modal", is_open=False, scrollable=True, size="lg")
