from __future__ import annotations

"""Checklist/dropdown option sets — carved verbatim from ``options.py``."""


from .. import config
from . import theme as style

from dash import html

UPCOMING_MEDIA_FILTER_OPTIONS = [
    {'label': '📺 TV Shows', 'value': 'tv'},
    {'label': '🎬 Movies', 'value': 'movie'},
    {'label': '🎮 Games', 'value': 'game'},
    {'label': '📡 Ongoing', 'value': 'include_ongoing'}
]

MEDIA_TYPE_OPTIONS = [
    {'label': '📺 TV Shows', 'value': 'tv'},
    {'label': '🎬 Movies', 'value': 'movie'},
    {'label': '🍥 Anime', 'value': 'anime'},
    {'label': '🎮 Games', 'value': 'game'}
]

UPCOMING_LINK_FILTER_OPTIONS = [
    {'label': '🌐 TMDB', 'value': 'include_tmdb'},
    {'label': '🍅 Rotten Tomatoes', 'value': 'include_rt'},
    {'label': '🍥 MyAnimeList', 'value': 'include_mal'}
]


THEME_TOGGLE_OPTIONS = [
    {'label': '', 'value': 'dark'}
]


BOX_OFFICE_FILTER_OPTIONS = [
    {'label': html.Div([html.Img(src=config.MarvelImage, id='marvel-icon-box-office', style={**style.MARVEL_FILTER_ICON_STYLE, 'filter': 'grayscale(100%) opacity(0.5)'})]), 'value': 'marvel'},
    {'label': html.Div([html.Img(src=config.DCUImage, id='dc-icon-box-office', style={**style.DC_FILTER_ICON_STYLE, 'filter': 'grayscale(100%) opacity(0.5)'})]), 'value': 'dc'},
    {'label': html.Div([html.Img(src=config.StarWarsImage, id='starwars-icon-box-office', style={**style.STAR_WARS_FILTER_ICON_STYLE, 'filter': 'grayscale(100%) opacity(0.5)'})]), 'value': 'starwars'},
    {'label': html.Div([html.Img(src=config.AvPImage, id='avp-icon-box-office', style={**style.AVP_FILTER_ICON_STYLE, 'filter': 'grayscale(100%) opacity(0.5)'})]), 'value': 'avp'},
    {'label': html.Div([html.Img(src=config.JurassicImage, id='jurassic-icon-box-office', style={**style.JURASSIC_FILTER_ICON_STYLE, 'filter': 'grayscale(100%) opacity(0.5)'})]), 'value': 'jurassic'},
    {'label': html.Div([html.Img(src=config.MiddleEarthImage, id='middleearth-icon-box-office', style={**style.MIDDLE_EARTH_FILTER_ICON_STYLE, 'filter': 'grayscale(100%) opacity(0.5)'})]), 'value': 'middleearth'}
]

#: Upcoming Movies buttons, laid out like the TV widget's network grid. Every
#: tile's id is ``<value>-icon-genre`` (see callbacks/panels.GENRE_ICONS) — the
#: old list mixed id schemes and named tiles that didn't exist, which made Dash
#: abort every click on this panel.
_GREY = {'filter': 'grayscale(100%) opacity(0.5)', 'cursor': 'pointer',
         'transition': 'filter 0.3s ease'}
_PILL = {'fontSize': '12px', 'fontWeight': 'bold', 'padding': '3px 9px',
         'borderRadius': '12px', 'border': '1px solid #bbb', 'whiteSpace': 'nowrap',
         'lineHeight': '18px', **_GREY}


def _logo_tile(key, image, icon_style, title):
    return {'label': html.Img(src=image, id=f'{key}-icon-genre', title=title,
                              style={**icon_style, **_GREY}),
            'value': key}


def _text_tile(key, text, title, colour):
    return {'label': html.Div(text, id=f'{key}-icon-genre', title=title,
                              style={**_PILL, 'color': colour, 'borderColor': colour}),
            'value': key}


GENRE_FILTER_OPTIONS = [
    # AA/AAA: upcoming films from the major and mini-major studios.
    _text_tile('anticipated', '🔥 Big releases', 'Upcoming AA/AAA studio releases', '#9c27b0'),
    _logo_tile('marvel', config.MarvelImage, style.MARVEL_FILTER_ICON_STYLE, 'Marvel'),
    _logo_tile('dc', config.DCUImage, style.DC_FILTER_ICON_STYLE, 'DC'),
    _logo_tile('starwars', config.StarWarsImage, style.STAR_WARS_FILTER_ICON_STYLE, 'Star Wars'),
    _logo_tile('middleearth', config.MiddleEarthImage, style.MIDDLE_EARTH_FILTER_ICON_STYLE, 'Middle-earth'),
    _logo_tile('jurassic', config.JurassicImage, style.JURASSIC_FILTER_ICON_STYLE, 'Jurassic'),
    # Big non-comic franchises (Fast & Furious, Mission: Impossible, Dune, ...)
    _text_tile('action', '💥 Action', 'Big action franchises', '#ff5722'),
]


def _home_tile(key, text, title, colour):
    return {'label': html.Div(text, id=f'{key}-icon-home', title=title,
                              style={**_PILL, 'color': colour, 'borderColor': colour}),
            'value': key}


#: 📀 Home Releases buttons: 📅/🆕 pick the period (one must be lit); 💻/📀
#: narrow it to a format (none lit = both).
#: Ids are ``<value>-icon-home`` (see callbacks/panels.HOME_ICONS).
HOME_FILTER_OPTIONS = [
    _home_tile('upcoming', '📅 Coming soon', 'Digital / DVD releases still to come', '#1976d2'),
    _home_tile('recent', '🆕 Just out', 'Released on digital / DVD in the last 30 days', '#2e7d32'),
    _home_tile('digital', '💻 Digital', 'Only digital purchase / rental / streaming '
               '(leave both formats off to see both)', '#1565c0'),
    _home_tile('physical', '📀 DVD / Blu-ray', 'Only DVD, Blu-ray and 4K discs '
               '(leave both formats off to see both)', '#37474f'),
]


tvshow_options = [
{
        'label': html.Img(
            src=getattr(config, f"{name}Image"),
            id=f"network-icon-{name.lower()}",
            style={
                **getattr(config, f"{name}StyleIcon"),
                'filter': 'grayscale(100%) opacity(0.5)',  # Greyed out by default
                'cursor': 'pointer',
                'transition': 'filter 0.3s ease'
            }
        ),
        'value': name.lower()
    }
    for name in config.networks
]

# Second row, same pattern, own id namespace (studio-icon-*) so it never
# collides with the network row above it.
anime_studio_options = [
    {
        'label': html.Img(
            src=getattr(config, f"{name}Image"),
            id=f"studio-icon-{name.lower()}",
            style={
                **getattr(config, f"{name}StyleIcon"),
                'filter': 'grayscale(100%) opacity(0.5)',
                'cursor': 'pointer',
                'transition': 'filter 0.3s ease'
            }
        ),
        'value': name.lower()
    }
    for name in config.anime_studios
]
