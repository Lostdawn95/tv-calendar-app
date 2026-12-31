"""Release-date watch: notice when a tracked episode or movie moves to another day.

Every time the calendar's schedule is built, this takes a snapshot of each
upcoming TV episode and movie on it — TMDB's own date, before the calendar's
day shift, so editing a show's ShiftOffset never reads as "moved" — and
compares it with the snapshot from last time. A date that changed becomes an
announcement for the 📅 toast, which keeps showing it for a few days
(``DATE_CHANGE_NOTIFY_DAYS``) until you close it.

* Only dates near or ahead of today count (the old or the new date is within
  ``RECENT_PAST_DAYS`` of today or later): TMDB tidying up a 2014 episode is
  not news.
* New episodes and new seasons aren't "moves" (the new-season watch covers
  them); a title seen for the first time is only recorded.
* Games are left out: Steam wishlist games have their own date alerts, and
  other game dates only change when you edit them.

State lives beside the data file (``<data>.date_watch.json``), so every data
file — and every copy tests use — keeps its own memory.
"""
from __future__ import annotations

import json
import os
import threading
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from ..infra.logging_setup import get_logger
from .identity import SHOW_ID_COLUMN

log = get_logger(__name__)

#: Announcements older than this are dropped from the file.
KEEP_DAYS = 30
#: Moves of things that came out longer ago than this aren't news.
RECENT_PAST_DAYS = 3
#: Watched window ahead of today.
AHEAD_DAYS = 400

FILE_LOCK = threading.RLock()


def _iso(value) -> str | None:
    """``YYYY-MM-DD`` from a TMDB string, a dd/mm/YYYY string or a date."""
    if value is None:
        return None
    if isinstance(value, (date, datetime)):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    if not text or text.lower() in ("nan", "nat", "none", "n/a", "unknown"):
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text[:10], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _int(value) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class Entry:
    """One dated thing on the calendar."""
    key: str
    name: str
    label: str          # "S02E05" or "Movie"
    tmdb: str           # TMDB's ISO date (what is compared)
    shown: str          # ISO date the calendar shows (after the day shift)
    tmdb_id: int | None = None
    kind: str = "tv"
    calendar: str | None = None   # a movie whose calendar date you set: that date


def fixed_movie_ids(movie_maps: dict) -> list[int]:
    """TMDB ids of movies whose calendar date is set by hand (Updatable: no),
    so the watch can look up TMDB's own date for them."""
    out = []
    for shows in (movie_maps or {}).values():
        for info in (shows or {}).values():
            if isinstance(info, dict) and not info.get("is_game") and not info.get("tmdb_release"):
                tmdb_id = _int(info.get("TMDB ID"))
                if tmdb_id:
                    out.append(tmdb_id)
    return sorted(set(out))


def snapshot(tv_maps: dict, movie_maps: dict, movie_dates: dict | None = None) -> dict[str, Entry]:
    """Every TV episode and movie in the calendar's day maps, by stable key.

    ``movie_dates`` (TMDB id -> TMDB's date) covers movies whose calendar date
    is set by hand: their TMDB date is watched, the calendar keeps yours."""
    out: dict[str, Entry] = {}
    for shows in (tv_maps or {}).values():
        for name, frame in (shows or {}).items():
            if frame is None or not hasattr(frame, "iterrows"):
                continue
            for _, ep in frame.iterrows():
                season, number = _int(ep.get("Season")), _int(ep.get("Episode"))
                tmdb = _iso(ep.get("TMDB Air Date"))
                if season is None or number is None or tmdb is None:
                    continue
                owner = str(ep.get(SHOW_ID_COLUMN) or "").strip() or str(name)
                key = f"{owner}|S{season}E{number}"
                out[key] = Entry(key=key, name=str(name), label=f"S{season:02d}E{number:02d}",
                                 tmdb=tmdb, shown=_iso(ep.get("Air Date")) or tmdb,
                                 tmdb_id=_int(ep.get("TMDB ID")), kind="tv")
    for shows in (movie_maps or {}).values():
        for name, info in (shows or {}).items():
            if not isinstance(info, dict) or info.get("is_game"):
                continue
            tmdb_id = _int(info.get("TMDB ID"))
            tmdb = _iso(info.get("tmdb_release"))
            calendar_date = None
            if tmdb is None:                       # date set by hand: watch TMDB's
                tmdb = _iso((movie_dates or {}).get(tmdb_id))
                calendar_date = _iso(info.get("release_date"))
            if tmdb is None:
                continue
            owner = str(info.get(SHOW_ID_COLUMN) or "").strip() or str(name)
            key = f"{owner}|movie"
            out[key] = Entry(key=key, name=str(name), label="Movie", tmdb=tmdb,
                             shown=tmdb if calendar_date else (_iso(info.get("release_date")) or tmdb),
                             tmdb_id=tmdb_id, kind="movie", calendar=calendar_date)
    return out


@dataclass(frozen=True)
class DateChange:
    key: str
    name: str
    label: str
    kind: str
    old: str            # ISO, as the calendar showed it
    new: str            # ISO, as the calendar shows it now
    detected_on: str
    tmdb_id: int | None = None
    calendar: str | None = None   # set: TMDB moved, your calendar keeps this date

    @property
    def days(self) -> int:
        return (date.fromisoformat(self.new) - date.fromisoformat(self.old)).days

    @property
    def delayed(self) -> bool:
        return self.days > 0


