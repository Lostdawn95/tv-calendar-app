"""Countdown widget callbacks: render, add a custom event, pin a show, delete."""
from __future__ import annotations

from dash import ALL, Dash, Input, Output, State, callback_context, html, no_update

from ..domain.countdown import parse_date, resolve_countdowns, show_options
from ..excel.countdowns import SOURCE_CUSTOM, SOURCE_SHOW, repository
from ..excel.service import load_current_data
from ..infra.logging_setup import get_logger
from ..ui.countdown import build_form, build_list

log = get_logger(__name__)


def _render(is_dark: bool):
    """Build the list and the form together — both need the shows frame."""
    frame = load_current_data()
    events = resolve_countdowns(repository.read(), frame)
    return build_list(events, is_dark), build_form(show_options(frame), is_dark)


def register(app: Dash) -> None:
    """Attach this module's callbacks to ``app``."""

    @app.callback(
        Output("countdown-list", "children"),
        Output("countdown-form", "children"),
        Input("countdown-refresh", "data"),
        State("theme-toggle", "value"),  # State: markup is theme-adaptive (CSS variables)
        Input("refresh-trigger", "data"),
        # FIX: pinned countdowns read their date from the shows list, and a
        # ✏️ edit/delete there used to leave this widget stale.
        Input("edit-action", "data"),
    )
    def render_countdowns(_refresh, theme_value, _trigger, _edited=None):
        is_dark = "dark" in (theme_value or [])
        try:
            return _render(is_dark)
        except Exception as e:
            log.error(f"Countdown render failed: {e}")
            return html.Div("Couldn't load countdowns.",
                            style={"fontSize": "12px", "color": "#e74c3c"}), no_update

    @app.callback(
        Output("countdown-refresh", "data"),
        Output("countdown-feedback", "children"),
        Output("countdown-label-input", "value"),
        Output("countdown-date-input", "value"),
        Output("countdown-icon-input", "value"),
        Output("countdown-show-dropdown", "value"),
        Input("countdown-add-button", "n_clicks"),
        Input("countdown-pin-button", "n_clicks"),
        Input({"type": "countdown-delete", "label": ALL, "show_id": ALL}, "n_clicks"),
        State("countdown-label-input", "value"),
        State("countdown-date-input", "value"),
        State("countdown-icon-input", "value"),
        State("countdown-show-dropdown", "value"),
        State("countdown-refresh", "data"),
        prevent_initial_call=True,
    )
    def modify_countdowns(_add, _pin, _deletes, label, date_text, icon,
                          show_id, refresh_count):
        triggered = callback_context.triggered_id
        if triggered is None:
            return (no_update,) * 6

        ok = {"color": "#4caf50"}
        bad = {"color": "#e74c3c"}
        bump = (refresh_count or 0) + 1

        try:
            # -- delete (pattern-matching id) ------------------------------
            if isinstance(triggered, dict) and triggered.get("type") == "countdown-delete":
                # Dash fires every matching component; ignore the ones that
                # weren't actually clicked.
                if not any(callback_context.triggered[0]["value"] for _ in (1,)):
                    return (no_update,) * 6
                repository.delete(triggered.get("label", ""), triggered.get("show_id", ""))
                return bump, "", no_update, no_update, no_update, no_update

            # -- pin a show / movie / game ---------------------------------
            if triggered == "countdown-pin-button":
                if not show_id:
                    return no_update, html.Span("Pick something to pin first.", style=bad), \
                        no_update, no_update, no_update, no_update

                frame = load_current_data()
                match = frame[frame["Show ID"].astype(str) == str(show_id)]
                if match.empty:
                    return no_update, html.Span("That entry is no longer on your list.", style=bad), \
                        no_update, no_update, no_update, no_update

                name = str(match.iloc[0].get("Name", "")).strip()
                existing = [r for r in repository.read()
                            if str(r.get("Show ID", "")).strip() == str(show_id)]
                if existing:
                    return no_update, html.Span(f"{name} is already pinned.", style=bad), \
                        no_update, no_update, no_update, None

                repository.add(label=name, date="", icon="",
                               source=SOURCE_SHOW, show_id=str(show_id))
                return bump, html.Span(f"Pinned {name}.", style=ok), \
                    no_update, no_update, no_update, None

            # -- add a custom event ----------------------------------------
            if triggered == "countdown-add-button":
                label = (label or "").strip()
                if not label:
                    return no_update, html.Span("Give it a name.", style=bad), \
                        no_update, no_update, no_update, no_update

                when = parse_date(date_text)
                if when is None:
                    return no_update, html.Span("Use DD/MM/YYYY for the date.", style=bad), \
                        no_update, no_update, no_update, no_update

                repository.add(label=label, date=when.strftime("%d/%m/%Y"),
                               icon=(icon or "").strip(), source=SOURCE_CUSTOM)
                return bump, html.Span(f"Added {label}.", style=ok), "", "", "", no_update

        except Exception as e:
            log.error(f"Countdown update failed: {e}")
            return no_update, html.Span("Something went wrong — check the log.", style=bad), \
                no_update, no_update, no_update, no_update

        return (no_update,) * 6
