"""👁 Track an announced anime until it has a date, then put it on the calendar.

The 📡 Radar's button on a poster does one of two things:

* **➕ the title has a date** (an exact premiere / release day): it goes on the
  calendar now, through the same path as every other ➕ (series by their TMDB
  air dates, films on their release day);
* **👁 no date yet** (only "2027", "Fall 2027" or TBA), or a series TMDB
  doesn't list yet: it's remembered here. At start-up and every few hours
  (``sync/anime_radar.py``) each tracked title is looked up again on AniList;
  once it has a date and can be placed, it's added to the calendar by itself
  and you hear about it (🔔 Updates, Telegram).

Clicking 👁 again stops tracking. Sequels of shows already on the calendar
need neither: their calendar row picks up the new season from TMDB.

The list lives in ``<data>.anime_radar.json`` under ``tracked``.
"""
from __future__ import annotations

from datetime import date
from typing import Callable

from .. import config
from ..infra import http
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

WAITING, ADDED = "waiting", "added"


# ---------------------------------------------------------------------------
# The list
# ---------------------------------------------------------------------------
def _store():
    from ..sync import anime_radar as memory
    return memory


def tracked(data_file=None) -> dict[str, dict]:
    return dict(_store()._load(data_file).get("tracked") or {})


def waiting_ids(data_file=None) -> set[int]:
    return {int(k) for k, v in tracked(data_file).items() if v.get("status") == WAITING}


def track(e, today: date | None = None, note: str = "", data_file=None) -> None:
    memory = _store()
    with memory._LOCK:
        data = memory._load(data_file)
        data.setdefault("tracked", {})[str(e.id)] = {
            "title": e.title, "mal_id": e.mal_id, "format": e.format, "url": e.url, "poster": e.poster,
            "since": (today or date.today()).isoformat(), "status": WAITING, "note": note,
            "when": e.when_text(),
        }
        memory._save(data, data_file)


def _set(anilist_id: int, data_file=None, **changes) -> None:
    memory = _store()
    with memory._LOCK:
        data = memory._load(data_file)
        item = (data.get("tracked") or {}).get(str(anilist_id))
        if item is None:
            return
        if changes.get("status") is None and "status" in changes:
            data["tracked"].pop(str(anilist_id), None)
        else:
            item.update(changes)
        memory._save(data, data_file)


def untrack(anilist_id: int, data_file=None) -> None:
    _set(anilist_id, data_file, status=None)


# ---------------------------------------------------------------------------
# From an AniList entry to a calendar entry
# ---------------------------------------------------------------------------
def dated(e) -> bool:
    """A day to put on the calendar: an exact premiere, or it's already out."""
    return e.start is not None or e.released


def _names_match(candidate: str, keys: set[str]) -> bool:
    from ..api.anime_radar import norm
    name = norm(candidate)
    if not name:
        return False
    return any(k == name or (len(name) >= 6 and (k.startswith(name + " ") or name.startswith(k + " ")))
               for k in keys)


def _article_clash(candidate: str, e) -> bool:
    """"One Piece" is not "THE ONE PIECE" (the remake): the same words, but
    only one of them starts with an article."""
    from ..api.anime_radar import norm
    from .watchlist import _keep_article

    def leads(s: str) -> bool:
        return _keep_article(s).split(" ", 1)[0] in ("the", "a", "an")
    return bool(e.title) and norm(e.title) == norm(candidate) and leads(e.title) != leads(candidate)

def _keys(e) -> set[str]:
    from ..api.anime_radar import norm, title_keys
    keys = set()
    for t in (e.title, e.alt_title):
        if t:
            keys |= title_keys(t) | {norm(t)}
    return {k for k in keys if k}


def tmdb_match(e) -> tuple[int | None, str, str]:
    """``(tmdb id, TMDB name, TMDB date)`` when TMDB lists this title, checked
    by name (a search always returns *something*; a new show TMDB doesn't
    have yet must not land on some other show)."""
    from ..callbacks.search import _anime_search_query

    kind = "movie" if e.format == "MOVIE" else "tv"
    keys = _keys(e)
    queries = list(dict.fromkeys(q for q in (_anime_search_query(e.title), e.title,
                                             _anime_search_query(e.alt_title) if e.alt_title else "") if q))
    for query in queries:
        data = http.get_json(f"{config.TMDB_API_BASE}/search/{kind}",
                             params={"api_key": config.TMDB_API_KEY, "query": query})
        results = (data or {}).get("results") or []
        results.sort(key=lambda r: 16 not in (r.get("genre_ids") or []))      # animation first
        for r in results[:8]:
            names = [r.get("name") or r.get("title") or "", r.get("original_name") or r.get("original_title") or ""]
            if any(_names_match(n, keys) and not _article_clash(n, e) for n in names):
                return (r.get("id"), names[0] or e.title,
                        r.get("first_air_date") or r.get("release_date") or "")
    return None, "", ""


