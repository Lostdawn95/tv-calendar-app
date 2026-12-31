"""Header controls for the app itself: the 📱 phone-sync chip and ⏻ Close."""
from __future__ import annotations

import ipaddress
from datetime import datetime

import dash
from dash import Input, Output, html, no_update

from .. import config, shutdown
from ..sync import uploader

CHIP_ID = "phone-sync-chip"
CHIP_POLL_ID = "phone-sync-poll"
CLOSE_CONFIRM_ID = "close-app-confirm"
OVERLAY_ID = "close-app-overlay"
DONE_ID = "close-app-done"
DUMMY_ID = "close-app-dummy"
_OVERLAY_ON = "tvc-close-overlay tvc-close-overlay--on"


def _when(dt: datetime | None) -> str:
    if dt is None:
        return "never"
    local = dt.astimezone()
    if local.date() == datetime.now().date():
        return "today " + local.strftime("%H:%M")
    return local.strftime("%a %d %b, %H:%M")


def chip_view(st: dict) -> tuple[str, str, str]:
    """(text, tooltip, className) for the 📱 chip. Display only: the phone
    sync runs once a day, at the day's first launch."""
    if not st["set_up"]:
        return "", "", "tvc-sync-chip tvc-sync-chip--off"
    if st["today_done"]:
        tip = ("Changes made since then go to the phone with tomorrow's first launch."
               if st["pending"] else "The phone has everything.")
        return (f"📱 Synced {_when(st['last_sync_at'])}",
                "Phone sync runs once a day, at the day's first launch.\n" + tip,
                "tvc-sync-chip")
    if st["error"]:
        return ("⚠️ Phone sync failed",
                f"Today's sync failed ({_when(st['error_at'])}): {st['error']}\n"
                f"Retrying every {st['retry_minutes']:g} min while the app is open.",
                "tvc-sync-chip tvc-sync-chip--bad")
    return ("📱 Syncing…",
            f"Today's phone sync runs a few seconds after start.\nLast one: {_when(st['last_sync_at'])}.",
            "tvc-sync-chip tvc-sync-chip--wait")


def _local_request() -> bool:
    """Only this computer may close the app, even if HOST is opened up."""
    from flask import request

    try:
        return ipaddress.ip_address(request.remote_addr or "").is_loopback
    except ValueError:
        return False


def _card(title: str, *lines: str):
    return html.Div([
        html.Div(className="tvc-close-icon"),
        html.H3(title),
        *[html.P(line) for line in lines if line],
    ], className="tvc-close-card")


def close_app(submitted, done, local: bool):
    """Confirmed ⏻ Close: end the process (after any save in progress).
    Returns the card to show, or None when refused."""
    if not (submitted and not done and config.ALLOW_SHUTDOWN and local):
        return None
    shutdown.exit_soon()
    return _card("TV Calendar is closed",
                 "You can close this tab. Start it again with Start TV Calendar.bat.")


def register(app: dash.Dash) -> None:

    @app.callback(
        Output(CHIP_ID, "children"),
        Output(CHIP_ID, "title"),
        Output(CHIP_ID, "className"),
        Input("watch-poll", "n_intervals"),
        Input(CHIP_POLL_ID, "n_intervals"),
    )
    def phone_sync_chip(_slow, _fast):
        return chip_view(uploader.status())

    @app.callback(
        Output(OVERLAY_ID, "children"),
        Output(OVERLAY_ID, "className"),
        Output(DONE_ID, "data"),
        Input(CLOSE_CONFIRM_ID, "submit_n_clicks"),
        dash.State(DONE_ID, "data"),
        prevent_initial_call=True,
    )
    def on_close(submitted, done):
        card = close_app(submitted, done, _local_request())
        if card is None:
            return no_update, no_update, no_update
        return card, _OVERLAY_ON, True

    # Browsers only let a page close tabs that a script opened, so this is a
    # best-effort extra; the card above says what to do otherwise.
    app.clientside_callback(
        "function(done){ if (done) { setTimeout(function(){ try { window.close(); } catch (e) {} }, 2500); }"
        " return window.dash_clientside.no_update; }",
        Output(DUMMY_ID, "children"),
        Input(DONE_ID, "data"),
        prevent_initial_call=True,
    )