@dataclass(frozen=True)
class ChangeGroup:
    """Changes of one title found the same day that moved by the same amount
    (a whole season pushed back a week is one line, not ten)."""
    name: str
    kind: str
    labels: tuple[str, ...]
    old: str
    new: str
    days: int
    detected_on: str
    tmdb_id: int | None
    keys: tuple[str, ...]
    calendar: str | None = None

    @property
    def label(self) -> str:
        if self.kind == "movie" or not self.labels:
            return "Movie" if self.kind == "movie" else ""
        if len(self.labels) == 1:
            return self.labels[0]
        first, last = self.labels[0], self.labels[-1]
        same_season = first[:3] == last[:3]
        return f"{first}–{last[3:] if same_season else last} ({len(self.labels)} episodes)"

    @property
    def headline(self) -> str:
        n = abs(self.days)
        unit = "day" if n == 1 else "days"
        return f"Delayed {n} {unit}" if self.days > 0 else f"{n} {unit} earlier"


def group(changes: list[DateChange]) -> list[ChangeGroup]:
    buckets: dict[tuple, list[DateChange]] = defaultdict(list)
    for c in changes:
        buckets[(c.name, c.kind, c.days, c.detected_on)].append(c)
    out = []
    for (name, kind, days, detected), items in buckets.items():
        items.sort(key=lambda c: (c.old, c.label))
        out.append(ChangeGroup(
            name=name, kind=kind, labels=tuple(c.label for c in items if c.kind == "tv"),
            old=items[0].old, new=items[0].new, days=days, detected_on=detected,
            tmdb_id=items[0].tmdb_id, keys=tuple(c.key for c in items),
            calendar=items[0].calendar))
    return sorted(out, key=lambda g: (g.detected_on, g.new), reverse=True)


def store_path_for(data_file) -> Path:
    p = Path(data_file)
    return p.with_name(p.stem + ".date_watch.json")


class DateWatchStore:
    """``known`` (key -> TMDB ISO date) and recent ``events``."""

    def __init__(self, path) -> None:
        self.path = Path(path)
        self.known: dict[str, str] = {}
        self.events: list[dict] = []
        self.dirty = False
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.known = dict(raw.get("known") or {})
            self.events = list(raw.get("events") or [])
        except FileNotFoundError:
            pass
        except Exception as exc:  # a corrupt memory file must never break the calendar
            log.warning("Date watch file unreadable (%s); starting fresh.", exc)

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"known": self.known, "events": self.events},
                                  indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)
        self.dirty = False

    def observe(self, entries: dict[str, Entry], today: date) -> list[DateChange]:
        """Compare with what was seen last time; record and return the moves."""
        floor = (today - timedelta(days=RECENT_PAST_DAYS)).isoformat()
        ceiling = (today + timedelta(days=AHEAD_DAYS)).isoformat()
        found = []
        for key, entry in entries.items():
            before = self.known.get(key)
            if before == entry.tmdb:
                continue
            self.known[key] = entry.tmdb
            self.dirty = True
            if before is None:
                continue                      # first sighting: baseline only
            if max(before, entry.tmdb) < floor or min(before, entry.tmdb) > ceiling:
                continue
            shift = (date.fromisoformat(entry.shown) - date.fromisoformat(entry.tmdb)).days
            old_shown = (date.fromisoformat(before) + timedelta(days=shift)).isoformat()
            change = DateChange(key=key, name=entry.name, label=entry.label, kind=entry.kind,
                                old=old_shown, new=entry.shown, detected_on=today.isoformat(),
                                tmdb_id=entry.tmdb_id, calendar=entry.calendar)
            self.events.append(asdict(change))
            found.append(change)
        return found

    def prune(self, today: date) -> None:
        cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
        kept = [e for e in self.events if e.get("detected_on", "") >= cutoff]
        if len(kept) != len(self.events):
            self.events = kept
            self.dirty = True
        # Long-past dates can't become news again; forget them so the file
        # doesn't grow with every episode ever tracked.
        old = (today - timedelta(days=KEEP_DAYS * 2)).isoformat()
        stale = [k for k, v in self.known.items() if v < old]
        for k in stale:
            del self.known[k]
        self.dirty = self.dirty or bool(stale)

    def recent(self, today: date, days: int = 3) -> list[DateChange]:
        """Moves first seen in the last ``days`` days (1 = today), latest per key."""
        cutoff = (today - timedelta(days=max(1, days) - 1)).isoformat()
        latest: dict[str, DateChange] = {}
        for raw in self.events:
            if raw.get("detected_on", "") < cutoff:
                continue
            try:
                latest[raw["key"]] = DateChange(**raw)
            except (TypeError, KeyError):
                continue
        return [c for c in latest.values() if c.old != c.new]


def observe_schedule(data_file, tv_maps: dict, movie_maps: dict,
                     today: date | None = None, movie_dates: dict | None = None) -> list[DateChange]:
    """Snapshot the calendar's maps and record what moved (thread-safe)."""
    today = today or date.today()
    with FILE_LOCK:
        store = DateWatchStore(store_path_for(data_file))
        changes = store.observe(snapshot(tv_maps, movie_maps, movie_dates), today)
        store.prune(today)
        if store.dirty:
            store.save()
    for c in changes:
        log.info("Release date moved: %s %s %s -> %s", c.name, c.label, c.old, c.new)
    return changes


def recent_changes(data_file, today: date | None = None, days: int = 3) -> list[DateChange]:
    with FILE_LOCK:
        return DateWatchStore(store_path_for(data_file)).recent(today or date.today(), days)


def group_key(g: ChangeGroup) -> str:
    """Stable id of one toast line (what closing the toast remembers)."""
    return f"{g.name}|{g.new}|{g.days}|{g.detected_on}"
