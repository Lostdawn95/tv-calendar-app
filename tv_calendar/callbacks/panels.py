"""Collapse toggles, theme switching, filter-icon greying and the dynamic
widget-height solver. Pure UI state; no network access.

PERF — THESE NOW RUN IN THE BROWSER
-----------------------------------
Every callback here only reshuffles styles/flags that are already on the
page, yet each one used to be a server round trip: click a card header ->
POST -> Python flips a bool -> response -> THEN a second round trip for the
height solver that listens to it. ~13 of them also fired on every page load,
competing for the browser's ~6 connections with the real data callbacks, so
a month click during start-up queued behind them.

They are now Dash *clientside* callbacks: the same logic as JavaScript, run
instantly in the browser with no request at all. Inputs, outputs, states and
prevent_initial_call flags are exactly the ones the Python callbacks had.

The original Python bodies are kept below, unchanged, as ``py_*`` reference
functions. They are not wired to anything at runtime; tests/test_clientside
_parity.py runs every JS twin (via Node, when installed) against its Python
reference over a matrix of inputs and requires identical output, so the two
cannot silently drift. If you change behaviour here, change BOTH.
"""
from __future__ import annotations

import json

import dash
from dash import Dash, Input, Output, State

from .. import config
from ..infra.logging_setup import get_logger
from ..ui import theme as style

log = get_logger(__name__)

#: The collapsible sidebar cards: (Python reference name, toggle button id,
#: dbc.Collapse id). Order matches the original registration order.
COLLAPSE_TOGGLES = (
    ("toggle_movie_box_office", "toggle-movie-box-office", "collapse-movie-box-office"),
    ("toggle_countdown", "toggle-countdown", "collapse-countdown"),
    ("toggle_mcu_phases", "toggle-mcu-phases", "collapse-mcu-phases"),
    ("toggle_search", "toggle-search", "collapse-search"),
    ("toggle_episodes", "toggle-episodes", "collapse-episodes"),
    ("toggle_upcoming", "toggle-upcoming", "collapse-upcoming"),
    ("toggle_genre_filter", "toggle-genre-filter", "collapse-genre-filter"),
    ("toggle_tvshows", "toggle-tvshows", "collapse-tvshows"),
    ("toggle_home_releases", "toggle-home-releases", "collapse-home-releases"),
    ("toggle_steam_wishlist", "toggle-steam-wishlist", "collapse-steam-wishlist"),
    ("toggle_updates", "toggle-updates", "collapse-updates"),
    ("toggle_planner", "toggle-planner", "collapse-planner"),
    ("toggle_filler", "toggle-filler", "collapse-filler"),
    ("toggle_downloads", "toggle-downloads", "collapse-downloads"),
    ("toggle_deals", "toggle-deals", "collapse-deals"),
)

BOX_OFFICE_ICONS = ("marvel", "dc", "starwars", "avp", "jurassic", "middleearth")
#: Must match ui/options.GENRE_FILTER_OPTIONS exactly: a listed id missing from
#: the layout makes Dash abort the whole click (it did — jurassic/avp/avatar
#: were listed but never rendered, so the Upcoming Movies panel never loaded).
GENRE_ICONS = ("anticipated", "marvel", "dc", "starwars", "middleearth", "jurassic", "action")
_GENRE_ICON_IDS = [f"{n}-icon-genre" for n in GENRE_ICONS]
#: Must match ui/options.HOME_FILTER_OPTIONS (ids are ``<value>-icon-home``).
HOME_ICONS = ("upcoming", "recent", "digital", "physical")
_HOME_ICON_IDS = [f"{n}-icon-home" for n in HOME_ICONS]

#: JS source of every clientside callback, by reference name (used by the
#: parity test; also handy when debugging in the browser console).
CLIENTSIDE_JS: dict[str, str] = {}


# ===========================================================================
# Python reference implementations (verbatim logic of the old callbacks)
# ===========================================================================
def py_toggle_right_header(n_clicks, collapsed):
    if n_clicks is None:
        raise dash.exceptions.PreventUpdate
    collapsed = not collapsed
    panel_style = {
        **style.HEADER_ROW_STYLE
    }
    if collapsed:
        panel_style["display"] = "none"
        panel_style["marginBottom"] = "0"
    else:
        panel_style["display"] = "block"
        panel_style["marginBottom"] = "10px"
    return panel_style, collapsed


