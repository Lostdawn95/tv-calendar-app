"""🎬 Movie & TV radar window: open / close, the Show switch, redraws after ➕ / 👁."""
from __future__ import annotations

import threading
import time
from datetime import date

import dash
from dash import Dash, Input, Output, State, ctx, html
from dash.exceptions import PreventUpdate

from ..infra.logging_setup import get_logger

log = get_logger(__name__)

_recheck = {"at": 0.0}


def _recheck_tracked(tracking: dict, entries: list) -> None:
    """A tracked film shows a date in the radar: add it now (in the
    background) rather than at the next timed check. At most every 10 min."""
    from ..domain import screen_track

    waiting = {k for k, v in tracking.items() if v.get("status") == screen_track.WAITING}
    if not waiting or time.time() - _recheck["at"] < 600:
        return
    if not any(e.key in waiting and e.date for e in entries):
        return
    _recheck["at"] = time.time()

    def run():
        try:
            screen_track.check()
        except Exception as exc:
            log.warning("👁 Tracked-film check failed: %s", exc)

    threading.Thread(target=run, name="screen-track-now", daemon=True).start()


def render(show: str = "all"):
    from ..api import screen_radar as api
    from ..domain import screen_track
    from ..domain.watchlist import WatchlistIndex
    from ..sync import screen_radar as memory
    from ..ui.screen_radar import build_screen_radar

    frame = memory.calendar_frame()
    watchlist = WatchlistIndex(frame)
    radar, problems = None, []
    try:
        radar = api.fetch_radar()
    except Exception as exc:
        log.warning("🎬 Radar fetch failed: %s", exc)
        problems.append("TMDB didn't answer — the lists are missing for now.")
    try:
        yours = api.fetch_yours(*api.calendar_rows(frame))
    except Exception as exc:
        log.warning("🎬 Your titles: %s", exc)
        yours = []
    try:
        headlines = api.fetch_news()
    except Exception as exc:
        log.warning("📰 News fetch failed: %s", exc)
        headlines = []
    entries = [*yours, *(radar.all() if radar else [])]
    events = []
    try:
        if radar is not None:
            memory.observe([*yours, *radar.movies, *radar.series, *radar.returning], date.today())
        events = memory.recent_events()
    except Exception as exc:
        log.warning("🎬 Radar memory: %s", exc)
    headlines = api.annotate(headlines, entries, watchlist.names())
    tracking = {}
    try:
        tracking = screen_track.tracked()
        _recheck_tracked(tracking, entries)
    except Exception as exc:
        log.warning("👁 Tracked films: %s", exc)
    trailers = None
    try:
        # Which titles have a real (official) trailer: ▶ only on those. Cached
        # for hours; the first look waits at most 8 s, the rest check on click.
        from ..api.trailers import official_trailers
        from ..ui.screen_radar import trailer_key
        trailers = official_trailers([trailer_key(e) for e in entries], timeout=8)
    except Exception as exc:
        log.warning("▶ Trailer check: %s", exc)
    return build_screen_radar(radar, yours, headlines, watchlist, events, failed=" ".join(problems),
                              tracking=tracking, show=show or "all", trailers=trailers)


def register(app: Dash) -> None:
    @app.callback(
        Output("screen-radar-modal", "is_open"),
        Output("screen-radar-content", "children"),
        Input("open-screen-radar-btn", "n_clicks"),
        Input("close-screen-radar-modal", "n_clicks"),
        Input("screen-radar-show", "value"),
        Input("refresh-trigger", "data"),            # ➕ / 👁 clicked: redraw the buttons
        Input("radar-background-trigger", "data"),   # a tracked film was added in the background
        State("screen-radar-modal", "is_open"),
        prevent_initial_call=True,
    )
    def screen_radar_window(_open, _close, show, _refresh, _background, is_open):
        trigger = ctx.triggered_id
        if trigger == "close-screen-radar-modal":
            return False, dash.no_update
        if trigger != "open-screen-radar-btn" and not is_open:
            raise PreventUpdate
        try:
            body = render(show)
        except Exception as exc:                  # never let the window fail to open
            log.error("Could not render the movie & TV radar: %s", exc)
            body = html.Div("Could not load the radar — try again in a moment.",
                            style={"color": "#ff9800", "textAlign": "center", "padding": "30px"})
        return True, body
