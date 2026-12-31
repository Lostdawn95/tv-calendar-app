"""🔔 Updates and 🍿 Watch Planner sidebar sections."""
from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import dash
from dash import ALL, Input, Output, State, no_update

from .. import config
from ..domain import planner as plan
from ..domain.identity import row_show_id
from ..domain.progress import parse_watched_dates
from ..domain.updates_feed import collect
from ..excel.planner import BINGE, MOVIE, repository as planner_repo
from ..infra.logging_setup import get_logger
from ..ui import watch_panels as view
from ..ui.season_toast import TOAST_TIMER_ID

log = get_logger(__name__)


def _int(value) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _library():
    from ..excel.service import load_current_data

    frame = load_current_data()
    rows = {}
    if frame is not None and not frame.empty:
        for _, row in frame.iterrows():
            sid = row_show_id(row)
            if sid:
                rows[sid] = row
    return frame, rows


TMDB_PREFIX = "tmdb|"


def _what(kind: str) -> tuple[str, str]:
    return ("📺", "stack to binge") if kind == "tv" else ("🎬", "need to watch")


def add_options(rows: dict, planned: set[str], query: str = "") -> list[dict]:
    """Dropdown entries from your list: TV shows (to binge) and movies (to
    watch) not planned yet. With a ``query``, only the ones that match it,
    best match first (smart search)."""
    from ..domain import smart_search

    out = []
    for sid, row in rows.items():
        kind = str(row.get("Type", "") or "tv").strip().lower()
        if sid in planned or kind not in ("tv", "movie"):
            continue
        name = str(row.get("Name", "") or "").strip()
        icon, what = _what(kind)
        out.append({"label": f"{icon} {name} · {what} · 📅 on your calendar", "value": sid, "search": name})
    if query:
        return smart_search.rank(query, out, lambda o: [o["search"]])
    return sorted(out, key=lambda o: o["search"].lower())


def tmdb_value(title) -> str:
    """Dropdown value for a TMDB search result (not on the calendar)."""
    return f"{TMDB_PREFIX}{title.kind}|{title.tmdb_id}|{title.year}|{title.name}"


def parse_tmdb_value(value: str) -> tuple[str, int, str, str] | None:
    if not str(value or "").startswith(TMDB_PREFIX):
        return None
    try:
        kind, tid, year, name = str(value)[len(TMDB_PREFIX):].split("|", 3)
        return kind, int(tid), year, name
    except ValueError:
        return None


def search_options(query: str, rows: dict, planned: set[str]) -> list[dict]:
    """Your list's matches first, then anything else on TMDB. Every option's
    ``search`` text starts with the query itself, so the dropdown's own
    filter never hides a result the smart search found ("shuppiden")."""
    from ..api import tmdb_search

    mine = add_options(rows, planned, query)
    known = set(rows) | set(planned)
    out = [{**o, "search": f"{query} {o['search']}"} for o in mine]
    for t in tmdb_search.search(query):
        if t.show_id in known:
            continue
        icon, what = _what(t.kind)
        out.append({"label": f"{icon} {t.label} · {what}", "value": tmdb_value(t),
                    "search": f"{query} {t.name}"})
    return out[:20]


def _planner_only_row(rec) -> dict | None:
    """A row-like dict for a planned title that isn't on your calendar."""
    from ..api.tmdb import fetch_movie_release_date, get_media_profile

    tid = _int(rec.get("TMDB ID"))
    if not tid:
        return None
    kind = str(rec.get("Type") or ("movie" if rec.get("Kind") == MOVIE else "tv")).lower()
    row = {"Name": rec.get("Name", ""), "TMDB ID": tid, "Type": kind, "Watched": "", "Anime": "not anime"}
    try:
        if kind == "tv":
            profile = get_media_profile(tid, "tv")
            if profile and profile.is_anime:
                row["Anime"] = "anime"
        else:
            day = fetch_movie_release_date(tid)
            if day:
                row["Start date"] = date.fromisoformat(day).strftime("%d/%m/%Y")
    except Exception as exc:
        log.warning("Planner: lookup for %s failed: %s", tid, exc)
    return row


def _binge(item, today: date):
    from ..domain.episodes import get_show_episode_details

    rec, row = item
    row = row if row is not None else _planner_only_row(rec)
    if row is None:
        return None
    tmdb_id = _int(row.get("TMDB ID"))
    if not tmdb_id:
        return None
    try:
        episodes = get_show_episode_details(tmdb_id) or []
    except Exception as exc:
        log.warning("Planner: episodes for %s failed: %s", tmdb_id, exc)
        return None
    status = plan.binge_status(rec["Show ID"], str(row.get("Name", "")).strip(), tmdb_id, episodes,
                               row.get("Watched"), str(row.get("Anime", "")).strip().lower() == "anime",
                               today)
    lib = _disk_library()
    if status is not None and lib is not None:
        sid = rec["Show ID"]
        status = replace(status, on_disk=plan.on_disk(episodes, status.season,
                                                      lambda s, e: lib.has(sid, s, e)))
    return status