def py_toggle_collapse(n, is_open):
    """The body shared by all eight card toggles."""
    if n:
        return not is_open
    return is_open


def py_update_theme(theme_value):
    return config.dark_theme if 'dark' in theme_value else config.light_theme


def py_update_network_icon_styles(selected_filters, *current_styles):
    output_styles = []
    for idx, name in enumerate(config.networks):
        current_style = current_styles[idx] or getattr(config, f"{name}StyleIcon").copy()
        is_selected = name.lower() in selected_filters
        if is_selected:
            current_style['filter'] = 'none'  # Full color
            current_style['opacity'] = '1'
        else:
            current_style['filter'] = 'grayscale(50%) opacity(0.65)'  # Greyed out
            current_style['opacity'] = '0.65'
        output_styles.append(current_style)
    return output_styles


def py_update_studio_icon_styles(selected_filters, *current_styles):
    output_styles = []
    for idx, name in enumerate(config.anime_studios):
        current_style = current_styles[idx] or getattr(config, f"{name}StyleIcon").copy()
        is_selected = name.lower() in (selected_filters or [])
        if is_selected:
            current_style['filter'] = 'none'
            current_style['opacity'] = '1'
        else:
            current_style['filter'] = 'grayscale(50%) opacity(0.65)'
            current_style['opacity'] = '0.65'
        output_styles.append(current_style)
    return output_styles


def _py_grey_icons(keys, selected, styles):
    out = []
    for key, icon_style in zip(keys, styles):
        icon_style['filter'] = 'none' if key in selected else 'grayscale(100%) opacity(0.5)'
        out.append(icon_style)
    return tuple(out)


def py_update_box_office_icons(selected, *styles):
    return _py_grey_icons(BOX_OFFICE_ICONS, selected, styles)


def py_update_genre_icons(selected, *styles):
    return _py_grey_icons(GENRE_ICONS, selected, styles)


def py_update_home_icons(selected, *styles):
    return _py_grey_icons(HOME_ICONS, selected, styles)


def py_dynamic_widget_heights(is_search_open, is_episodes_open, is_upcoming_open,
                              is_genre_open, is_movie_box_office_open, is_tvshows_open,
                              is_home_open, theme_value):
    open_states = {
        'Search': is_search_open,
        'Episodes': is_episodes_open,
        'Upcoming': is_upcoming_open,
        'Genre': is_genre_open,
        'MovieBoxOffice': is_movie_box_office_open,
        'UpcomingTVShows': is_tvshows_open,
        'HomeReleases': is_home_open,
    }

    open_count = sum(open_states.values())
    is_dark = 'dark' in theme_value

    total_panel_vh = 95
    header_vh_each = 3   # compact headers (~29px); was 4 for the old ~44px ones
    total_header_vh = header_vh_each * len(open_states)
    available_body_vh = total_panel_vh - total_header_vh

    widget_overheads = {
        'Search': 7,
        'Episodes': 4,
        'Upcoming': 3,
        'Genre': 7,          # search row + logo grid, like the TV widget
        'MovieBoxOffice': 3,
        'UpcomingTVShows': 8,
        'HomeReleases': 7,   # search row + one row of buttons, like Genre
    }

    total_overhead_vh = sum(widget_overheads[name] for name, open_ in open_states.items() if open_)
    remaining_vh = max(10, available_body_vh - total_overhead_vh)
    per_widget_vh = max(5, (remaining_vh / open_count) - 5) if open_count > 0 else 0

    def widget_style():
        return {
            'height': f"{per_widget_vh}vh" if open_count > 0 else 'auto',
            'overflowY': 'auto',
            'overflowX': 'hidden',
            'borderRadius': '5px',
            'border': f'1px solid {config.COLOR_BORDER_DARK if is_dark else config.COLOR_BORDER_LIGHT}',
            'padding': '10px',
            'backgroundColor': config.COLOR_DARK_PANEL if is_dark else config.COLOR_LIGHT_BG,
            'color': config.COLOR_TEXT_DARK if is_dark else config.COLOR_TEXT_LIGHT,
            'scrollbarWidth': 'none',
            '-ms-overflow-style': 'none',
            'WebkitOverflowScrolling': 'touch',
            '&::-webkit-scrollbar': {'display': 'none'}
        }

    left_panel_style = {
        'width': config.left_panel_width,
        'height': '95vh',
        'display': 'flex',
        'flexDirection': 'column',
        'gap': '1px',
        'overflow': 'hidden',
        'overflowY': 'auto',
        'scrollbarWidth': 'none',
        '-ms-overflow-style': 'none',
        'WebkitOverflowScrolling': 'touch',
        '::webkit-scrollbar': {'display': 'none'}
    }

    base_collapsed = {'display': 'none'}
    base_expanded = {'flex': '1', 'overflow': 'hidden'}

    widget_styles = [
        widget_style() if is_search_open else {},
        widget_style() if is_episodes_open else {},
        widget_style() if is_upcoming_open else {},
        widget_style() if is_genre_open else {},
        # Apply 10px height reduction only to MovieBoxOffice when open
        {**widget_style(), 'height': f"calc({per_widget_vh}vh - 15px)"} if is_movie_box_office_open else {},
        widget_style() if is_tvshows_open else {},
        widget_style() if is_home_open else {},
    ]

    collapse_states = [
        base_expanded if is_search_open else base_collapsed,
        base_expanded if is_episodes_open else base_collapsed,
        base_expanded if is_upcoming_open else base_collapsed,
        base_expanded if is_genre_open else base_collapsed,
        base_expanded if is_movie_box_office_open else base_collapsed,
        base_expanded if is_tvshows_open else base_collapsed,
        base_expanded if is_home_open else base_collapsed,
    ]

    return widget_styles + collapse_states + [left_panel_style]


