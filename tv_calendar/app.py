"""
Application factory.

Replaces the original module-scope boot sequence, which ran on import in this
order: delete the cached sheet, initialise the workbook, refresh every air date
over the network, build the day maps, construct ``app``, build the layout, then
define 28 callbacks. Any import of ``main`` triggered all of it.

The same steps run here in the same order, but behind :func:`create_app`, so the
package can be imported (and tested) without hitting the network or the disk.
"""
from __future__ import annotations

import os
import threading
import time
from datetime import date

import dash
import dash_bootstrap_components as dbc
import pandas as pd

from . import config
from .callbacks import register_all
from .excel.service import drop_upcoming_sheet, initialize_excel_if_needed, update_excel_with_air_dates
from .infra.logging_setup import configure, get_logger
from .state import state
from .ui.assets_css import INDEX_CSS, THEME_SWITCH_SCRIPT
from .ui.page_flip import PAGE_FLIP_SCRIPT
from .ui import trailer_hover
from .ui.series_graph import SERIES_GRAPH_SCRIPT
from .ui.calendar_extras import CALENDAR_EXTRAS_SCRIPT
from .ui.mobile import MOBILE_SCRIPT
from .ui.calendar_view import create_calendar_grid, generate_calendar_from_dicts
from .ui.layout import build_layout

log = get_logger(__name__)

_FALLBACK_COLUMNS = ["Day", "Name", "Link", "Start date", "End date", "Watched"]

#: Set once the boot data (workbook + air-date refresh + day maps) is in place.
#: With FAST_BOOT the server starts listening before that, and every Dash
#: callback request waits on this, so callbacks never see half-loaded state.
_boot_ready = threading.Event()


def bootstrap_data(refresh_air_dates: bool = True) -> None:
    """Prepare the workbook and populate :data:`tv_calendar.state.state`.

    Mirrors the original import-time sequence, including its failure mode: if the
    air-date refresh raises, the app still starts against an empty frame.
    """
    log.info("Data file: %s", config.DATA_FILE)
    if not os.path.exists(config.DATA_FILE):
        log.warning(
            "No data file at %s - a new empty one will be created. If you meant "
            "to use an existing tv_shows.yaml, put it beside run.py or set "
            "DATA_FILE in your .env to its full path.",
            config.DATA_FILE,
        )

    initialize_excel_if_needed()
    drop_upcoming_sheet()

    # 🎮 Steam games dated before this month leave the calendar (local, instant).
    try:
        from .domain.steam_link import cleanup_past_games

        cleanup_past_games(state.repository)
    except Exception as exc:
        log.warning("Past Steam game cleanup skipped: %s", exc)

    # 🎮 Linked Steam wishlist: newly dated games join the calendar. Runs beside
    # the boot and is waited on only briefly, so a slow Steam never holds it up.
    steam = _start_steam_sync()
    if steam is not None:
        steam.join(timeout=config.STEAM_SYNC_BOOT_WAIT)
    if refresh_air_dates:
        _start_steam_watch_loop()

    if refresh_air_dates:
        try:
            frame = update_excel_with_air_dates(config.DATA_FILE)
        except Exception as exc:
            log.error("Initialization error: %s", exc)
            frame = pd.DataFrame(columns=_FALLBACK_COLUMNS)
    else:
        frame = state.repository.read()

    state.set_frame(frame)
    state.rebuild_day_maps()

    today = date.today()
    state.current_year, state.current_month = today.year, today.month


def _start_steam_sync() -> threading.Thread | None:
    """Start the Steam wishlist → calendar sync, if a wishlist is linked."""
    from .domain import steam_link

    link = steam_link.load_link(config.DATA_FILE)
    if not link.get("steamid"):
        return None

    def run():
        try:
            steam_link.sync_now(config.DATA_FILE, state.repository)
        except Exception as exc:
            log.warning("Steam wishlist sync skipped: %s", exc)

    thread = threading.Thread(target=run, name="steam-sync", daemon=True)
    thread.start()
    return thread


_steam_loop_started = threading.Event()


def _start_steam_watch_loop() -> None:
    """While the app runs, re-check the linked wishlist every
    ``STEAM_WATCH_MINUTES`` (auto-add on only). Its news reaches the open page
    through the toast poll; calendar changes through ``steam-sync-trigger``."""
    minutes = int(getattr(config, "STEAM_WATCH_MINUTES", 180) or 0)
    if minutes <= 0 or _steam_loop_started.is_set():
        return
    _steam_loop_started.set()

    def loop():
        from .api.steam_wishlist import fetch_wishlist
        from .domain import steam_link

        while True:
            time.sleep(minutes * 60)
            if not steam_link.load_link(config.DATA_FILE).get("steamid"):
                continue
            try:
                fetch_wishlist.cache_clear()
                steam_link.sync_now(config.DATA_FILE, state.repository)
            except Exception as exc:
                log.warning("Background Steam check failed: %s", exc)

    threading.Thread(target=loop, name="steam-watch", daemon=True).start()


