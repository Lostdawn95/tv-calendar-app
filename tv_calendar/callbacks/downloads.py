"""💾 Downloads widget: folders, scan, and the calendar's 💾 badges."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import dash
from dash import Input, Output, State, no_update

from ..domain import downloads as dl
from ..domain.planner import parse_calendar_date
from ..domain.progress import parse_watched_dates
from ..infra.logging_setup import get_logger
from ..sync import downloads as service
from ..ui import downloads_panel as view

log = get_logger(__name__)

MOVIE_DAYS = 60     # movies out within this many days count as "waiting"
EPISODE_DAYS = 21   # episodes aired within this many days


def _int(v) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _rows():
    from .watch_panels import _library
    return _library()[1]


def names_by_id(rows: dict) -> dict[str, str]:
    names = {sid: str(row.get("Name", "") or sid).strip() for sid, row in rows.items()}
    try:
        from ..excel.planner import repository as planner_repo
        for rec in planner_repo.read():
            sid = str(rec.get("Show ID") or "")
            if sid and sid not in names:
                names[sid] = str(rec.get("Name") or sid)
    except Exception:
        pass
    return names


def waiting(rows: dict, lib: dl.Library, today: date, episodes_for=None) -> list[dl.Waiting]:
    """Out lately, not watched, not on disk: airing shows' episodes (shows set
    to auto-update) and movies released in the last MOVIE_DAYS days."""
    if episodes_for is None:
        from ..domain.episodes import get_show_episode_details
        from ..infra.prefetch import prefetch

        def episodes_for(tid):
            return get_show_episode_details(tid)
        airing = [_int(r.get("TMDB ID")) for r in rows.values()
                  if _kind(r) == "tv" and _airing(r) and _int(r.get("TMDB ID"))]
        prefetch(episodes_for, list(dict.fromkeys(airing)), workers=8, label="episodes for downloads")

    out: list[dl.Waiting] = []
    for sid, row in rows.items():
        kind = _kind(row)
        name = str(row.get("Name", "") or "").strip()
        watched = parse_watched_dates(row.get("Watched"))
        if kind == "tv" and _airing(row):
            tid = _int(row.get("TMDB ID"))
            if not tid:
                continue
            try:
                eps = episodes_for(tid) or []
            except Exception:
                continue
            out += dl.missing_episodes(sid, name, eps, watched, lib, today, EPISODE_DAYS)
        elif kind == "movie":
            out_day = parse_calendar_date(row.get("Start date"))
            if (out_day and today - timedelta(days=MOVIE_DAYS) <= out_day <= today
                    and not watched and not lib.has_movie(sid)):
                out.append(dl.Waiting(sid, name, "", out_day))
    out.sort(key=lambda w: (w.aired, w.name), reverse=True)
    return out


def _kind(row) -> str:
    return str(row.get("Type", "") or "tv").strip().lower()


def _airing(row) -> bool:
    return str(row.get("Updatable", "") or "").strip().lower() in ("yes", "true", "1")


def render_body():
    status = service.status()
    lib = service.library()
    today, now = date.today(), datetime.now()
    rows = _rows() if status.get("folders") else {}
    items = waiting(rows, lib, today) if status.get("folders") and status.get("scanned_at") else []
    return view.body(status, lib, names_by_id(rows), items, today, now), bool(status.get("running"))


def register(app: dash.Dash) -> None:

    @app.callback(
        Output(view.BODY_ID, "children"),
        Output(view.TICK_ID, "disabled"),
        Input(view.COLLAPSE_ID, "is_open"),
        Input(view.VERSION_ID, "data"),
        Input(view.TICK_ID, "n_intervals"),
        Input(view.NOTE_ID, "children"),
    )
    def show_downloads(is_open, _version, _tick, _note):
        if not is_open:
            return no_update, True
        try:
            body, running = render_body()
        except Exception as exc:
            log.warning("💾 Downloads panel failed: %s", exc)
            return view.status_line({"scanned_at": None}, dl.Library(), datetime.now()), True
        return body, not running

    @app.callback(
        Output(view.NOTE_ID, "children"),
        Output(view.FOLDERS_ID, "value"),
        Input(view.SAVE_ID, "n_clicks"),
        Input(view.SCAN_ID, "n_clicks"),
        State(view.FOLDERS_ID, "value"),
        prevent_initial_call=True,
    )
    def save_or_scan(_save, _scan, text):
        if dash.ctx.triggered_id == view.SAVE_ID:
            folders = service.set_folders(str(text or "").splitlines())
            if not folders:
                return "Folders cleared: the tracker is off.", ""
            return f"✔ Saved {len(folders)} folder{'s' if len(folders) != 1 else ''}.", "\n".join(folders)
        if not service.folders():
            return "Add a folder first.", no_update
        service.request_scan()
        return f"🔄 Re-scan asked at {datetime.now():%H:%M}.", no_update

    # The background scan finished with news: bump the version, which redraws
    # the calendar's 💾 badges and this panel.
    @app.callback(
        Output(view.VERSION_ID, "data"),
        Input("watch-poll", "n_intervals"),
        Input(view.TICK_ID, "n_intervals"),
        State(view.VERSION_ID, "data"),
        prevent_initial_call=True,
    )
    def pick_up_scan(_poll, _tick, seen):
        # ⏰ New anime drop times redraw the calendar through the same store.
        # ⏱ New game times too (calendar game chips).
        from ..sync import drop_times, time_to_beat
        current = service.version() + drop_times.version() + time_to_beat.version()
        return current if current != seen else no_update
