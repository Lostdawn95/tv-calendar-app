"""
Library search panel.

Opt-in, like the stats panel: a single 🔎 button opens a modal that searches and
filters the user's own library. Everything renders from disk — no network — so
it is instant and always current.
"""
from __future__ import annotations

from typing import Any

import dash_bootstrap_components as dbc
from dash import dcc, html

from ..domain.library import LibraryEntry
from . import badges
from . import tokens

ACCENT = "#4caf50"
ACCENT_ALT = "#2196f3"
WARN = "#ff9800"


def _badge(text: str, colour: str) -> html.Span:
    return html.Span(text, style={
        'fontSize': '10px', 'fontWeight': 'bold', 'color': '#fff',
        'backgroundColor': colour, 'borderRadius': '4px', 'padding': '1px 6px',
        'marginLeft': '6px',
    })


def build_results(entries: list[LibraryEntry], is_dark: bool, providers=None) -> html.Div:
    """Render the filtered library as compact rows.

    ``providers`` maps TMDB id to streaming providers (see
    :func:`~tv_calendar.api.watch_providers.bulk_watch_providers`). Optional, so
    the renderer stays pure and testable without network access.
    """
    providers = providers or {}
    text = tokens.TEXT
    muted = tokens.TEXT_MUTED
    card_bg = tokens.SURFACE

    if not entries:
        return html.Div("No matches.", style={
            'fontSize': '13px', 'color': muted, 'padding': '16px', 'textAlign': 'center',
        })

    rows = []
    for entry in entries:
        tags = []
        if entry.media_type == "movie":
            tags.append(_badge("Movie", "#9c27b0"))
        if entry.is_anime:
            tags.append(_badge("Anime", "#e91e63"))
        if entry.watched_count == 0:
            tags.append(_badge("Not started", muted if False else tokens.TEXT_MUTED))

        meta_bits = []
        if entry.watched_count:
            meta_bits.append(f"{entry.watched_count} watched")
        if entry.last_watched:
            meta_bits.append(f"last {entry.last_watched.strftime('%d %b %Y')}")
        elif entry.start_date:
            meta_bits.append(f"starts {entry.start_date}")

        title_children: list[Any] = [
            html.Span(entry.name, style={'fontWeight': 'bold', 'fontSize': '13px'})
        ]
        title_children.extend(tags)

        link_children = []
        if entry.tmdb_id:
            url = f"https://www.themoviedb.org/{'movie' if entry.media_type == 'movie' else 'tv'}/{entry.tmdb_id}"
            link_children.append(html.A("TMDB", href=url, target="_blank", style={
                'fontSize': '11px', 'color': ACCENT_ALT, 'textDecoration': 'none',
            }))
        if entry.network_link:
            link_children.append(html.A("Link", href=entry.network_link, target="_blank", style={
                'fontSize': '11px', 'color': ACCENT_ALT, 'textDecoration': 'none', 'marginLeft': '10px',
            }))

        provider_el = badges.provider_badges(providers.get(entry.tmdb_id, ()), muted)

        rows.append(html.Div([
            html.Div(title_children, style={'display': 'flex', 'alignItems': 'center', 'flexWrap': 'wrap'}),
            html.Div(" · ".join(meta_bits), style={'fontSize': '11px', 'color': muted, 'marginTop': '2px'}),
            html.Div([
                html.Div(link_children, style=badges.MARKER_ROW_STYLE) if link_children else html.Div(),
                provider_el,
            ], style={'display': 'flex', 'justifyContent': 'space-between',
                      'alignItems': 'center', 'gap': '10px', 'marginTop': '4px'}),
        ], style={
            'padding': '8px 10px', 'backgroundColor': card_bg, 'borderRadius': '6px',
            'marginBottom': '6px', 'color': text,
        }))

    header = html.Div(
        f"{len(entries)} title{'s' if len(entries) != 1 else ''}",
        style={'fontSize': '11px', 'color': muted, 'marginBottom': '8px'},
    )
    return html.Div([header, *rows])


def get_library_modal_layout() -> dbc.Modal:
    """Modal shell with the search box and filter controls; rows fill in live."""
    control_style = {'fontSize': '13px'}
    return dbc.Modal([
        dbc.ModalHeader(
            dbc.ModalTitle("🔎 My Library", style={'fontWeight': 'bold'}),
            close_button=True,
        ),
        dbc.ModalBody([
            dcc.Input(
                id="library-search-input",
                type="text",
                placeholder="Search your shows and movies…",
                debounce=False,
                style={
                    'width': '100%', 'padding': '9px 12px', 'fontSize': '14px',
                    'borderRadius': '6px', 'border': f'1px solid {tokens.BORDER_STRONG}', 'marginBottom': '10px',
                },
            ),
            html.Div([
                html.Div([
                    html.Label("Type", style={'fontSize': '11px', 'color': tokens.TEXT_MUTED, 'marginRight': '6px'}),
                    dcc.Dropdown(
                        id="library-type-filter",
                        options=[
                            {'label': 'All', 'value': 'all'},
                            {'label': '📺 TV', 'value': 'tv'},
                            {'label': '🎬 Movies', 'value': 'movie'},
                        ],
                        value='all', clearable=False, style=control_style,
                    ),
                ], style={'flex': '1'}),
                html.Div([
                    html.Label("Anime", style={'fontSize': '11px', 'color': tokens.TEXT_MUTED, 'marginRight': '6px'}),
                    dcc.Dropdown(
                        id="library-anime-filter",
                        options=[
                            {'label': 'All', 'value': 'all'},
                            {'label': '🍥 Anime only', 'value': 'anime'},
                            {'label': 'Exclude anime', 'value': 'not_anime'},
                        ],
                        value='all', clearable=False, style=control_style,
                    ),
                ], style={'flex': '1'}),
                html.Div([
                    html.Label("Status", style={'fontSize': '11px', 'color': tokens.TEXT_MUTED, 'marginRight': '6px'}),
                    dcc.Dropdown(
                        id="library-watched-filter",
                        options=[
                            {'label': 'All', 'value': 'all'},
                            {'label': 'Watched', 'value': 'watched'},
                            {'label': 'Not started', 'value': 'unwatched'},
                            {'label': 'In progress', 'value': 'in_progress'},
                        ],
                        value='all', clearable=False, style=control_style,
                    ),
                ], style={'flex': '1'}),
                html.Div([
                    html.Label("Sort", style={'fontSize': '11px', 'color': tokens.TEXT_MUTED, 'marginRight': '6px'}),
                    dcc.Dropdown(
                        id="library-sort",
                        options=[
                            {'label': 'Name', 'value': 'name'},
                            {'label': 'Recently watched', 'value': 'recent'},
                            {'label': 'Most watched', 'value': 'most_watched'},
                        ],
                        value='name', clearable=False, style=control_style,
                    ),
                ], style={'flex': '1'}),
            ], style={'display': 'flex', 'gap': '10px', 'marginBottom': '12px'}),
            dcc.Loading(html.Div(id="library-results"), color="#4caf50"),
        ], style={'padding': '18px'}),
    ], id="library-modal", is_open=False, scrollable=True, size="lg")
