"""Statistics modal callbacks: open/close and content rendering."""
from __future__ import annotations

import dash
from dash import Dash, Input, Output, State

from ..api.tmdb import get_media_profile
from ..domain.media_breakdown import compute_breakdown
from ..domain.stats import average_runtimes, compute_stats
from ..excel.service import load_current_data
from ..infra.logging_setup import get_logger
from ..infra.prefetch import prefetch
from ..state import state
from ..ui.stats_modal import build_stats_body

log = get_logger(__name__)


def register(app: Dash) -> None:
    """Attach the stats callbacks to ``app``."""

    @app.callback(
        Output("stats-modal", "is_open"),
        Input("open-stats-btn", "n_clicks"),
        Input("close-stats-modal", "n_clicks"),
        State("stats-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_stats_modal(n_open, n_close, is_open):
        trigger = dash.callback_context.triggered[0]["prop_id"].split(".")[0]
        if trigger == "open-stats-btn":
            return True
        if trigger == "close-stats-modal":
            return False
        return is_open

    @app.callback(
        Output("stats-modal-content", "children"),
        Input("stats-modal", "is_open"),
        State("theme-toggle", "value"),
        prevent_initial_call=True,
    )
    def render_stats(is_open, theme_value):
        """Recompute on open.

        The core numbers (watched counts, streaks, minutes) are a pure local
        computation over the data file — no network involved, cheap enough
        not to bother memoising. The genre/decade/network breakdown is the
        one part that touches TMDB (cached 7 days per title, fetched
        concurrently); see the try/except below for why that can't take the
        rest of the panel down with it.
        """
        if not is_open:
            return dash.no_update
        try:
            is_dark = bool(theme_value) and "dark" in theme_value
            # Real per-show runtimes come from the already-built day maps
            # (cached; no extra API calls). Shows absent there fall back to the
            # flat estimate inside compute_stats.
            runtimes = average_runtimes(getattr(state, "tv_dict_by_day", {}) or {})
            frame = load_current_data()
            stats = compute_stats(frame, runtimes=runtimes)

            # Genre/decade/network breakdown: the one part of this panel that
            # touches the network, unlike everything above. Each profile is
            # cached 7 days, so this only ever pays real latency on the first
            # open (or after a week) — warmed concurrently rather than one
            # title at a time. A TMDB outage degrades this section away
            # entirely rather than failing the whole modal.
            breakdown = None
            try:
                pairs = [
                    (str(row.get("Type", "tv") or "tv").strip().lower(), row.get("TMDB ID"))
                    for _, row in frame.iterrows()
                    if row.get("TMDB ID") is not None and str(row.get("TMDB ID")).strip() not in ("", "nan")
                ]
                prefetch(lambda p: get_media_profile(int(float(p[1])), p[0]), pairs,
                        workers=10, label="media profiles for breakdown")
                profiles = [get_media_profile(int(float(t)), m) for m, t in pairs]
                breakdown = compute_breakdown(profiles, titles_total=len(frame))
            except Exception as exc:
                log.warning("Couldn't build genre/decade/network breakdown: %s", exc)

            return build_stats_body(stats, is_dark, breakdown=breakdown)
        except Exception as exc:
            log.error("Could not build stats: %s", exc)
            from dash import html

            return html.Div(
                "Stats unavailable right now.",
                style={"color": "#ff9800", "padding": "10px"},
            )