def _disk_library():
    """💾 What's downloaded, or None when the tracker has no folders."""
    try:
        from ..sync import downloads
        if not downloads.folders() or not downloads.status().get("scanned_at"):
            return None
        return downloads.library()
    except Exception:
        return None


def binge_statuses(today: date | None = None) -> list:
    """Every show on the binge stack (for the 🍿 ready-for-binge check)."""
    today = today or date.today()
    _frame, rows = _library()
    items = [(rec, rows.get(str(rec.get("Show ID")))) for rec in planner_repo.read()
             if rec.get("Kind") != MOVIE]
    items = [(rec, row) for rec, row in items if row is not None or _int(rec.get("TMDB ID"))]
    return [b for b in plan.run_all(lambda i: _binge(i, today), items) if b]


def _new_season(row, today: date):
    from ..domain.episodes import get_show_episode_details

    tmdb_id = _int(row.get("TMDB ID"))
    if not tmdb_id:
        return None
    try:
        episodes = get_show_episode_details(tmdb_id) or []
    except Exception:
        return None
    return plan.new_season(row_show_id(row), str(row.get("Name", "")).strip(), tmdb_id, episodes,
                           True, today)


def new_season_rows(frame, planned: set[str], today: date) -> list:
    """Anime on your calendar that may have a new season: still airing (auto
    update on) or with a Start date near today. Only these load their episodes."""
    out = []
    if frame is None or getattr(frame, "empty", True):
        return out
    early = today - timedelta(days=plan.NEW_SEASON_DAYS + 1)
    late = today + timedelta(days=plan.NEW_SEASON_AHEAD_DAYS + 1)
    for _, row in frame.iterrows():
        if str(row.get("Type", "") or "tv").strip().lower() != "tv":
            continue
        if str(row.get("Anime", "")).strip().lower() != "anime" or row_show_id(row) in planned:
            continue
        airing = str(row.get("Updatable", "")).strip().lower() in ("yes", "true", "1")
        start = plan.parse_calendar_date(row.get("Start date"))
        if airing or (start and early <= start <= late):
            out.append(row)
    return out


def _movie(item, today: date):
    from ..api.home_releases import release_dates
    from ..api.tmdb import get_media_profile
    from ..api.watch_providers import get_watch_providers, streaming_only

    rec, row = item
    row = row if row is not None else _planner_only_row(rec)
    if row is None:
        return None
    tmdb_id = _int(row.get("TMDB ID"))
    streaming, releases, minutes = (), {}, None
    if tmdb_id:
        try:
            streaming = tuple(p.name for p in streaming_only(get_watch_providers("movie", tmdb_id)))
        except Exception:
            pass
        try:
            releases = release_dates(tmdb_id) or {}
        except Exception:
            pass
        try:
            profile = get_media_profile(tmdb_id, "movie")
            minutes = int(profile.episode_runtime_minutes) if profile and profile.episode_runtime_minutes else None
        except Exception:
            pass
    return plan.movie_status(rec["Show ID"], str(row.get("Name", "")).strip(), tmdb_id,
                             bool(parse_watched_dates(row.get("Watched"))),
                             plan.parse_calendar_date(row.get("Start date")),
                             streaming, releases, minutes, today)


def _catch_up(row, today: date):
    from ..domain.episodes import get_show_episode_details

    tmdb_id = _int(row.get("TMDB ID"))
    if not tmdb_id:
        return None
    try:
        episodes = get_show_episode_details(tmdb_id) or []
    except Exception:
        return None
    return plan.catch_up(row_show_id(row), str(row.get("Name", "")).strip(), tmdb_id, episodes,
                         row.get("Watched"), str(row.get("Anime", "")).strip().lower() == "anime", today)


def build_planner(today: date | None = None):
    """Everything the 🍿 section shows. Network: cached TMDB lookups only."""
    today = today or date.today()
    frame, rows = _library()
    records = planner_repo.read()
    binge_items, movie_items, missing = [], [], []
    for rec in records:
        row = rows.get(str(rec.get("Show ID")))
        if row is None and not _int(rec.get("TMDB ID")):
            missing.append(rec)          # was on the calendar, since removed
        elif rec.get("Kind") == MOVIE:
            movie_items.append((rec, row))
        else:
            binge_items.append((rec, row))
    planned_binge = {str(r.get("Show ID")) for r, _ in binge_items}
    candidates = [r for r in plan.catch_up_candidates(frame, today) if row_show_id(r) not in planned_binge]

    binges = [b for b in plan.run_all(lambda i: _binge(i, today), binge_items) if b]
    movies = [m for m in plan.run_all(lambda i: _movie(i, today), movie_items) if m]
    catchups = [c for c in plan.run_all(lambda r: _catch_up(r, today), candidates) if c]
    from ..sync import binge_watch
    no = binge_watch.dismissed()
    fresh = [n for n in plan.run_all(lambda r: _new_season(r, today),
                                     new_season_rows(frame, planned_binge, today))
             if n and n.key not in no]
    return view.planner_body(binges, movies, catchups, missing, today, fresh)


