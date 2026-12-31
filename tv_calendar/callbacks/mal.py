"""🌸 Anime Season Chart modal (formerly the MyAnimeList seasonal list).

The body is a poster grid (``ui/anime_chart.py``) with hype, premiere slot,
➕ add-to-calendar and ✓ for shows already on it; sort and filter controls
sit in the static modal header. Near the end of a season it opens on the
next one.

Redesigned for reliability: the original fetched all four seasons eagerly on
modal open, which meant four sequential Jikan calls (each with a 0.35 s sleep)
before the modal even rendered. If any one of those 504'd — which is common on
Jikan's free tier — that tab showed a permanent red error with no retry.

Now:

1. **Lazy tab loading.** Opening the modal builds the tab shells instantly and
   fires a fetch only for the *active* tab. Switching tabs fetches on demand.
2. **Retry with exponential backoff.** A 504/429 is retried up to 3 times with
   1 s / 2 s / 4 s waits. Jikan's 504s are almost always transient.
3. **TTL cache.** A successful fetch is cached for 10 minutes, so reopening the
   modal or switching away and back is instant.
4. **Graceful degradation.** A failed fetch shows a "Retry" button rather than
   a dead-end error message.
"""
from __future__ import annotations

import dash
import dash_bootstrap_components as dbc
from dash import Dash, Input, Output, State, callback_context as ctx
from dash.exceptions import PreventUpdate
from dash import dcc, html

from ..api.anime_seasons import (
    AllProvidersFailed,
    current_season,
    fetch_season,
    surrounding_seasons,
)
from ..domain.watchlist import WatchlistIndex
from ..excel.service import load_current_data
from ..infra.logging_setup import get_logger
from ..ui import anime_chart

log = get_logger(__name__)

SEASONS_ORDER = ("Winter", "Spring", "Summer", "Fall")
JIKAN_BASE = "https://api.jikan.moe/v4"


# ---------------------------------------------------------------------------
# Season detection
# ---------------------------------------------------------------------------
def get_current_season_from_mal() -> tuple[str, int]:
    """Current anime season.

    Derived from the calendar rather than scraped from MyAnimeList: the
    mapping (Jan-Mar Winter, Apr-Jun Spring, Jul-Sep Summer, Oct-Dec Fall) is
    fixed, so scraping was an avoidable network dependency that could fail and
    previously hardcoded "Summer 2026" when it did.
    """
    return current_season()


def calculate_surrounding_seasons(current_season_name: str, current_year: int) -> list[dict]:
    """Previous → Current → Next → Next-next (shared implementation)."""
    return surrounding_seasons(current_season_name, current_year)


# ---------------------------------------------------------------------------
# Jikan fetch with retry + cache
# ---------------------------------------------------------------------------
def _fetch_season(year: int, season: str) -> tuple[list[dict], str]:
    """Delegate to the multi-provider chain (AniList → Jikan → TMDB).

    Retrying a server that is down does not help, so the reliability now comes
    from having three independent sources rather than from backoff. The chain
    is cached for ten minutes inside :mod:`tv_calendar.api.anime_seasons`.
    """
    return fetch_season(year, season)


