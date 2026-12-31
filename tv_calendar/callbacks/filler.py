"""🍥 Filler Guide sidebar widget (ui/filler_guide.py).

Opening the widget lists the anime in your list that animefillerlist.com
covers (dropdown, most filler first); picking one draws its episode matrix.
Network: the site's show index and the chosen shows' pages (cached a day or
more), plus the cached TMDB episode lists the calendar already uses.
"""
from __future__ import annotations

import re
from datetime import date

import dash
from dash import Input, Output, State, no_update

from ..api import animefillerlist as afl
from ..domain import filler as fg
from ..domain import planner as plan
from ..domain.progress import parse_watched_dates
from ..infra.logging_setup import get_logger
from ..ui import filler_guide as view
from .watch_panels import _int, _library

log = get_logger(__name__)

META_ID = "filler-meta"
UNREACHABLE = "Couldn't reach animefillerlist.com. Try again in a little while."


def anime_rows(rows: dict) -> list[tuple[str, object]]:
    """(Show ID, row) for every anime series in your list."""
    out = []
    for sid, row in rows.items():
        if (str(row.get("Type", "") or "tv").strip().lower() == "tv"
                and str(row.get("Anime", "")).strip().lower() == "anime"):
            out.append((sid, row))
    return out


def _names(row) -> list[str]:
    """The row's name, plus TMDB's own name for it when that differs."""
    names = [str(row.get("Name", "") or "").strip()]
    tmdb_id = _int(row.get("TMDB ID"))
    if tmdb_id:
        try:
            from ..api.tmdb import get_media_profile
            profile = get_media_profile(tmdb_id, "tv")
            if profile and profile.name:
                names.append(profile.name)
        except Exception:
            pass
    return names


def catalogue(rows: dict) -> tuple[list[dict], list[str]]:
    """Dropdown entries for the covered anime, and the names of the others.

    Raises :class:`afl.Unavailable` when the site can't be read at all."""
    index = afl.show_index()
    items = anime_rows(rows)

    def one(item):
        sid, row = item
        name = str(row.get("Name", "") or "").strip()
        slug = afl.match_slug(_names(row), index)
        if not slug:
            return sid, name, None, None
        try:
            return sid, name, slug, afl.episodes(slug)
        except afl.Unavailable:
            return sid, name, None, None
        except Exception as exc:
            log.warning("Filler list for %s failed: %s", slug, exc)
            return sid, name, None, None

    entries, uncovered = [], []
    for sid, name, slug, eps in plan.run_all(one, items):
        if not slug or not eps:
            uncovered.append(name)
            continue
        filler = sum(1 for e in eps if e.kind == afl.FILLER)
        share = filler / len(eps)
        summary = f"{round(share * 100)}% filler" if filler else "no filler"
        entries.append({"label": view.option_label(name, summary), "value": sid,
                        "search": name, "share": share, "slug": slug})
    entries.sort(key=lambda e: (-e["share"], e["search"].lower()))
    return entries, uncovered


AFL_PREFIX = "afl:"


def search_options(query: str, entries: list[dict], index) -> list[dict]:
    """Your covered anime that match first, then every other show on the
    site (smart search: "naruto" -> Naruto and Naruto Shippuden). Each
    option's ``search`` starts with the query so the dropdown's own filter
    never hides a fuzzy match."""
    from ..domain import smart_search

    mine = smart_search.rank(query, entries, lambda e: [e["search"]])
    out = [{"label": e["label"], "value": e["value"], "search": f"{query} {e['search']}"} for e in mine]
    taken = {e.get("slug") for e in entries}

    def names(item):
        # The full name already contains a bracketed alternative ("Blue Exorcist
        # (Ao no Exorcist)" is found by "ao no exorcist"); scoring the bracket
        # on its own would put the "One Pace (One Piece)" fan edit first.
        slug, name = item
        return [name, re.sub(r"\s*\(.*\)\s*$", "", name)]
    for slug, name in smart_search.rank(query, [i for i in index if i[0] not in taken], names, limit=15):
        out.append({"label": f"🔎 {name}", "value": AFL_PREFIX + slug, "search": f"{query} {name}"})
    return out[:20]


def _tmdb_for(name: str, eps) -> list[dict]:
    """TMDB episodes for a show picked from the filler site's own list (not on
    your calendar), so unaired episodes and seasons show too. Only a match
    whose episode 1 airs when the filler list's does is used."""
    from ..api import tmdb_search
    from ..domain.episodes import get_show_episode_details

    main = afl._split(name)[0] or name
    candidates = [t for t in tmdb_search.search(main, limit=6) if t.kind == "tv" and t.anime][:3]
    for t in candidates:
        tmdb = get_show_episode_details(t.tmdb_id) or []
        ordered = fg._ordered(tmdb)
        first = ordered[0].get("Air Date") if ordered else None
        if first and first != "Unknown" and afl.lines_up(eps, first, days=7):
            return tmdb
    return []


