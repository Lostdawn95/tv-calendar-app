"""
Diagnostics panel.

Opt-in ⚙️ button opening a modal: service health, cache effectiveness, IMDb
index and workbook status. The live API probes run only when the modal opens,
and a "Re-run checks" button repeats them on demand.
"""
from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from ..domain.diagnostics import Diagnostics
from . import tokens

OK_COLOUR = "#4caf50"
BAD_COLOUR = "#f44336"
MUTED = tokens.TEXT_MUTED


def _dot(ok: bool) -> html.Span:
    return html.Span("●", style={
        'color': OK_COLOUR if ok else BAD_COLOUR, 'fontSize': '14px', 'marginRight': '8px',
    })


def _section(title: str, body, is_dark: bool):
    return html.Div([
        html.Div(title, style={
            'fontSize': '11px', 'fontWeight': 'bold', 'letterSpacing': '0.5px',
            'textTransform': 'uppercase', 'color': MUTED, 'marginBottom': '6px',
        }),
        body,
    ], style={'marginTop': '16px'})


def build_diagnostics_body(diag: Diagnostics, is_dark: bool) -> html.Div:
    text = tokens.TEXT
    muted = tokens.TEXT_MUTED

    services = html.Div([
        html.Div([
            _dot(check.ok),
            html.Span(check.name, style={'fontWeight': 'bold', 'fontSize': '13px', 'width': '80px'}),
            html.Span(check.detail, style={'fontSize': '12px', 'color': muted}),
        ], style={'display': 'flex', 'alignItems': 'center', 'padding': '4px 0'})
        for check in diag.services
    ]) if diag.services else html.Div("Service checks skipped.", style={'fontSize': '12px', 'color': muted})

    cache_summary = html.Div([
        html.Span(f"{diag.cache_hit_rate:.0f}% hit rate", style={
            'fontWeight': 'bold', 'color': OK_COLOUR if diag.cache_hit_rate >= 50 else MUTED,
        }),
        html.Span(f"  ({diag.cache_hits} hits / {diag.cache_misses} misses)", style={'color': muted}),
    ], style={'fontSize': '13px', 'marginBottom': '6px'})

    cache_rows = []
    for row in diag.cache_rows[:12]:
        hits, misses = row.get("hits", 0), row.get("misses", 0)
        total = hits + misses
        if total == 0:
            continue
        short = row.get("name", "").split(".")[-1]
        cache_rows.append(html.Div([
            html.Span(short, style={
                'flex': '1', 'fontSize': '11px', 'whiteSpace': 'nowrap',
                'overflow': 'hidden', 'textOverflow': 'ellipsis',
            }, title=row.get("name", "")),
            html.Span(f"{hits}/{total}", style={'fontSize': '11px', 'color': muted, 'marginLeft': '8px'}),
            html.Span(f"{row.get('entries', 0)} cached", style={
                'fontSize': '10px', 'color': muted, 'marginLeft': '8px', 'width': '70px', 'textAlign': 'right',
            }),
        ], style={'display': 'flex', 'alignItems': 'center', 'padding': '2px 0'}))

    status = html.Div([
        html.Div([
            _dot(diag.imdb_index_present),
            html.Span("IMDb index", style={'fontWeight': 'bold', 'fontSize': '13px', 'width': '100px'}),
            html.Span(diag.imdb_index_detail, style={'fontSize': '12px', 'color': muted}),
        ], style={'display': 'flex', 'alignItems': 'center', 'padding': '4px 0'}),
        html.Div([
            _dot(diag.workbook_present),
            html.Span("Workbook", style={'fontWeight': 'bold', 'fontSize': '13px', 'width': '100px'}),
            html.Span(diag.workbook_detail, style={'fontSize': '12px', 'color': muted}),
        ], style={'display': 'flex', 'alignItems': 'center', 'padding': '4px 0'}),
    ])

    return html.Div([
        _section("Service health", services, is_dark),
        _section("Cache", html.Div([cache_summary, html.Div(cache_rows)]), is_dark),
        _section("Status", status, is_dark),
        html.Div(f"Snapshot at {diag.generated_at}", style={
            'fontSize': '10px', 'color': muted, 'marginTop': '16px', 'fontStyle': 'italic',
        }),
    ], style={'color': text, 'backgroundColor': 'transparent'})


def get_diagnostics_modal_layout() -> dbc.Modal:
    return dbc.Modal([
        dbc.ModalHeader(
            dbc.ModalTitle("⚙️ Diagnostics", style={'fontWeight': 'bold'}),
            close_button=True,
        ),
        dbc.ModalBody(
            dcc.Loading(html.Div(id="diagnostics-content"), color="#4caf50"),
            style={'padding': '18px'},
        ),
        dbc.ModalFooter([
            dbc.Button("Re-run checks", id="rerun-diagnostics", n_clicks=0,
                       color="primary", size="sm"),
            dbc.Button("Close", id="close-diagnostics-modal", className="ms-auto",
                       n_clicks=0, color="secondary", size="sm"),
        ]),
    ], id="diagnostics-modal", is_open=False, scrollable=True, size="lg")