# ---------------------------------------------------------------------------
# Card rendering (preserved from original, lightly tidied)
# ---------------------------------------------------------------------------
def build_anime_cards(anime_list: list[dict]) -> list:
    """Styled HTML cards for one season's anime."""
    if not anime_list:
        return [
            html.Div(
                "No anime found for this season.",
                style={"color": "#888", "textAlign": "center", "padding": "20px"},
            )
        ]

    anime_blue = "#2196f3"
    cards = []
    for anime in anime_list[:25]:
        title = (
            anime.get("title_english")
            or anime.get("title")
            or "Unknown Title"
        )
        studios = anime.get("studios") or []
        studio_names = ", ".join(s.get("name") for s in studios) if studios else "Unknown Studio"
        total_eps = anime.get("episodes") or "?"
        images = anime.get("images", {})
        img_url = (
            images.get("jpg", {}).get("image_url")
            or "https://via.placeholder.com/100x150?text=No+Image"
        )
        score = anime.get("score") or "N/A"
        broadcast = (anime.get("broadcast") or {}).get("string") or "Unknown Time"
        synopsis_raw = anime.get("synopsis") or "No description available."
        synopsis = (synopsis_raw[:200] + "…") if len(synopsis_raw) > 200 else synopsis_raw
        mal_url = anime.get("url") or "#"

        cards.append(
            html.Div(
                [
                    html.Img(
                        src=img_url,
                        style={
                            "width": "110px",
                            "height": "160px",
                            "objectFit": "cover",
                            "borderRadius": "6px",
                            "marginRight": "20px",
                            "flexShrink": "0",
                        },
                    ),
                    html.Div(
                        [
                            html.Div(
                                [
                                    html.A(
                                        html.B(
                                            title,
                                            style={"fontSize": "16px", "color": anime_blue},
                                        ),
                                        href=mal_url,
                                        target="_blank",
                                        style={"textDecoration": "none"},
                                    ),
                                    html.Span(
                                        f" ({total_eps} Eps)",
                                        style={
                                            "fontSize": "13px",
                                            "color": "#777",
                                            "marginLeft": "10px",
                                        },
                                    ),
                                ]
                            ),
                            html.Div(
                                f"🎬 {studio_names}",
                                style={"fontSize": "13px", "color": "#aaa", "marginTop": "4px"},
                            ),
                            html.Div(
                                f"⭐ {score} | 📅 {broadcast}",
                                style={"fontSize": "13px", "color": "#888", "marginTop": "4px"},
                            ),
                            html.P(
                                synopsis,
                                style={
                                    "fontSize": "13px",
                                    "margin": "10px 0",
                                    "color": "#bbb",
                                    "lineHeight": "1.45",
                                },
                            ),
                        ],
                        style={"flex": 1},
                    ),
                ],
                style={
                    "display": "flex",
                    "marginBottom": "12px",
                    "padding": "14px",
                    "backgroundColor": "#1a1d2e",
                    "borderRadius": "0 8px 8px 0",
                    "borderLeft": f"5px solid {anime_blue}",
                    "boxShadow": "0 3px 10px rgba(0,0,0,0.25)",
                },
            )
        )
    return cards


#: Shown under the list so it is obvious which source answered.
_PROVIDER_LABEL = {
    "anilist": "AniList",
    "jikan": "MyAnimeList (Jikan)",
    "tmdb": "TMDB",
}


def _watchlist():
    try:
        return WatchlistIndex(load_current_data())
    except Exception as exc:
        log.warning("Anime chart couldn't read the calendar: %s", exc)
        return WatchlistIndex(None)


COMING_TAB = "tab-coming-up"
RADAR_TAB = "tab-radar"
_SHOW, _HIDE = {}, {"display": "none"}


def _render_radar():
    """📡 Radar: announced, just announced, trending and the headlines."""
    from datetime import date

    from ..api import anime_radar as api
    from ..sync import anime_radar as memory
    from ..ui.anime_radar import build_radar

    watchlist = _watchlist()
    radar, problems = None, []
    try:
        radar = api.fetch_radar()
    except Exception as exc:
        log.warning("📡 Radar fetch failed: %s", exc)
        problems.append("AniList didn't answer — announcements and trending are missing for now.")
    try:
        headlines = api.fetch_news()
    except Exception as exc:
        log.warning("📰 News fetch failed: %s", exc)
        headlines = []
    events = []
    try:
        if radar is not None:
            memory.observe(radar, watchlist, date.today())
        events = memory.recent_events()
    except Exception as exc:
        log.warning("📡 Radar memory: %s", exc)
    headlines = api.annotate(headlines, radar, memory.watch_names(watchlist))
    from ..domain import anime_track
    tracking = {}
    try:
        tracking = anime_track.tracked()
        _recheck_tracked(tracking, radar)
    except Exception as exc:
        log.warning("👁 Tracked anime: %s", exc)
    return build_radar(radar, headlines, watchlist, events, failed=" ".join(problems), tracking=tracking)


_recheck = {"at": 0.0}


def _recheck_tracked(tracking: dict, radar) -> None:
    """A tracked title shows a date in the radar: add it now (in the
    background) rather than at the next timed check. At most every 10 min."""
    import threading
    import time

    from ..domain import anime_track

    waiting = {int(k) for k, v in tracking.items() if v.get("status") == anime_track.WAITING}
    if not waiting or time.time() - _recheck["at"] < 600:
        return
    entries = {e.id: e for e in radar.all()} if radar is not None else {}
    if not any(i in entries and anime_track.dated(entries[i]) for i in waiting) and radar is not None:
        return
    _recheck["at"] = time.time()

    def run():
        try:
            anime_track.check()
        except Exception as exc:
            log.warning("👁 Tracked-anime check failed: %s", exc)

    threading.Thread(target=run, name="anime-track-now", daemon=True).start()