def _bootstrap_in_background(refresh_air_dates: bool) -> None:
    """FAST_BOOT: load the data while the server is already answering."""
    started = time.perf_counter()
    try:
        bootstrap_data(refresh_air_dates=refresh_air_dates)
        log.info("Data ready: %d rows loaded in %.1fs.",
                 len(state.xlsx), time.perf_counter() - started)
    except Exception as exc:  # never leave callbacks waiting on a dead thread
        log.error("Background data load failed: %s", exc)
    finally:
        _boot_ready.set()
    _log_startup_health()


def _install_boot_gate(app: dash.Dash) -> None:
    """Hold Dash callback requests until the background data load finishes.

    Only callbacks wait: the page, layout and JS bundles are served at once, so
    the GUI appears immediately and its panels fill in as soon as data exists.
    """
    from flask import request

    @app.server.before_request
    def _wait_for_boot_data():
        if not _boot_ready.is_set() and request.path.endswith("/_dash-update-component"):
            if not _boot_ready.wait(timeout=config.BOOT_GATE_TIMEOUT):
                log.warning("Boot data still loading after %ds; serving callback anyway.",
                            config.BOOT_GATE_TIMEOUT)


def create_app(refresh_air_dates: bool = True, defer_data: bool = False) -> dash.Dash:
    """Build the fully wired Dash application.

    ``defer_data=True`` loads the data in a background thread so the server can
    start listening straight away (see ``FAST_BOOT``). The default stays
    synchronous so imports, tests and tools get a fully loaded app on return.
    """
    configure()
    if defer_data:
        _boot_ready.clear()
    else:
        bootstrap_data(refresh_air_dates=refresh_air_dates)
        _boot_ready.set()

    # suppress_callback_exceptions: several components (the MAL season tabs and
    # their body) are created inside callbacks rather than in the initial
    # layout. Without this, Dash refuses to register callbacks that target
    # them and they silently never fire.
    app = dash.Dash(
        __name__,
        external_stylesheets=[dbc.themes.BOOTSTRAP],
        suppress_callback_exceptions=True,
    )
    app.title = "TV Calendar Tracker"
    # Insert before </head>, not appended after the whole document. The old
    # `app.index_string += INDEX_CSS` placed a full <style> block AFTER the
    # closing </html> tag (Dash's default template ends with
    # "</body>\n</html>", and += just tacks text onto that). That's invalid
    # HTML placement, and different browsers recover from it inconsistently
    # — sometimes correctly re-parsing the block as CSS, sometimes not,
    # which is exactly the "the CSS sometimes shows up as visible text on
    # the page" bug this was reported as. </head> always exists in Dash's
    # template, so this insertion point is reliable rather than positional.
    if "</head>" in app.index_string:
        app.index_string = app.index_string.replace(
            "</head>", INDEX_CSS + "\n" + THEME_SWITCH_SCRIPT + "\n" + PAGE_FLIP_SCRIPT
            + "\n" + trailer_hover.head_html() + "\n" + SERIES_GRAPH_SCRIPT + "\n" + CALENDAR_EXTRAS_SCRIPT + "\n" + MOBILE_SCRIPT + "\n    </head>")
    else:
        app.index_string += INDEX_CSS

    if not config.TMDB_API_KEY:
        log.error("%s", MISSING_KEY)
        before, _, after = app.index_string.rpartition("<body>")      # the last one is the page itself
        app.index_string = before + "<body>" + _missing_key_bar() + after

    _register_icon_route(app)

    today = date.today()
    if defer_data:
        # Empty month skeleton. The calendar callback fires on page load and
        # replaces it with the real grid once the data gate opens — exactly as
        # it already replaced the boot-built grid before.
        state.current_year, state.current_month = today.year, today.month
        schedule, num_days = generate_calendar_from_dicts(
            state.current_year, state.current_month, {}, {}, pd.DataFrame()
        )
    else:
        schedule, num_days = generate_calendar_from_dicts(
            state.current_year,
            state.current_month,
            state.tv_dict_by_day,
            state.movie_dict_by_day,
            state.xlsx,
        )
    calendar_grid = create_calendar_grid(
        schedule, num_days, state.current_year, state.current_month
    )

    app.layout = build_layout(calendar_grid=calendar_grid, today=today)

    register_all(app)
    _install_boot_gate(app)

    if defer_data:
        # Started last, so layout construction above never reads state while
        # the loader is swapping it.
        threading.Thread(
            target=_bootstrap_in_background, args=(refresh_air_dates,),
            name="boot-data", daemon=True,
        ).start()
        log.info("Application shell ready; loading data in the background.")
    else:
        _log_startup_health()
        log.info("Application ready: %d rows loaded.", len(state.xlsx))
    return app


MISSING_KEY = ("The TMDB key is missing, so shows and movies can't load. Put your free key after "
               "TMDB_API_KEY= in the .env file, then restart the app. README.md explains how.")