def guide_for(show_id: str, today: date | None = None):
    """The :class:`FillerGuide` for one of your shows (a Show ID) or any show
    on the filler site (``afl:<slug>``), or (None, message)."""
    from ..domain.episodes import get_show_episode_details

    today = today or date.today()
    _frame, rows = _library()
    if str(show_id).startswith(AFL_PREFIX):
        slug = str(show_id)[len(AFL_PREFIX):]
        index = afl.show_index()
        for sid, row in anime_rows(rows):          # it's on your calendar after all
            if afl.match_slug(_names(row), index) == slug:
                return guide_for(sid, today)
        name = dict(index).get(slug, slug)
        eps = afl.episodes(slug)
        try:
            tmdb = _tmdb_for(name, eps)
        except Exception as exc:
            log.warning("Filler guide: TMDB match for %s failed: %s", slug, exc)
            tmdb = []
        return fg.build_guide(show_id, name, slug, eps, tmdb, set(), True, today), None
    row = rows.get(show_id)
    if row is None:
        return None, "That show is no longer in your list."
    slug = afl.match_slug(_names(row), afl.show_index())
    if not slug:
        return None, "animefillerlist.com doesn't cover this show."
    eps = afl.episodes(slug)
    tmdb_id = _int(row.get("TMDB ID"))
    tmdb = (get_show_episode_details(tmdb_id) or []) if tmdb_id else []
    ordered = fg._ordered(tmdb)
    first_air = ordered[0].get("Air Date") if ordered else None
    if not afl.lines_up(eps, first_air if first_air not in (None, "Unknown") else None):
        return None, ("The filler list found for this name starts on a different date than the show, "
                      "so it's probably another series. Not shown.")
    name = str(row.get("Name", "") or "").strip()
    is_anime = str(row.get("Anime", "")).strip().lower() == "anime"
    return fg.build_guide(show_id, name, slug, eps, tmdb, parse_watched_dates(row.get("Watched")),
                          is_anime, today), None


def register(app: dash.Dash) -> None:

    @app.callback(
        Output(view.SHOW_ID, "options"),
        Output(view.SHOW_ID, "value"),
        Output(META_ID, "data"),
        Input(view.COLLAPSE_ID, "is_open"),
        Input(view.SHOW_ID, "search_value"),
        Input("refresh-trigger", "data"),
        State(view.SHOW_ID, "value"),
        State(META_ID, "data"),
    )
    def filler_options(is_open, query, _r, current, meta):
        if not is_open:
            return no_update, no_update, no_update
        try:
            _frame, rows = _library()
            entries, uncovered = catalogue(rows)
            index = afl.show_index()
        except afl.Unavailable:
            return [], None, {"uncovered": [], "message": UNREACHABLE}
        except Exception as exc:
            log.warning("Filler guide options failed: %s", exc)
            return [], None, {"uncovered": [], "message": UNREACHABLE}
        query = " ".join(str(query or "").split())
        options = [{"label": e["label"], "value": e["value"], "search": e["search"]} for e in entries]
        if str(current or "").startswith(AFL_PREFIX):   # keep a show picked from the search
            slug = current[len(AFL_PREFIX):]
            name = dict(index).get(slug)
            if name:
                options.insert(0, {"label": f"🔎 {name}", "value": current, "search": name})
        if len(query) >= 2:            # typing: search every show on the site
            # The current pick is left out on purpose: the dropdown highlights
            # the picked option when it's listed, so Enter would pick it again
            # instead of the best match.
            found = [o for o in search_options(query, entries, index) if o["value"] != current]
            return found, no_update, no_update
        values = {o["value"] for o in options}
        value = current if current in values else (options[0]["value"] if options else None)
        message = None if options else "None of the anime in your list are on animefillerlist.com."
        new_meta = {"uncovered": uncovered, "message": message}
        return options, value, (no_update if new_meta == meta else new_meta)

    @app.callback(
        Output(view.BODY_ID, "children"),
        Input(view.SHOW_ID, "value"),
        Input(META_ID, "data"),
        Input("watched-trigger", "data"),
    )
    def filler_body(show_id, meta, _w):
        meta = meta or {}
        today = date.today()
        if not show_id:
            if not meta:
                return no_update
            return view.body(None, today, meta.get("uncovered") or [], meta.get("message"))
        try:
            guide, message = guide_for(show_id, today)
        except afl.Unavailable:
            guide, message = None, UNREACHABLE
        except Exception as exc:
            log.warning("Filler guide for %s failed: %s", show_id, exc)
            guide, message = None, "Couldn't build the filler guide for this show."
        return view.body(guide, today, meta.get("uncovered") or [], message)
