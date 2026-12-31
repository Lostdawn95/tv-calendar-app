"""📀 Home Releases panel rendering — the Upcoming Movies card, with the
film's digital and DVD/Blu-ray dates in place of its cinema date."""
from __future__ import annotations

from datetime import date
from urllib.parse import quote_plus

from dash import html

from .. import config
from ..api.home_releases import HomeRelease, home_release_entry_name
from . import badges, israel, tokens
from .hype import hype_meter
from .upcoming_movies import (
    _ADD_STYLE, _PILL_STYLE, _POSTER_STYLE, _RANK_STYLE, _SOON_STYLE, FOOTER_STYLE,
    footer_genres, pill_row, title_style, trailer_button,
)

DIGITAL_PILL = ("💻 DIGITAL", "#1565C0", "white")
PHYSICAL_PILL = ("📀 DVD / BLU-RAY", "#37474F", "white")


def _when(d: date, today: date) -> tuple[str, str]:
    days = (d - today).days
    if days > 1:
        return f"in {days} days", "#4CAF50"
    if days == 1:
        return "tomorrow", "#4CAF50"
    if days == 0:
        return "today", "#4CAF50"
    return f"{-days} day{'s' if days < -1 else ''} ago", "#9E9E9E"


def _date_line(icon: str, label: str, d: date | None, note: str, secondary: str):
    """One compact line per release: '💻 Oct 13, 2026  Netflix'."""
    if not d:
        return None
    return html.Div([
        html.Span(f"{icon} {d.strftime('%b %d, %Y')}", style={'color': '#2196F3', 'whiteSpace': 'nowrap'}),
        html.Span(f"  {note}", style={'color': secondary, 'fontSize': '12px'}) if note else None,
    ], title=label, style={'fontSize': '14px', 'lineHeight': '1.5'})


def _countdown_line(matched: date, today: date):
    rel, colour = _when(matched, today)
    text = f"⏳ Came out {rel}" if matched < today else f"⏳ {rel[0].upper()}{rel[1:]}"
    return html.Div(text, style={'color': colour, 'fontSize': '14px', 'whiteSpace': 'nowrap'})


def _card(idx: int, movie: HomeRelease, matched: date, today: date, is_dark: bool, watchlist):
    # Theme-adaptive (CSS variables), so a theme switch needs no re-render.
    bg, text, border, secondary = tokens.SURFACE, tokens.TEXT, tokens.BORDER, tokens.TEXT_MUTED

    pills = []
    for present, (label, pill_bg, pill_fg) in ((movie.digital, DIGITAL_PILL), (movie.physical, PHYSICAL_PILL)):
        if present:
            pills.append(html.Span(label, style={**_PILL_STYLE, 'backgroundColor': pill_bg, 'color': pill_fg}))
    if 0 <= (matched - today).days <= 7:
        pills.append(html.Span("THIS WEEK", style=_SOON_STYLE))
    elif matched < today:
        pills.append(html.Span("OUT NOW", style={**_SOON_STYLE, 'background': '#2E7D32'}))
    pills.append(badges.tracked_badge(watchlist.find(home_release_entry_name(movie.title))))

    poster = (html.Img(src=movie.poster_url, style=_POSTER_STYLE, alt=f"{movie.title} poster")
              if movie.poster_url else
              html.Div("📀", style={**_POSTER_STYLE, 'display': 'flex', 'alignItems': 'center',
                                    'justifyContent': 'center', 'fontSize': '40px',
                                    'backgroundColor': tokens.SURFACE_3}))

    footer = footer_genres(movie.genres)
    footer.append(trailer_button("movie", movie.tmdb_id, movie.title))
    footer.append(html.A(html.Img(src=config.RottenTomato, style={'height': '18px'}),
                         href=f"https://www.rottentomatoes.com/search?search={quote_plus(movie.title)}",
                         target="_blank", title="Rotten Tomatoes",
                         style={'marginRight': '36px', 'flexShrink': '0'}))

    return html.Div([
        # The date rides in the id, so ➕ adds exactly the date this card shows.
        html.Div("➕", id={'type': 'add-show-button',
                          'index': f"home|{movie.tmdb_id}@{matched.isoformat()}|{movie.title}"},
                 n_clicks=0, title=f"Add the {matched.strftime('%b %d')} home release to the calendar",
                 style=_ADD_STYLE),
        html.Div(str(idx), style=_RANK_STYLE),
        poster,
        html.Div([
            html.A(movie.title, href=f"https://www.themoviedb.org/movie/{movie.tmdb_id}",
                   target="_blank", style=title_style(text)),
            pill_row(pills),
            html.Div([
                _date_line("💻", "Digital release", movie.digital, movie.digital_note, secondary),
                _date_line("📀", "DVD / Blu-ray release", movie.physical, movie.physical_note, secondary),
                _date_line("🎬", "In cinemas", movie.theatrical, "", secondary),
                # 🇮🇱 still (or soon) at Planet
                html.Div(israel.chip_for(movie.title, movie.theatrical.year if movie.theatrical else None),
                         style={'margin': '2px 0'}) if movie.title else None,
                _countdown_line(matched, today),
                hype_meter(movie.popularity, "tmdb"),
            ], style={'margin': '8px 0'}),
            html.Div(movie.overview, style={
                'color': secondary, 'fontSize': '14px', 'lineHeight': '1.4', 'marginBottom': '12px',
                'display': '-webkit-box', 'WebkitLineClamp': '3', 'WebkitBoxOrient': 'vertical',
                'overflow': 'hidden'}) if movie.overview else None,
            html.Div(footer, style=FOOTER_STYLE),
        ], style={'flex': 1, 'display': 'flex', 'flexDirection': 'column', 'minWidth': 0}),
    ], style={'padding': '12px', 'marginBottom': '10px', 'backgroundColor': bg, 'color': text,
              'borderRadius': '8px', 'border': f'1px solid {border}', 'display': 'flex',
              'boxShadow': '0 2px 4px rgba(0,0,0,0.1)', 'position': 'relative',
              'overflow': 'visible'})


def build_home_release_cards(rows: list[tuple[HomeRelease, date]], is_dark: bool, watchlist,
                             today: date | None = None, limit: int | None = None) -> html.Div:
    today = today or date.today()
    if limit:
        rows = rows[:limit]
    if not rows:
        return html.Div("No home releases match these buttons", style={
            'color': tokens.TEXT_MUTED, 'textAlign': 'center',
            'padding': '20px', 'fontSize': '14px'})
    return html.Div([_card(i, movie, matched, today, is_dark, watchlist)
                     for i, (movie, matched) in enumerate(rows, 1)])