def register(app: dash.Dash) -> None:

    # ------------------------------------------------------------ 🔔 Updates
    @app.callback(
        Output("updates-feed", "children"),
        Output("toggle-updates", "children"),
        Output("updates-seen", "data"),
        Input(TOAST_TIMER_ID, "n_intervals"),
        Input("refresh-trigger", "data"),
        Input("steam-sync-trigger", "data"),
        Input("watch-poll", "n_intervals"),
        Input("collapse-updates", "is_open"),
        State("updates-seen", "data"),
    )
    def render_updates(_t, _r, _s, _p, is_open, seen):
        today = date.today()
        days = int(getattr(config, "UPDATES_FEED_DAYS", 30) or 30)
        try:
            items = collect(config.DATA_FILE, today, days)
        except Exception as exc:
            log.warning("Updates feed failed: %s", exc)
            return no_update, no_update, no_update
        seen_set = set(seen or [])
        new = [i for i in items if i.key not in seen_set and not getattr(i, "ended", False)]
        body = view.updates_body(items, today, seen_set, days)
        if is_open and new:   # opening the section marks everything as seen
            keys = list(dict.fromkeys([*(seen or []), *(i.key for i in items)]))[-500:]
            return body, view.updates_header(0), keys
        return body, view.updates_header(0 if is_open else len(new)), no_update

    # ------------------------------------------------------------ 🍿 Planner
    @app.callback(
        Output("planner-add", "options"),
        Input("collapse-planner", "is_open"),
        Input("planner-add", "search_value"),
        Input("planner-version", "data"),
        Input("refresh-trigger", "data"),
    )
    def planner_options(is_open, query, _v, _r):
        if not is_open:
            return no_update
        _frame, rows = _library()
        planned = {str(r.get("Show ID")) for r in planner_repo.read()}
        query = " ".join(str(query or "").split())
        if len(query) >= 2:            # typing: your list + all of TMDB
            try:
                return search_options(query, rows, planned)
            except Exception as exc:
                log.warning("Planner search failed: %s", exc)
        return [{"label": o["label"], "value": o["value"], "search": o["search"]}
                for o in add_options(rows, planned)]

    @app.callback(
        Output("planner-version", "data"),
        Output("planner-add", "value"),
        Input("planner-add", "value"),
        State("planner-version", "data"),
        prevent_initial_call=True,
    )
    def planner_add(value, version):
        if not value:
            return no_update, no_update
        found = parse_tmdb_value(value)
        if found:                      # from TMDB: planned, not put on the calendar
            kind, tid, year, name = found
            planner_repo.add(f"{kind}-{tid}", name, MOVIE if kind == "movie" else BINGE,
                             tmdb_id=tid, media_type=kind, year=year)
            return (version or 0) + 1, None
        _frame, rows = _library()
        row = rows.get(value)
        if row is None:
            return no_update, None
        kind = MOVIE if str(row.get("Type", "")).strip().lower() == "movie" else BINGE
        planner_repo.add(value, str(row.get("Name", "")).strip(), kind)
        return (version or 0) + 1, None

    @app.callback(
        Output("planner-version", "data", allow_duplicate=True),
        Input({"type": view.REMOVE_TYPE, "key": ALL}, "n_clicks"),
        State("planner-version", "data"),
        prevent_initial_call=True,
    )
    def planner_remove(clicks, version):
        trig = dash.ctx.triggered_id
        if not trig or not any(clicks or []):
            return no_update
        # Only a real click (a re-render fires this with n_clicks 0).
        hit = next((c for c, i in zip(clicks, dash.ctx.inputs_list[0]) if i["id"] == trig), 0)
        if not hit:
            return no_update
        planner_repo.remove(trig["key"])
        return (version or 0) + 1

    # 🍿 "Binge it?" on a new anime season: ☐ stacks it, ✕ says no.
    @app.callback(
        Output("planner-version", "data", allow_duplicate=True),
        Input({"type": view.PICK_TYPE, "key": ALL}, "n_clicks"),
        State("planner-version", "data"),
        prevent_initial_call=True,
    )
    def planner_pick(_clicks, version):
        fired = dash.callback_context.triggered
        trig = dash.ctx.triggered_id
        if not isinstance(trig, dict) or len(fired) != 1 or not (fired[0].get("value") or 0) > 0:
            return no_update
        try:
            sid, season, answer = str(trig["key"]).rsplit("|", 2)
        except ValueError:
            return no_update
        if answer == "yes":
            _frame, rows = _library()
            row = rows.get(sid)
            name = str(row.get("Name", "")).strip() if row is not None else sid
            planner_repo.add(sid, name, BINGE)
        else:
            from ..sync import binge_watch
            binge_watch.dismiss(sid, int(season))
        return (version or 0) + 1

    @app.callback(
        Output("planner-list", "children"),
        Input("collapse-planner", "is_open"),
        Input("planner-version", "data"),
        Input("watched-trigger", "data"),
        Input("refresh-trigger", "data"),
        Input("downloads-version", "data"),
    )
    def planner_list(is_open, _v, _w, _r, _d):
        if not is_open:
            return no_update
        try:
            return build_planner()
        except Exception as exc:
            log.warning("Watch planner failed: %s", exc)
            return view.planner_body([], [], [], [], date.today())
