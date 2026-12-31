"""
Upcoming Movies panel rendering.

Cards deliberately mirror the Upcoming TV Shows widget (callbacks/tvshows.py):
poster on the left, ➕ add button top-right, rank bubble bottom-right, a
coloured pill naming the universe the way TV cards name the network, the
"📅 date  ⏳ countdown" line, overview, and a footer row. Same dimensions and
colours, so the two panels read as one family.
"""
from __future__ import annotations

from datetime import date
from typing import Iterable
from urllib.parse import quote_plus

from dash import html

from .. import config
from ..api.franchises import UpcomingMovie
from ..api.trailers import trailer_href
from . import badges, israel, tokens
from .hype import hype_meter

#: Pill colours per universe, in the spirit of tvshows.network_colors.
UNIVERSE_PILL = {
    "marvel": ("MARVEL", "#E62429", "white"),
    "dc": ("DC", "#0476F2", "white"),
    "starwars": ("STAR WARS", "#000000", "#FFE81F"),
    "avatar": ("AVATAR", "#22A7F0", "white"),
    "middleearth": ("MIDDLE-EARTH", "#8B6F2E", "white"),
    "jurassic": ("JURASSIC", "#2E7D32", "white"),
    "action": ("ACTION", "#FF5722", "white"),
    "anticipated": ("BIG RELEASE", "#9C27B0", "white"),
}

#: The "NEW!" badge's gradient, reused for films opening within a month.
SOON_DAYS = 30

_POSTER_STYLE = {'height': '170px', 'width': '102px', 'objectFit': 'cover',
                 'borderRadius': '4px', 'marginRight': '15px', 'flexShrink': '0'}

_ADD_STYLE = {'position': 'absolute', 'top': '8px', 'right': '12px', 'cursor': 'pointer',
              'fontSize': '22px', 'zIndex': 2, 'color': '#4CAF50',
              'transition': 'transform 0.2s ease'}

_RANK_STYLE = {'position': 'absolute', 'bottom': '8px', 'right': '12px',
               'background': 'linear-gradient(135deg, #00C9FF, #92FE9D)', 'color': 'black',
               'borderRadius': '50%', 'width': '28px', 'height': '28px', 'display': 'flex',
               'alignItems': 'center', 'justifyContent': 'center', 'fontSize': '13px',
               'fontWeight': 'bold', 'boxShadow': '0 0 6px rgba(0, 201, 255, 0.5)'}

_PILL_STYLE = {'padding': '2px 8px', 'borderRadius': '12px', 'fontSize': '12px',
               'whiteSpace': 'nowrap'}

_SOON_STYLE = {'background': 'linear-gradient(135deg, #FF6FD8, #3813C2)', 'color': 'white',
               'padding': '2px 8px', 'borderRadius': '12px', 'fontSize': '12px',
               'fontWeight': 'bold', 'whiteSpace': 'nowrap'}


def title_style(colour: str) -> dict:
    """A card title on its own line(s), kept clear of the ➕ in the corner.

    Shared with the Upcoming TV Shows cards.
    """
    return {'fontWeight': 'bold', 'fontSize': '16px', 'lineHeight': '1.3', 'color': colour,
            'textDecoration': 'none', 'paddingRight': '30px', 'overflowWrap': 'anywhere'}


def trailer_button(kind: str, tmdb_id, title: str) -> html.A:
    """▶ Trailer — opens the title's YouTube trailer in a new tab.

    Shared by the Upcoming Movies, Upcoming TV Shows and Home Releases cards.
    """
    return html.A("▶ Trailer", href=trailer_href(kind, tmdb_id, title), target="_blank",
                  title=f"Watch the {title} trailer on YouTube",
                  style={'backgroundColor': '#FF0000', 'color': 'white', 'fontSize': '11px',
                         'fontWeight': 'bold', 'padding': '2px 8px', 'borderRadius': '10px',
                         'textDecoration': 'none', 'whiteSpace': 'nowrap', 'flexShrink': '0'})


#: Card footer: genres on a line of their own, then ▶ Trailer and 🍅 below —
#: on one line the genres were squeezed to a few letters per row.
FOOTER_STYLE = {'marginTop': 'auto', 'display': 'flex', 'alignItems': 'center',
                'flexWrap': 'wrap', 'gap': '4px 8px'}


def footer_genres(genres) -> list:
    if not genres:
        return []
    return [html.Span("🎭 " + ", ".join(genres[:3]),
                      style={'color': '#FF9800', 'fontSize': '13px', 'flex': '1 1 100%'})]


def pill_row(children) -> html.Div:
    """The row under a card title: network/universe pills, NEW!/SOON, ✓ badge."""
    return html.Div(children, style={'display': 'flex', 'flexWrap': 'wrap', 'alignItems': 'center',
                                     'gap': '4px 6px', 'marginTop': '6px'})


def countdown_text(release: date | None, today: date) -> tuple[str, str]:
    """('Releases in 12 days', colour) — the TV card's '⏳ Airs in…' wording."""
    if not release:
        return "Date TBA", "#888888"
    days = (release - today).days
    if days > 1:
        return f"Releases in {days} days", "#4CAF50"
    if days == 1:
        return "Releases tomorrow", "#4CAF50"
    if days == 0:
        return "Out today", "#4CAF50"
    return f"Released {abs(days)} day{'s' if abs(days) > 1 else ''} ago", "#e53935"