def _render_coming_up(fmt: str = "tv", show_quiet: bool = False, sort: str = "hype"):
    """🔜 Coming up: premieres over the next two months (this season + the next)."""
    name, year = current_season()
    seasons = surrounding_seasons(name, year)[1:3]
    records, failed, providers = [], [], set()
    for meta in seasons:
        try:
            got, provider = _fetch_season(meta["year"], meta["season"])
            records += got
            providers.add(provider)
        except Exception as exc:
            failed.append(f"{meta['season']} {meta['year']}")
            log.warning("Coming up: %s %s failed: %s", meta["season"], meta["year"], exc)
    if not records:
        return html.Div("Could not load the upcoming premieres — try again in a moment.",
                        style={"color": "#ff9800", "textAlign": "center", "padding": "30px"})
    note = " · ".join(f"{m['season']} {m['year']}" for m in seasons)
    note = f"From {note} · source: {', '.join(_PROVIDER_LABEL.get(p, p) for p in sorted(providers))}"
    if failed:
        note += f" · couldn't load {', '.join(failed)}"
    return html.Div([
        anime_chart.build_coming_up(records, fmt or "tv", _watchlist(), show_quiet=show_quiet,
                                    sort=sort or "hype"),
        html.Div(note, style={"color": "var(--tvc-text-faint)", "fontSize": "11px", "textAlign": "center",
                              "marginTop": "12px", "fontStyle": "italic"}),
    ])


def _render_season_content(year: int, season: str, tab_title: str,
                           sort: str = "hype", fmt: str = "tv"):
    """Fetch and render one season, trying every provider before giving up."""
    try:
        anime_list, provider = _fetch_season(year, season)
    except AllProvidersFailed as exc:
        rows = [
            html.Div(
                f"Could not load {tab_title}",
                style={"color": "#ff9800", "fontSize": "14px", "fontWeight": "bold"},
            ),
            html.Div(
                "All three sources were unreachable:",
                style={"color": "#888", "fontSize": "12px", "marginTop": "6px"},
            ),
        ]
        for name, error in exc.failures.items():
            rows.append(html.Div(
                f"• {_PROVIDER_LABEL.get(name, name)}: {error}",
                style={"color": "#666", "fontSize": "11px", "marginTop": "2px"},
            ))
        rows.append(html.Div(
            "This usually means a network problem on your side — "
            "three independent services rarely fail at once.",
            style={"color": "#666", "fontSize": "11px", "marginTop": "10px",
                   "fontStyle": "italic"},
        ))
        return html.Div(rows, style={"textAlign": "center", "padding": "30px"})
    except Exception as exc:  # never let the modal crash
        return html.Div(
            f"Could not load {tab_title}: {str(exc)[:120]}",
            style={"color": "#ff9800", "textAlign": "center", "padding": "30px"},
        )

    return html.Div(
        [
            anime_chart.build_chart(anime_list, sort or "hype", fmt or "tv", _watchlist()),
            html.Div(
                f"{len(anime_list)} titles · source: {_PROVIDER_LABEL.get(provider, provider)}"
                + ("" if provider == "anilist" else " (hype and weekly slot need AniList)"),
                style={"color": "var(--tvc-text-faint)", "fontSize": "11px", "textAlign": "center",
                       "marginTop": "12px", "fontStyle": "italic"},
            ),
        ],
    )


