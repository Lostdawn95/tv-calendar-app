"""🎁 Free & Deals widget: giveaways, Steam top sellers on sale, claimed ticks."""
from __future__ import annotations

from datetime import datetime

import dash
from dash import ALL, Input, Output, State, no_update
from dash.exceptions import PreventUpdate

from ..infra.logging_setup import get_logger
from ..sync import game_deals as service
from ..ui import deals_panel as view

log = get_logger(__name__)


def render_body():
    snap = service.snapshot()
    return view.body(snap, datetime.now()), snap.running


def register(app: dash.Dash) -> None:

    @app.callback(
        Output(view.BODY_ID, "children"),
        Output(view.TICK_ID, "disabled"),
        Input(view.COLLAPSE_ID, "is_open"),
        Input(view.VERSION_ID, "data"),
        Input(view.TICK_ID, "n_intervals"),
        Input(view.NOTE_ID, "children"),
    )
    def show_deals(is_open, _version, _tick, _note):
        if not is_open:
            return no_update, True
        try:
            body, running = render_body()
        except Exception as exc:
            log.warning("🎁 Deals panel failed: %s", exc)
            return view.status_line(service.Snapshot(), datetime.now()), True
        return body, not running

    @app.callback(
        Output(view.NOTE_ID, "children"),
        Input(view.REFRESH_ID, "n_clicks"),
        Input(view.MIN_ID, "value"),
        prevent_initial_call=True,
    )
    def refresh_or_threshold(_refresh, value):
        if dash.ctx.triggered_id == view.MIN_ID:
            if value is None or int(value) == service.min_discount():
                raise PreventUpdate
            n = service.set_min_discount(value)
            return f"✔ Showing {n}%+ off. New top sellers at that level are pinged."
        service.request_check()
        return f"🔄 Check asked at {datetime.now():%H:%M}."

    @app.callback(
        Output(view.VERSION_ID, "data", allow_duplicate=True),
        Input({"type": view.CLAIM_TYPE, "key": ALL}, "n_clicks"),
        State(view.VERSION_ID, "data"),
        prevent_initial_call=True,
    )
    def tick_claimed(_clicks, seen):
        # A redrawn list fires this with no clicks; a real click is exactly
        # one button with n_clicks > 0.
        fired = dash.callback_context.triggered
        trigger = dash.ctx.triggered_id
        if not isinstance(trigger, dict) or len(fired) != 1 or not (fired[0].get("value") or 0) > 0:
            raise PreventUpdate
        service.toggle_claimed(str(trigger.get("key")))
        return service.version()

    # A background check finished: bump the version, which redraws the panel.
    @app.callback(
        Output(view.VERSION_ID, "data"),
        Input("watch-poll", "n_intervals"),
        Input(view.TICK_ID, "n_intervals"),
        State(view.VERSION_ID, "data"),
        prevent_initial_call=True,
    )
    def pick_up_check(_poll, _tick, seen):
        current = service.version()
        return current if current != seen else no_update
