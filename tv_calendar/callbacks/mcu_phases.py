"""MCU Phase-by-Phase widget callback: render on open/refresh, and the
click-to-mark-watched toggle. Entirely independent of the calendar — see
domain.mcu_phases.EntryStatus for why.
"""
from __future__ import annotations

from typing import Any

from dash import ALL, Dash, Input, Output, State, callback_context, no_update

from ..domain.mcu_phases import compute_all_progress, compute_phase_progress, get_dynamic_phases
from ..excel.mcu_tracking import repository as mcu_watched
from ..infra.logging_setup import get_logger
from ..ui.mcu_phases import build

log = get_logger(__name__)


def _render(theme_value) -> Any:
    is_dark = "dark" in (theme_value or [])
    watched_records = mcu_watched.read()
    # Live-extended phase list when TMDB is reachable; falls back to the
    # static MCU_PHASES data unchanged on any failure — see get_dynamic_phases.
    phases = get_dynamic_phases()
    progress = compute_all_progress(watched_records, phases)
    return build(progress, is_dark)


def register(app: Dash) -> None:
    @app.callback(
        Output("mcu-phases-container", "children"),
        Input("collapse-mcu-phases", "is_open"),
        Input("refresh-trigger", "data"),
        State("theme-toggle", "value"),
    )
    def render_mcu_phases(is_open, _refresh, theme_value):
        if not is_open:
            return []
        try:
            return _render(theme_value)
        except Exception as exc:
            log.warning("Couldn't render MCU phases: %s", exc)
            return []

    @app.callback(
        Output("mcu-phases-container", "children", allow_duplicate=True),
        Input({"type": "mcu-watched-toggle", "name": ALL, "tmdb_id": ALL, "media_type": ALL}, "n_clicks"),
        State("theme-toggle", "value"),
        prevent_initial_call=True,
    )
    def toggle_watched(_clicks, theme_value):
        """Click any chip to flip its watched state — every chip is a
        button now, regardless of whether the title happens to also be on
        the calendar (it never is checked here)."""
        triggered = callback_context.triggered_id
        if not isinstance(triggered, dict):
            return no_update
        if not callback_context.triggered[0].get("value"):
            return no_update   # Dash fires this for every match; only act on a real click

        name = str(triggered.get("name", "")).strip()
        tmdb_id = triggered.get("tmdb_id") or None
        media_type = triggered.get("media_type", "movie")
        if not name:
            return no_update

        try:
            if not mcu_watched.remove(name, tmdb_id):
                mcu_watched.add(name, tmdb_id, media_type)
            return _render(theme_value)
        except Exception as exc:
            log.warning("Couldn't toggle watched state for %r: %s", name, exc)
            return no_update

    @app.callback(
        Output("mcu-phases-container", "children", allow_duplicate=True),
        Input({"type": "mcu-phase-toggle-all", "phase": ALL}, "n_clicks"),
        State("theme-toggle", "value"),
        prevent_initial_call=True,
    )
    def toggle_all_in_phase(_clicks, theme_value):
        """"Mark all watched" / "Unmark all" for a whole phase in one click,
        instead of clicking every chip individually. Toggles based on the
        phase's CURRENT state at click time: fully watched -> clear it all,
        anything less than that -> fill it all in.
        """
        triggered = callback_context.triggered_id
        if not isinstance(triggered, dict):
            return no_update
        if not callback_context.triggered[0].get("value"):
            return no_update

        phase_number = triggered.get("phase")
        if phase_number is None:
            return no_update

        try:
            phases = get_dynamic_phases()
            phase = next((p for p in phases if p.number == phase_number), None)
            if phase is None:
                return no_update

            watched_records = mcu_watched.read()
            entries = [{"name": e.name, "tmdb_id": e.tmdb_id, "media_type": e.media_type}
                      for e in phase.entries]
            progress = compute_phase_progress(phase, watched_records)
            currently_all_watched = progress.total_count > 0 and \
                progress.watched_count == progress.total_count

            mcu_watched.set_watched_bulk(entries, watched=not currently_all_watched)
            return _render(theme_value)
        except Exception as exc:
            log.warning("Couldn't bulk-toggle phase %r: %s", phase_number, exc)
            return no_update