def _missing_key_bar() -> str:
    from html import escape

    return ('<div role="alert" style="position:fixed;left:0;right:0;bottom:0;z-index:20000;padding:10px 16px;background:#7a2e0e;'
            'color:#fff;font:600 15px/1.4 sans-serif;text-align:center">' + escape(MISSING_KEY) + '</div>')


def _register_icon_route(app: dash.Dash) -> None:
    """Serve repeated in-app SVG icons once, by URL (see branding.served_url).

    Same-origin and generated locally — not a hotlink — so the icons still
    cannot rot and still work offline. Content-hashed names make a year-long
    immutable cache safe: a changed icon gets a new name.
    """
    from flask import Response, abort

    from . import branding

    @app.server.route(branding.ICON_ROUTE + "<name>")
    def _tvc_served_icon(name: str):
        svg = branding.served_svg(name)
        if svg is None:
            abort(404)
        return Response(svg, mimetype="image/svg+xml",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})

    branding.enable_served_icons(True)


def _log_startup_health() -> None:
    """Log a one-line health summary of the external services at boot.

    Guarded by ``STARTUP_HEALTH_CHECK`` (off by default) so a normal launch does
    no network I/O. Uses the same probes as the ⚙️ Diagnostics panel, so the two
    never drift. Failures here are logged, never fatal.
    """
    if not config.STARTUP_HEALTH_CHECK:
        return
    try:
        from .domain.diagnostics import collect

        diag = collect(check_services=True)
        for check in diag.services:
            level = log.info if check.ok else log.warning
            level("Health: %-8s %s (%s)", check.name,
                  "OK" if check.ok else "FAIL", check.detail)
        if not diag.imdb_index_present:
            log.info("Health: IMDb index not built (ratings fall back to OMDb/TMDB).")
    except Exception as exc:
        log.warning("Startup health check skipped: %s", exc)


def _in_notebook() -> bool:
    """True when running under IPython/Jupyter/Spyder rather than a plain shell."""
    try:
        from IPython import get_ipython  # type: ignore

        shell = get_ipython()
        return shell is not None and shell.__class__.__name__ != "TerminalInteractiveShell"
    except Exception:
        return False


def main() -> None:
    """Run the development server.

    Under a notebook kernel Dash defaults to rendering an inline IFrame and
    returns immediately, which looks like nothing happened. Force an external
    server and print the URL instead.
    """
    app = create_app(defer_data=config.FAST_BOOT)

    # 📱 Encrypted upload to the Telegram bot for the phone app whenever the
    # data changes. Here, not in create_app, so tests and tools that build the
    # app never upload.
    from .sync import uploader
    uploader.start_sync_thread()
    # 📅 Daily copy into your Google Calendar (for Google Home), once connected.
    from .sync import gcal
    gcal.start_daily_thread(data_ready=_boot_ready)
    # 💾 Downloads tracker: scans your folders (set in its widget) in the background.
    from .sync import downloads
    downloads.start_thread(data_ready=_boot_ready)
    # 🎁 Free games & 🔥 Steam deals: checked hourly, new finds pinged to Telegram.
    from .sync import game_deals
    game_deals.start_thread(data_ready=_boot_ready)
    # 🍿 Stacked seasons that are fully aired (+ downloaded): "ready for binge!".
    from .sync import binge_watch
    binge_watch.start_thread(data_ready=_boot_ready)
    # ⏰ Anime drop times: AniList release times + your usual download delay.
    from .sync import drop_times
    drop_times.start_thread(data_ready=_boot_ready)
    # 📡 Anime radar: new announcements / dates / trailers → 🔔 Updates + Telegram.
    from .sync import anime_radar
    anime_radar.start_thread(data_ready=_boot_ready)
    # 🎬 Movie & TV radar: tracked films that got a date, changes to yours → 🔔 + Telegram.
    from .sync import screen_radar
    screen_radar.start_thread(data_ready=_boot_ready)

    from .sync import time_to_beat
    time_to_beat.start_thread(data_ready=_boot_ready)

    # 🔍 Search-as-you-type index (IMDb titles): built in the background when
    # missing or a month old; the search uses TMDB alone until it's there.
    from .api import title_index
    title_index.ensure_built()

    url =f"http://{config.HOST}:{config.PORT}"
    kwargs: dict = {"host": config.HOST, "port": config.PORT, "debug": config.DEBUG}

    if _in_notebook():
        log.warning(
            "Notebook/IDE kernel detected. Serving externally instead of inline - "
            "open %s in your browser. For the normal experience run "
            "`python run.py` from a terminal.",
            url,
        )
        kwargs["jupyter_mode"] = "external"

    if getattr(config, "OPEN_BROWSER", False):
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(url + "/")).start()

    log.info("Starting server on %s", url)
    app.run(**kwargs)


if __name__ == "__main__":
    main()