# ===========================================================================
# JavaScript twins
# ===========================================================================
#: Shared helpers. Python semantics the JS must reproduce exactly:
#:  * ``x or default`` treats an EMPTY dict as falsy (JS objects never are);
#:  * ``'k' in None`` raises -> the callback errors -> nothing updates, which
#:    the JS expresses as PreventUpdate;
#:  * a Python float prints as "26.0" where JS prints "26".
_JS_HELPERS = r"""
var dc = window.dash_clientside;
function pyTruthy(v) {
    if (v === null || v === undefined || v === false || v === 0 || v === '') return false;
    if (Array.isArray(v)) return v.length > 0;
    if (typeof v === 'object') return Object.keys(v).length > 0;
    return true;
}
function pyIn(item, container) {
    if (container === null || container === undefined) throw dc.PreventUpdate;
    if (typeof container === 'string') return container.indexOf(item) !== -1;
    return Array.prototype.indexOf.call(container, item) !== -1;
}
function pyFloatStr(x) {
    return Number.isInteger(x) ? x.toFixed(1) : String(x);
}
function copyObj(o) { return Object.assign({}, o); }
"""


def _js(body: str) -> str:
    """Wrap a function body with the shared helpers into one JS function."""
    return "function() {\n" + _JS_HELPERS + body + "\n}"


def _js_toggle_right_header() -> str:
    return _js(f"""
    var n = arguments[0], collapsed = arguments[1];
    if (n === null || n === undefined) throw dc.PreventUpdate;
    collapsed = !pyTruthy(collapsed);
    var s = copyObj({json.dumps(style.HEADER_ROW_STYLE)});
    if (collapsed) {{ s.display = 'none'; s.marginBottom = '0'; }}
    else {{ s.display = 'block'; s.marginBottom = '10px'; }}
    return [s, collapsed];
    """)


def _js_toggle_collapse() -> str:
    return _js("""
    var n = arguments[0], isOpen = arguments[1];
    if (pyTruthy(n)) return !pyTruthy(isOpen);
    return isOpen;
    """)


def _js_update_theme() -> str:
    return _js(f"""
    var v = arguments[0];
    return pyIn('dark', v) ? copyObj({json.dumps(config.dark_theme)})
                           : copyObj({json.dumps(config.light_theme)});
    """)


