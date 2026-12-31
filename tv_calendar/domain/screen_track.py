"""👁 The 🎬 radar's button: ➕ add now, or track a film until it has a date.

* **A series** (new, or coming back): ➕ adds it now. Its calendar row is
  updatable, so episodes show up by themselves as TMDB lists them — no need to
  wait for a date.
* **A film with a release date**: ➕ puts it on the calendar on that day.
* **A film with no date yet** ("The Batman Part III", a sequel TMDB lists
  without a day): 👁 tracks it. At start-up and every few hours
  (``sync/screen_radar.py``) each tracked film is looked up again; once TMDB
  has a date it's added by itself and you hear about it (🔔 Updates, Telegram).

Clicking 👁 again stops tracking. The list lives in
``<data>.screen_radar.json`` under ``tracked``.
"""
from __future__ import annotations

from datetime import date
from typing import Callable

from ..infra.logging_setup import get_logger

log = get_logger(__name__)

WAITING, ADDED = "waiting", "added"


def _store():
    from ..sync import screen_radar as memory
    return memory


def tracked(data_file=None) -> dict[str, dict]:
    return dict(_store()._load(data_file).get("tracked") or {})


def waiting_keys(data_file=None) -> set[str]:
    return {k for k, v in tracked(data_file).items() if v.get("status") == WAITING}


def track(e, today: date | None = None, data_file=None) -> None:
    memory = _store()
    with memory._LOCK:
        data = memory._load(data_file)
        data.setdefault("tracked", {})[e.key] = {
            "title": e.title, "media": e.media, "tmdb_id": e.id, "url": e.url, "poster": e.poster,
            "since": (today or date.today()).isoformat(), "status": WAITING, "when": e.when_text(),
            "note": f"follows {e.yours}" if e.yours else "",
        }
        memory._save(data, data_file)


def _set(key: str, data_file=None, **changes) -> None:
    memory = _store()
    with memory._LOCK:
        data = memory._load(data_file)
        item = (data.get("tracked") or {}).get(key)
        if item is None:
            return
        if "status" in changes and changes["status"] is None:
            data["tracked"].pop(key, None)
        else:
            item.update(changes)
        memory._save(data, data_file)


def untrack(key: str, data_file=None) -> None:
    _set(key, data_file, status=None)


def on_calendar(e, watchlist):
    """The calendar row for this very title (same kind), or None."""
    if watchlist is None:
        return None
    for found in (watchlist.find_exact(e.title, e.id), watchlist.find_exact(e.title)):
        if found is not None and getattr(found, "media_type", "") in ("", e.media):
            return found
    return None


def calendar_entry(e) -> dict | None:
    """What the Add flow needs, or None for a film with no date yet."""
    if e.media == "tv":
        return {"show_name": e.title, "media_type": "tv", "tmdb_id": e.id, "is_anime": False}
    if e.date:
        return {"show_name": e.title, "media_type": "movie", "tmdb_id": e.id, "is_anime": False,
                "raw_release_date": e.date, "url": f"https://www.themoviedb.org/movie/{e.id}"}
    return None


def _split(key: str) -> tuple[str, int]:
    media, raw = key.split(":", 1)
    if media not in ("movie", "tv"):
        raise ValueError(key)
    return media, int(raw.split(":")[0])


def lookup(key: str):
    """The radar's copy of this title (lists, then your titles), else TMDB."""
    from ..api import screen_radar as api
    try:
        for e in api.fetch_radar().all():
            if e.key == key:
                return e
    except Exception:
        pass
    try:
        for e in api.fetch_yours(*api.calendar_rows(_store().calendar_frame())):
            if e.key == key:
                return e
    except Exception:
        pass
    try:
        media, tmdb_id = _split(key)
        details = api.movie_details(tmdb_id) if media == "movie" else api.tv_details(tmdb_id)
        return api.entry_from_result(details, media, "movie" if media == "movie" else None)
    except Exception as exc:
        log.warning("👁 TMDB lookup for %s failed: %s", key, exc)
        return None


def _watchlist():
    from .watchlist import WatchlistIndex
    return WatchlistIndex(_store().calendar_frame())


def plus(key: str, title: str, today: date | None = None, data_file=None, watchlist=None,
         look: Callable = lookup) -> tuple[str, str, dict | None, bool]:
    """``(message, style, entry to add or None, redraw the cards?)``."""
    if key in waiting_keys(data_file):
        untrack(key, data_file)
        return f"👁 Stopped tracking “{title}”.", "info", None, True
    e = look(key)
    if e is None:
        return "Couldn't reach TMDB — try again in a moment.", "error", None, False
    watchlist = watchlist if watchlist is not None else _watchlist()
    if on_calendar(e, watchlist) is not None:
        return f"“{e.title}” is already on your calendar.", "info", None, True
    entry = calendar_entry(e)
    if entry is not None:
        return "", "", entry, True
    track(e, today, data_file)
    return (f"👁 Tracking “{e.title}”. It has no release date yet — it goes on your calendar by itself once "
            "TMDB has one (checked every time the app starts and every few hours)."), "info", None, True


def check(today: date | None = None, data_file=None, write: Callable | None = None, watchlist=None,
          details: Callable | None = None) -> list[dict]:
    """Look every tracked film up again; add the ones that now have a date."""
    from ..api import screen_radar as api

    today = today or date.today()
    waiting = sorted(waiting_keys(data_file))
    if not waiting:
        return []
    details = details or (lambda tmdb_id: api._get(f"/movie/{tmdb_id}"))     # fresh, not cached
    watchlist = watchlist if watchlist is not None else _watchlist()
    if write is None:
        from ..callbacks.search import write_entry as write
    added = []
    for key in waiting:
        try:
            media, tmdb_id = _split(key)
            if media != "movie":
                continue
            e = api.entry_from_result(details(tmdb_id), "movie", "movie")
        except Exception as exc:
            log.warning("👁 Looking up %s failed: %s", key, exc)
            continue
        _set(key, data_file, when=e.when_text())
        if not e.date:
            continue
        if on_calendar(e, watchlist) is not None:
            _set(key, data_file, status=ADDED, added=today.isoformat(), name=e.title)
            continue
        entry = calendar_entry(e)
        try:
            ok, msg, _no_dates = write(entry["show_name"], entry)
        except Exception as exc:
            log.warning("👁 Adding %s failed: %s", e.title, exc)
            continue
        if not ok:
            log.warning("👁 Adding %s failed: %s", e.title, msg)
            continue
        _set(key, data_file, status=ADDED, added=today.isoformat(), name=entry["show_name"])
        log.info("👁 %s has a date (%s): added to the calendar.", e.title, e.when_text())
        added.append(_store().record_added(e, entry["show_name"], today, data_file))
    return added