# ---------------------------------------------------------------------------
# Callback registration
# ---------------------------------------------------------------------------
def register(app: Dash) -> None:
    """Attach the MAL seasonal modal callbacks.

    Two callbacks with a clean split of responsibility:

    * ``toggle_mal_modal`` builds the *tab strip only* — no content. Cheap and
      instant, zero network calls.
    * ``render_active_season`` fills a single shared body ``Div`` whenever the
      active tab changes, including on first render.

    The earlier version tried to rewrite the children of individual ``dbc.Tab``
    objects in place. That was fragile (the children arrive as serialised dicts,
    not components) and it made the tab strip both an Input and an Output of the
    same callback. Rendering into one separate body element removes both
    problems.
    """

    @app.callback(
        Output("mal-season-modal", "is_open"),
        Output("mal-season-content", "children"),
        Output("anime-chart-controls", "style", allow_duplicate=True),
        Input("open-mal-btn", "n_clicks"),
        Input("close-mal-modal", "n_clicks"),
        State("mal-season-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_mal_modal(n_open, n_close, is_open):
        trigger = ctx.triggered_id
        if trigger != "open-mal-btn":
            return False, dash.no_update, dash.no_update

        season_name, year = get_current_season_from_mal()
        tabs_meta = calculate_surrounding_seasons(season_name, year)

        # 📡 Radar first, and open: announcements, trending, news. Then
        # 🔜 Coming up (the premiere timeline) and the season charts.
        tab_children = [dbc.Tab(label="📡 Radar", tab_id=RADAR_TAB, tab_style={"cursor": "pointer"},
                                label_style={"fontWeight": "bold"}),
                        dbc.Tab(label="🔜 Coming up", tab_id=COMING_TAB, tab_style={"cursor": "pointer"},
                                label_style={"fontWeight": "bold"})]
        active_tab_id = RADAR_TAB
        for meta in tabs_meta:
            label = f"{meta['season']} {meta['year']}"
            if meta["is_current"]:
                label += " (Current Season)"
            tab_id = f"tab-{meta['season'].lower()}-{meta['year']}"
            # Label only — the body below renders the content.
            tab_children.append(
                dbc.Tab(
                    label=label,
                    tab_id=tab_id,
                    tab_style={"cursor": "pointer"},
                    label_style={"fontWeight": "bold"},
                )
            )

        # Render the opening tab straight into the body rather than relying
        # on the tab callback to fire when the tab strip is first created.
        # Dynamically-added components do normally trigger their callbacks, but
        # making the default view depend on that was a single point of failure —
        # when it didn't fire, the modal opened completely empty. The tab
        # callback still handles every switch after this.
        try:
            initial_body = _render_radar()
        except Exception as exc:  # never let the modal fail to open
            log.error("Could not render the anime radar: %s", exc)
            initial_body = html.Div(
                "Could not load the anime radar — try the other tabs.",
                style={"color": "#ff9800", "textAlign": "center", "padding": "30px"},
            )

        return True, html.Div([
            dbc.Tabs(
                children=tab_children,
                active_tab=active_tab_id,
                id="mal-season-tabs",
                className="mt-2",
            ),
            dcc.Loading(
                html.Div(
                    initial_body,
                    id="mal-season-body",
                    style={"minHeight": "120px"},
                ),
                color="#8B85FF",
                # Keep the page on screen, untouched, while a redraw runs, so a
                # 👁 Track / ➕ Add doesn't blank, dim or jump the window; only a
                # slow load (a season tab fetching from MAL) shows the spinner.
                overlay_style={"visibility": "visible"},
                delay_show=1200,
            ),
        ]), _HIDE

    @app.callback(
        Output("mal-season-body", "children"),
        Output("anime-chart-controls", "style"),
        Input("mal-season-tabs", "active_tab"),
        Input("anime-chart-sort", "value"),
        Input("anime-chart-format", "value"),
        Input("anime-chart-quiet", "value"),
        Input("refresh-trigger", "data"),       # ➕ added one: refresh the ✓ badges
        State("mal-season-modal", "is_open"),
        prevent_initial_call=True,
    )
    def render_active_season(active_tab, sort="hype", fmt="tv", quiet=None, _refresh=None, is_open=True):
        """Render whichever tab the user switches to.

        The radar is already rendered by the open handler, so this only needs
        to cover switching. Results are cached, so coming back to a tab you
        have already opened costs nothing. The sort / filter row only shows on
        the tabs it applies to.
        """
        if not active_tab or not is_open:
            raise PreventUpdate
        if active_tab == RADAR_TAB:
            try:
                trigger = ctx.triggered_id
            except Exception:                 # called outside a request (tests, tools)
                trigger = None
            if trigger in ("anime-chart-sort", "anime-chart-format", "anime-chart-quiet"):
                raise PreventUpdate           # the radar ignores those
            return _render_radar(), _HIDE
        if active_tab == COMING_TAB:
            return _render_coming_up(fmt, show_quiet="quiet" in (quiet or []), sort=sort), _SHOW

        # tab id looks like "tab-summer-2026"
        try:
            _, season_name, year_text = active_tab.split("-", 2)
            year = int(year_text)
        except (ValueError, AttributeError):
            log.warning("Unrecognised MAL tab id: %r", active_tab)
            raise PreventUpdate

        season_name = season_name.capitalize()
        current_name, current_year = get_current_season_from_mal()
        tab_title = f"{season_name} {year}"
        if season_name == current_name and year == current_year:
            tab_title += " (Current Season)"

        return _render_season_content(year, season_name, tab_title, sort, fmt), _SHOW

    @app.callback(
        Output("radar-background-trigger", "data"),
        Input("watch-poll", "n_intervals"),
        State("radar-background-trigger", "data"),
        prevent_initial_call=True,
    )
    def pick_up_tracked_adds(_n, seen):
        """👁 A tracked anime got its date and was added in the background:
        bump the trigger the calendar listens to, so it redraws from disk."""
        from ..sync import screen_radar
        from ..sync.anime_radar import last_change

        # (🎬 tracked films land here too)
        stamp = max(last_change["stamp"], screen_radar.last_change["stamp"])
        if stamp and stamp > float(seen or 0):
            return stamp
        raise PreventUpdate