def _js_icon_styles(names, defaults, null_selection_is_empty: bool) -> str:
    sel_expr = "(pyTruthy(arguments[0]) ? arguments[0] : [])" if null_selection_is_empty else "arguments[0]"
    return _js(f"""
    var sel = {sel_expr};
    var names = {json.dumps([n.lower() for n in names])};
    var defaults = {json.dumps(defaults)};
    var out = [];
    for (var i = 0; i < names.length; i++) {{
        var cur = arguments[i + 1];
        var s = copyObj(pyTruthy(cur) ? cur : defaults[i]);
        if (pyIn(names[i], sel)) {{ s.filter = 'none'; s.opacity = '1'; }}
        else {{ s.filter = 'grayscale(50%) opacity(0.65)'; s.opacity = '0.65'; }}
        out.push(s);
    }}
    return out;
    """)


def _js_grey_icons(keys) -> str:
    return _js(f"""
    var sel = arguments[0];
    var keys = {json.dumps(list(keys))};
    var out = [];
    for (var i = 0; i < keys.length; i++) {{
        var cur = arguments[i + 1];
        if (cur === null || cur === undefined || typeof cur !== 'object') throw dc.PreventUpdate;
        var s = copyObj(cur);
        s.filter = pyIn(keys[i], sel) ? 'none' : 'grayscale(100%) opacity(0.5)';
        out.push(s);
    }}
    return out;
    """)


def _js_dynamic_widget_heights() -> str:
    c = config
    return _js(f"""
    var open = Array.prototype.slice.call(arguments, 0, 7);
    var themeValue = arguments[7];
    var openCount = 0;
    for (var i = 0; i < open.length; i++) {{
        if (open[i] === null || open[i] === undefined) throw dc.PreventUpdate;  // sum() would raise
        openCount += open[i] ? 1 : 0;
    }}
    var isDark = pyIn('dark', themeValue);
    var available = 95 - 3 * 7;
    var overheads = [7, 4, 3, 7, 3, 8, 7];  // Search, Episodes, Upcoming, Genre, MovieBoxOffice, UpcomingTVShows, HomeReleases
    var totalOverhead = 0;
    for (var j = 0; j < open.length; j++) {{ if (pyTruthy(open[j])) totalOverhead += overheads[j]; }}
    var remaining = Math.max(10, available - totalOverhead);
    var per = '0';
    if (openCount > 0) {{
        var x = remaining / openCount - 5;
        per = (x > 5) ? pyFloatStr(x) : '5';   // Python max(5, x) keeps the int 5 on ties
    }}
    function widgetStyle() {{
        return {{
            height: openCount > 0 ? per + 'vh' : 'auto',
            overflowY: 'auto',
            overflowX: 'hidden',
            borderRadius: '5px',
            border: '1px solid ' + (isDark ? {json.dumps(c.COLOR_BORDER_DARK)} : {json.dumps(c.COLOR_BORDER_LIGHT)}),
            padding: '10px',
            backgroundColor: isDark ? {json.dumps(c.COLOR_DARK_PANEL)} : {json.dumps(c.COLOR_LIGHT_BG)},
            color: isDark ? {json.dumps(c.COLOR_TEXT_DARK)} : {json.dumps(c.COLOR_TEXT_LIGHT)},
            scrollbarWidth: 'none',
            '-ms-overflow-style': 'none',
            WebkitOverflowScrolling: 'touch',
            '&::-webkit-scrollbar': {{display: 'none'}}
        }};
    }}
    var leftPanel = {{
        width: {json.dumps(c.left_panel_width)},
        height: '95vh',
        display: 'flex',
        flexDirection: 'column',
        gap: '1px',
        overflow: 'hidden',
        overflowY: 'auto',
        scrollbarWidth: 'none',
        '-ms-overflow-style': 'none',
        WebkitOverflowScrolling: 'touch',
        '::webkit-scrollbar': {{display: 'none'}}
    }};
    var widgets = [];
    for (var k = 0; k < 7; k++) {{
        if (!pyTruthy(open[k])) {{ widgets.push({{}}); continue; }}
        var w = widgetStyle();
        if (k === 4) w.height = 'calc(' + per + 'vh - 15px)';  // MovieBoxOffice
        widgets.push(w);
    }}
    var collapses = open.map(function (o) {{
        return pyTruthy(o) ? {{flex: '1', overflow: 'hidden'}} : {{display: 'none'}};
    }});
    return widgets.concat(collapses).concat([leftPanel]);
    """)