def calendar_entry(e, watchlist, match: Callable = tmdb_match) -> tuple[dict | None, str]:
    """The ➕ entry for a dated title, or ``(None, why)``: 'calendar' (already
    on it) or 'tmdb' (a series TMDB doesn't list yet)."""
    tmdb_id, name, _tmdb_date = match(e)
    if tmdb_id is not None and watchlist is not None and watchlist.find_exact(name or e.title, tmdb_id) is not None:
        return None, "calendar"
    if watchlist is not None and watchlist.find_exact(e.title) is not None:
        return None, "calendar"
    if e.format == "MOVIE":
        when = e.start
        if when is None:
            return None, "date"
        return {"show_name": name or e.title, "media_type": "movie", "tmdb_id": tmdb_id, "is_anime": False,
                "raw_release_date": when.isoformat(), "url": e.url}, ""
    if tmdb_id is None:
        return None, "tmdb"
    entry = {"show_name": name or e.title, "media_type": "tv", "tmdb_id": tmdb_id, "is_anime": True}
    if e.mal_id:
        entry["mal_url"] = f"https://myanimelist.net/anime/{e.mal_id}"
    return entry, ""


def lookup(anilist_id: int):
    """The radar's copy of this title, else a fresh AniList lookup."""
    from ..api import anime_radar as api
    try:
        for e in api.fetch_radar().all():
            if e.id == anilist_id:
                return e
    except Exception:
        pass
    try:
        return api.fetch_media([anilist_id]).get(anilist_id)
    except Exception as exc:
        log.warning("👁 AniList lookup for %s failed: %s", anilist_id, exc)
        return None


def _watchlist():
    from ..excel.service import load_current_data
    from .watchlist import WatchlistIndex
    try:
        return WatchlistIndex(load_current_data())
    except Exception:
        return WatchlistIndex(None)


# ---------------------------------------------------------------------------
# The radar poster's button
# ---------------------------------------------------------------------------
def plus(anilist_id: int, title: str, today: date | None = None, data_file=None,
         watchlist=None, match: Callable = tmdb_match) -> tuple[str, str, dict | None, bool]:
    """``(message, style, entry to add or None, redraw the cards?)``."""
    if anilist_id in waiting_ids(data_file):
        untrack(anilist_id, data_file)
        return f"👁 Stopped tracking “{title}”.", "info", None, True
    e = lookup(anilist_id)
    if e is None:
        return "Couldn't reach AniList — try again in a moment.", "error", None, False
    watchlist = watchlist if watchlist is not None else _watchlist()
    if dated(e):
        entry, why = calendar_entry(e, watchlist, match)
        if entry is not None:
            return "", "", entry, True
        if why == "calendar":
            row = _store().yours_for(e, watchlist)
            if row and row.strip().lower() != e.title.strip().lower():
                return (f"“{e.title}” continues “{row}”, which is on your calendar — that row shows the new "
                        "season by itself."), "info", None, True
            return f"“{e.title}” is already on your calendar.", "info", None, True
        track(e, today, note="Has a date, but TMDB doesn't list it yet", data_file=data_file)
        return (f"👁 Tracking “{e.title}”: it's dated ({e.when_text()}) but TMDB doesn't list it yet — "
                "it goes on your calendar by itself as soon as it does."), "info", None, True
    track(e, today, data_file=data_file)
    return (f"👁 Tracking “{e.title}” ({e.when_text()}). It goes on your calendar by itself once a "
            "date is announced — checked every time the app starts and every few hours."), "info", None, True


# ---------------------------------------------------------------------------
# The background check
# ---------------------------------------------------------------------------
def check(today: date | None = None, data_file=None, write: Callable | None = None,
          match: Callable = tmdb_match, watchlist=None) -> list[dict]:
    """Look up every tracked title again; add the ones that now have a date.
    Returns the radar events recorded (one per title added)."""
    from ..api import anime_radar as api

    today = today or date.today()
    waiting = waiting_ids(data_file)
    if not waiting:
        return []
    fresh = api.fetch_media(sorted(waiting))
    watchlist = watchlist if watchlist is not None else _watchlist()
    if write is None:
        from ..callbacks.search import write_entry as write
    added = []
    for anilist_id in sorted(waiting):
        e = fresh.get(anilist_id)
        if e is None:
            continue
        _set(anilist_id, data_file, when=e.when_text())
        if not dated(e):
            continue
        entry, why = calendar_entry(e, watchlist, match)
        if why == "calendar":
            # A season of a show already on the calendar: its row shows it.
            row = _store().yours_for(e, watchlist) or e.title
            _set(anilist_id, data_file, status=ADDED, added=today.isoformat(), name=row)
            added.append(_store().record_added(e, row, today, data_file, on_row=True))
            continue
        if entry is None:
            _set(anilist_id, data_file, note="Has a date, but TMDB doesn't list it yet")
            continue
        try:
            ok, msg, _no_dates = write(entry["show_name"], entry)
        except Exception as exc:
            log.warning("👁 Adding %s failed: %s", e.title, exc)
            continue
        if not ok:
            log.warning("👁 Adding %s failed: %s", e.title, msg)
            continue
        _set(anilist_id, data_file, status=ADDED, added=today.isoformat(), name=entry["show_name"])
        log.info("👁 %s has a date (%s): added to the calendar.", e.title, e.when_text())
        added.append(_store().record_added(e, entry["show_name"], today, data_file))
    return added
