"""Diagnostics modal callbacks: open/close, render, and manual re-run."""
from __future__ import annotations

import dash
from dash import Dash, Input, Output, State

from ..domain.diagnostics import collect
from ..infra.logging_setup import get_logger
from ..ui.diagnostics_modal import build_diagnostics_body

log = get_logger(__name__)


def register(app: Dash) -> None:
    """Attach the diagnostics callbacks to ``app``."""

    @app.callback(
        Output("diagnostics-modal", "is_open"),
        Input("open-diagnostics-btn", "n_clicks"),
        Input("close-diagnostics-modal", "n_clicks"),
        State("diagnostics-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_diagnostics_modal(n_open, n_close, is_open):
        trigger = dash.callback_context.triggered[0]["prop_id"].split(".")[0]
        if trigger == "open-diagnostics-btn":
            return True
        if trigger == "close-diagnostics-modal":
            return False
        return is_open

    @app.callback(
        Output("diagnostics-content", "children"),
        Input("diagnostics-modal", "is_open"),
        Input("rerun-diagnostics", "n_clicks"),
        State("theme-toggle", "value"),
        prevent_initial_call=True,
    )
    def render_diagnostics(is_open, n_rerun, theme_value):
        """Run health checks when the modal opens or the user clicks re-run."""
        if not is_open:
            return dash.no_update
        try:
            is_dark = bool(theme_value) and "dark" in theme_value
            return build_diagnostics_body(collect(check_services=True), is_dark)
        except Exception as exc:
            log.error("Diagnostics failed: %s", exc)
            from dash import html

            return html.Div(
                "Diagnostics unavailable right now.",
                style={"color": "#ff9800", "padding": "10px"},
            )