def _clientside(app: Dash, name: str, js: str, *args, **kwargs) -> None:
    CLIENTSIDE_JS[name] = js
    app.clientside_callback(js, *args, **kwargs)


def register(app: Dash) -> None:
    """Attach this module's callbacks to ``app`` (all clientside)."""
    _clientside(
        app, "toggle_right_header", _js_toggle_right_header(),
        [Output("right-header-panel", "style"),
         Output("right-header-collapsed", "data")],
        [Input("collapse-right-header-btn", "n_clicks")],
        [State("right-header-collapsed", "data")],
        prevent_initial_call=True,
    )

    toggle_js = _js_toggle_collapse()
    for name, button_id, collapse_id in COLLAPSE_TOGGLES:
        _clientside(
            app, name, toggle_js,
            Output(collapse_id, "is_open"),
            [Input(button_id, "n_clicks")],
            [State(collapse_id, "is_open")],
        )

    _clientside(
        app, "update_theme", _js_update_theme(),
        Output('themed-content', 'style'),
        Input('theme-toggle', 'value'),
    )

    _clientside(
        app, "update_network_icon_styles",
        _js_icon_styles(config.networks,
                        [getattr(config, f"{n}StyleIcon") for n in config.networks],
                        null_selection_is_empty=False),
        [Output(f"network-icon-{name.lower()}", "style") for name in config.networks],
        Input('tvshow-filter', 'value'),
        [State(f"network-icon-{name.lower()}", "style") for name in config.networks],
    )

    _clientside(
        app, "update_studio_icon_styles",
        _js_icon_styles(config.anime_studios,
                        [getattr(config, f"{n}StyleIcon") for n in config.anime_studios],
                        null_selection_is_empty=True),
        [Output(f"studio-icon-{name.lower()}", "style") for name in config.anime_studios],
        Input('studio-filter', 'value'),
        [State(f"studio-icon-{name.lower()}", "style") for name in config.anime_studios],
    )

    _clientside(
        app, "update_box_office_icons", _js_grey_icons(BOX_OFFICE_ICONS),
        [Output(f"{n}-icon-box-office", "style") for n in BOX_OFFICE_ICONS],
        Input('box-office-filter', 'value'),
        [State(f"{n}-icon-box-office", "style") for n in BOX_OFFICE_ICONS],
    )

    _clientside(
        app, "update_genre_icons", _js_grey_icons(GENRE_ICONS),
        [Output(i, "style") for i in _GENRE_ICON_IDS],
        Input('genre-filter', 'value'),
        [State(i, "style") for i in _GENRE_ICON_IDS],
    )

    _clientside(
        app, "update_home_icons", _js_grey_icons(HOME_ICONS),
        [Output(i, "style") for i in _HOME_ICON_IDS],
        Input('home-release-filter', 'value'),
        [State(i, "style") for i in _HOME_ICON_IDS],
    )

    _clientside(
        app, "dynamic_widget_heights", _js_dynamic_widget_heights(),
        Output('search-results', 'style'),
        Output('episode-details-container', 'style'),
        Output('upcoming-releases-container', 'style'),
        Output('genre-upcoming-container', 'style'),
        Output('movie-box-office-container', 'style'),
        Output('tvshow-results-container', 'style'),
        Output('home-release-container', 'style'),
        Output('collapse-search', 'style'),
        Output('collapse-episodes', 'style'),
        Output('collapse-upcoming', 'style'),
        Output('collapse-genre-filter', 'style'),
        Output('collapse-movie-box-office', 'style'),
        Output('collapse-tvshows', 'style'),
        Output('collapse-home-releases', 'style'),
        Output('left-panel', 'style'),
        Input('collapse-search', 'is_open'),
        Input('collapse-episodes', 'is_open'),
        Input('collapse-upcoming', 'is_open'),
        Input('collapse-genre-filter', 'is_open'),
        Input('collapse-movie-box-office', 'is_open'),
        Input('collapse-tvshows', 'is_open'),
        Input('collapse-home-releases', 'is_open'),
        Input('theme-toggle', 'value'),
    )
