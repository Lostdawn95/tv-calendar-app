"""IGDB game releases modal callbacks.

Opening the modal fetches only the **Steam wishlist** tab (its default) — one
scraped store page — never the full "All Games" list. That list is
fetched lazily, only when the All Games tab is actually clicked. The
"Search" button re-fetches the active tab using whatever day-window value is
in the input (default 365, clamped 1-730). "Refresh" clears the cache first,
forcing a live re-fetch regardless of window.
"""
from __future__ import annotations

from datetime import datetime

import dash
from dash import Dash, Input, Output, State
from dash.exceptions import PreventUpdate

from ..api.igdb import DEFAULT_DAYS, clear_cache, fetch_all, fetch_top50
from ..api.steam import clear_cache as clear_steam_cache
from ..api.steam import fetch_top_wishlisted
from ..infra.logging_setup import get_logger
from ..ui.igdb_modal import build_games_list
from ..ui import tokens

log = get_logger(__name__)


def register(app: Dash) -> None:
    """Attach the IGDB modal callbacks to ``app``."""

    @app.callback(
        Output("igdb-modal", "is_open"),
        Input("open-igdb-btn", "n_clicks"),
        Input("close-igdb-modal", "n_clicks"),
        State("igdb-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_igdb_modal(n_open, n_close, is_open):
        trigger = dash.callback_context.triggered[0]["prop_id"].split(".")[0]
        if trigger == "open-igdb-btn":
            return True
        if trigger == "close-igdb-modal":
            return False
        return is_open

    @app.callback(
        Output("igdb-content", "children"),
        Input("igdb-modal", "is_open"),
        Input("igdb-tabs", "value"),
        Input("igdb-refresh-btn", "n_clicks"),
        Input("igdb-search-btn", "n_clicks"),
        State("theme-toggle", "value"),
        State("igdb-days-input", "value"),
        prevent_initial_call=True,
    )
    def render_igdb_content(is_open, tab, n_refresh, n_search, theme_value, days_value):
        """Render the active tab only.

        Top 50 (the default tab) is a fast single-page fetch, so opening the
        modal never loads the full release list. Switching to "All Games"
        triggers its own (paginated) fetch at that point, not before.
        """
        if not is_open:
            raise PreventUpdate

        trigger = dash.callback_context.triggered[0]["prop_id"].split(".")[0]
        if trigger == "igdb-refresh-btn":
            clear_cache()
            clear_steam_cache()

        # Force a live re-fetch (bypass cache) on explicit Refresh/Search.
        force = trigger in ("igdb-refresh-btn", "igdb-search-btn")

        days = days_value if days_value else DEFAULT_DAYS
        is_dark = bool(theme_value) and "dark" in theme_value

        try:
            if tab == "steam":
                # Steam's own wishlist ranking — no day window applies, the
                # store already scopes this to upcoming releases.
                games = fetch_top_wishlisted(limit=50, force=force)
            elif tab == "all":
                games = fetch_all(days=days, force=force)
            else:
                games = fetch_top50(days=days, force=force)
        except Exception as exc:
            log.error("IGDB fetch failed: %s", exc)
            from dash import html

            msg = str(exc)
            if "IGDB_CLIENT_ID" in msg or "IGDB_CLIENT_SECRET" in msg:
                return html.Div([
                    html.Div("IGDB credentials not configured", style={
                        "color": "#ff9800", "fontWeight": "bold", "fontSize": "14px",
                    }),
                    html.Div(
                        "Add IGDB_CLIENT_ID and IGDB_CLIENT_SECRET to your .env file. "
                        "Get them free at https://dev.twitch.tv/console/apps",
                        style={"color": tokens.TEXT_MUTED, "fontSize": "12px", "marginTop": "6px"},
                    ),
                ], style={"textAlign": "center", "padding": "30px"})

            return html.Div(
                f"Could not load game releases: {msg[:120]}",
                style={"color": "#ff9800", "textAlign": "center", "padding": "30px"},
            )

        return build_games_list(games, is_dark, ranked=(tab != "all"))

    _register_add_buttons(app)


def _register_add_buttons(app: Dash) -> None:
    """The 📅 / ⏱️ buttons on each game row.

    Both write straight to the workbook — the calendar button appends a `game`
    row to the Shows sheet, the countdown button adds an entry to Countdowns —
    so a game spotted in the browser lands in the app without retyping a name
    or a date anywhere.
    """
    from dash import ALL, callback_context, html, no_update

    from ..domain.watchlist import WatchlistIndex
    from ..excel.countdowns import SOURCE_CUSTOM, SOURCE_SHOW
    from ..excel.countdowns import repository as countdown_repository
    from ..excel.service import add_show_to_excel, load_current_data

    OK = {"color": "#4caf50"}
    BAD = {"color": "#e74c3c"}

    @app.callback(
        Output("igdb-add-feedback", "children"),
        Output("refresh-trigger", "data", allow_duplicate=True),
        Output("countdown-refresh", "data", allow_duplicate=True),
        Input({"type": "igdb-add-calendar", "name": ALL, "ts": ALL}, "n_clicks"),
        Input({"type": "igdb-add-countdown", "name": ALL, "ts": ALL}, "n_clicks"),
        State("refresh-trigger", "data"),
        State("countdown-refresh", "data"),
        prevent_initial_call=True,
    )
    def add_game(_calendar_clicks, _countdown_clicks, refresh_data, countdown_data):
        triggered = callback_context.triggered_id
        if not isinstance(triggered, dict):
            raise PreventUpdate

        # Dash fires this for every matching component; only act on a real click.
        if not callback_context.triggered[0].get("value"):
            raise PreventUpdate

        name = str(triggered.get("name", "")).strip()
        timestamp = triggered.get("ts")
        if not name or not timestamp:
            raise PreventUpdate

        try:
            release = datetime.fromtimestamp(int(timestamp)).date()
        except (TypeError, ValueError, OSError):
            return html.Span("That release has no usable date.", style=BAD), no_update, no_update

        human = release.strftime("%d/%m/%Y")

        try:
            frame = load_current_data()
            tracked = WatchlistIndex(frame).find(name)

            # ---------------------------------------------------------------
            # 📅 Calendar
            # ---------------------------------------------------------------
            if triggered["type"] == "igdb-add-calendar":
                if tracked:
                    return (html.Span(f"{name} is already on your list.", style=BAD),
                            no_update, no_update)

                ok, message = add_show_to_excel(
                    name, release, release, "", media_type="game", is_anime=False,
                )
                if not ok:
                    return html.Span(message, style=BAD), no_update, no_update

                log.info("Added game %r (%s) to the calendar from the browser", name, human)
                return (html.Span(f"✓ Added {name} to your calendar ({human}).", style=OK),
                        (refresh_data or 0) + 1, no_update)

            # ---------------------------------------------------------------
            # ⏱️ Countdown
            # ---------------------------------------------------------------
            existing = countdown_repository.read()
            if any(str(row.get("Label", "")).strip().lower() == name.lower()
                   for row in existing):
                return (html.Span(f"{name} already has a countdown.", style=BAD),
                        no_update, no_update)

            if tracked and tracked.show_id:
                # Already on the sheet WITH a resolved Show ID, so pin it: the
                # countdown then follows that row's date if the release slips,
                # instead of freezing today's guess. A row added moments ago
                # may not have an id yet, in which case the stored date below
                # is the correct fallback — pinning a blank id would create a
                # countdown that resolves to nothing.
                countdown_repository.add(label=name, date="", icon="🎮",
                                         source=SOURCE_SHOW, show_id=tracked.show_id)
                detail = "tracking your list"
            else:
                countdown_repository.add(label=name, date=human, icon="🎮",
                                         source=SOURCE_CUSTOM)
                detail = human

            log.info("Added countdown for %r (%s)", name, detail)
            return (html.Span(f"✓ Countdown added for {name} ({detail}).", style=OK),
                    no_update, (countdown_data or 0) + 1)

        except Exception as exc:
            log.error("Adding %r from the game browser failed: %s", name, exc)
            return html.Span("Couldn't add that — check the log.", style=BAD), no_update, no_update