def merge_groups(grouped: dict[str, list[UpcomingMovie]]) -> list[tuple[UpcomingMovie, tuple[str, ...]]]:
    """Flatten universe groups into one date-ordered list, one row per film.

    A film found by two selected buttons (e.g. a Marvel film that is also a big
    release) appears once, carrying both universe keys for its pills.
    """
    by_id: dict[int, tuple[UpcomingMovie, list[str]]] = {}
    for key, movies in grouped.items():
        for movie in movies:
            if movie.tmdb_id in by_id:
                keys = by_id[movie.tmdb_id][1]
                if key not in keys:
                    keys.append(key)
            else:
                by_id[movie.tmdb_id] = (movie, [key])
    rows = [(m, tuple(keys)) for m, keys in by_id.values()]
    rows.sort(key=lambda r: (r[0].release_date or date.max, r[0].title.lower()))
    return rows


def _movie_card(idx: int, movie: UpcomingMovie, universes: Iterable[str], today: date,
                is_dark: bool, watchlist) -> html.Div:
    # Theme-adaptive (CSS variables): the same markup serves both themes, so
    # the theme toggle no longer has to re-run this widget's callback.
    bg, text, border, secondary = tokens.SURFACE, tokens.TEXT, tokens.BORDER, tokens.TEXT_MUTED

    countdown, countdown_colour = countdown_text(movie.release_date, today)
    days_until = (movie.release_date - today).days if movie.release_date else None
    is_soon = days_until is not None and 0 <= days_until <= SOON_DAYS

    pills = []
    for key in universes:
        label, pill_bg, pill_fg = UNIVERSE_PILL.get(key, (key.upper(), '#666', 'white'))
        pills.append(html.Span(label, style={**_PILL_STYLE, 'backgroundColor': pill_bg,
                                             'color': pill_fg}))

    poster = (html.Img(src=movie.poster_url, style=_POSTER_STYLE, alt=f"{movie.title} poster")
              if movie.poster_url else
              html.Div("🎬", style={**_POSTER_STYLE, 'display': 'flex', 'alignItems': 'center',
                                    'justifyContent': 'center', 'fontSize': '40px',
                                    'backgroundColor': tokens.SURFACE_3}))

    footer = footer_genres(movie.genres)
    footer.append(trailer_button("movie", movie.tmdb_id, movie.title))
    footer.append(html.A(html.Img(src=config.RottenTomato, style={'height': '18px'}),
                         href=f"https://www.rottentomatoes.com/search?search={quote_plus(movie.title)}",
                         target="_blank", title="Rotten Tomatoes",
                         style={'marginRight': '36px', 'flexShrink': '0'}))

    return html.Div([
        html.Div("➕", id={'type': 'add-show-button', 'index': f"movie|{movie.tmdb_id}|{movie.title}"},
                 n_clicks=0, title="Add to calendar", style=_ADD_STYLE),
        html.Div(str(idx), style=_RANK_STYLE),
        poster,
        html.Div([
            # Title alone on top (clear of the ➕), then one row of pills with
            # the "✓ On your list" badge beside them — not squeezed in front
            # of the title.
            html.A(movie.title, href=f"https://www.themoviedb.org/movie/{movie.tmdb_id}",
                   target="_blank", style=title_style(text)),
            pill_row([*pills, html.Span("SOON", style=_SOON_STYLE) if is_soon else None,
                      badges.tracked_badge(watchlist.find(movie.title, movie.tmdb_id))]),
            html.Div([
                html.Span(f"📅 {movie.release_date.strftime('%b %d, %Y') if movie.release_date else 'Coming Soon'}",
                          style={'color': '#2196F3', 'marginRight': '15px', 'fontSize': '14px',
                                 'whiteSpace': 'nowrap'}),
                html.Span(f"⏳ {countdown}", style={'color': countdown_colour, 'fontSize': '14px',
                                                   'whiteSpace': 'nowrap', 'marginRight': '10px'}),
                # 🇮🇱 Planet's release in Israel, when it has one
                israel.chip_for(movie.title, movie.release_date.year if movie.release_date else None),
            ], style={'margin': '10px 0 4px', 'display': 'flex', 'flexWrap': 'wrap', 'rowGap': '4px',
                      'alignItems': 'center'}),
            html.Div(hype_meter(movie.popularity, "tmdb"), style={'marginBottom': '8px'}),
            html.Div(movie.overview, style={
                'color': secondary, 'fontSize': '14px', 'lineHeight': '1.4', 'marginBottom': '12px',
                'display': '-webkit-box', 'WebkitLineClamp': '4', 'WebkitBoxOrient': 'vertical',
                'overflow': 'hidden'}) if movie.overview else None,
            html.Div(footer, style=FOOTER_STYLE),
        ], style={'flex': 1, 'display': 'flex', 'flexDirection': 'column', 'minWidth': 0}),
    ], style={'padding': '12px', 'marginBottom': '10px', 'backgroundColor': bg, 'color': text,
              'borderRadius': '8px', 'border': f'1px solid {border}', 'display': 'flex',
              'boxShadow': '0 2px 4px rgba(0,0,0,0.1)', 'position': 'relative',
              'overflow': 'visible'})


def build_movie_cards(rows: list[tuple[UpcomingMovie, tuple[str, ...]]], is_dark: bool,
                      watchlist, today: date | None = None, limit: int | None = None) -> html.Div:
    """Numbered TV-style cards, or the TV widget's empty-state message."""
    today = today or date.today()
    if limit:
        rows = rows[:limit]
    if not rows:
        return html.Div("No upcoming movies found", style={
            'color': tokens.TEXT_MUTED, 'textAlign': 'center',
            'padding': '20px', 'fontSize': '14px'})
    return html.Div([_movie_card(i, movie, keys, today, is_dark, watchlist)
                     for i, (movie, keys) in enumerate(rows, 1)])
