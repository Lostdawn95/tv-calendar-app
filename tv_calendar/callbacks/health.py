"""🩺 List health tab in the 📊 My Stats window."""
from __future__ import annotations

from datetime import date

import dash
from dash import ALL, Input, Output, State, no_update

from ..domain import health as hc
from ..excel import health as store
from ..excel.planner import repository as planner_repo
from ..infra.logging_setup import get_logger
from ..ui import health_panel as view
from .watch_panels import _int, _library

log = get_logger(__name__)


def _profiles(frame) -> dict:
    """TMDB profiles (status) for every show and movie, cached 7 days per
    title and fetched concurrently: the stats tab warms the same cache."""
    from ..api.tmdb import get_media_profile
    from ..infra.prefetch import prefetch

    pairs = []
    if frame is not None and not frame.empty:
        for _, row in frame.iterrows():
            kind = str(row.get("Type", "tv") or "tv").strip().lower()
            tid = _int(row.get("TMDB ID"))
            if tid and kind in ("tv", "movie"):
                pairs.append((kind, tid))
    pairs = list(dict.fromkeys(pairs))
    prefetch(lambda p: get_media_profile(p[1], p[0]), pairs, workers=10, label="media profiles for health")
    out = {}
    for kind, tid in pairs:
        try:
            out[(kind, tid)] = get_media_profile(tid, kind)
        except Exception:
            out[(kind, tid)] = None
    return out


def find_issues(today: date | None = None) -> tuple[list[hc.Issue], int]:
    frame, _rows = _library()
    ignored = store.read_ignored()
    planned = {str(r.get("Show ID")) for r in planner_repo.read()}
    issues = hc.check(frame, _profiles(frame), planned, today or date.today(), ignored)
    return issues, len(ignored)


def register(app: dash.Dash) -> None:

    @app.callback(
        Output(view.CONTENT_ID, "children"),
        Output(view.TAB_ID, "label"),
        Input("stats-modal", "is_open"),
        Input("health-version", "data"),
        prevent_initial_call=True,
    )
    def render_health(is_open, _v):
        if not is_open:
            return no_update, no_update
        try:
            issues, ignored = find_issues()
        except Exception as exc:
            log.warning("List health failed: %s", exc)
            return view.body([], 0), "🩺 List health"
        return view.body(issues, ignored), view.tab_label(len(issues))

    @app.callback(
        Output("health-version", "data"),
        Output(view.FEEDBACK_ID, "children"),
        Output("refresh-trigger", "data", allow_duplicate=True),
        Output("planner-version", "data", allow_duplicate=True),
        Input({"type": view.FIX_TYPE, "index": ALL}, "n_clicks"),
        Input({"type": view.CONFIRM_TYPE, "index": ALL}, "submit_n_clicks"),
        State("health-version", "data"),
        State("refresh-trigger", "data"),
        State("planner-version", "data"),
        prevent_initial_call=True,
    )
    def apply_fix(_clicks, _confirms, version, refresh, planner_version):
        trig = dash.ctx.triggered_id
        # Only a real click: re-rendering the list fires this with 0 / None.
        if not isinstance(trig, dict) or not (dash.ctx.triggered and dash.ctx.triggered[0].get("value")):
            return no_update, no_update, no_update, no_update
        action, show_id, key = view.parse_index(trig.get("index", ""))
        try:
            message = store.apply_fix(action, show_id, key)
        except Exception as exc:
            log.warning("List health fix %s failed: %s", action, exc)
            return (version or 0) + 1, "That fix didn't work. Nothing was changed.", no_update, no_update
        data_changed = action in (hc.REMOVE, hc.PIN, hc.UNPIN, hc.WATCHED, hc.LINK, hc.DATES)
        return ((version or 0) + 1, message,
                (refresh or 0) + 1 if data_changed and message else no_update,
                (planner_version or 0) + 1 if action in (hc.PLAN, hc.REMOVE) and message else no_update)
