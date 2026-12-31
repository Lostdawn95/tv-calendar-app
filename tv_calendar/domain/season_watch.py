"""New-season watch: notice when TMDB adds a season or dates its premiere.

The startup air-date refresh (``excel.service.update_excel_with_air_dates``)
already moves an updatable show's ``Start date`` to its newest dated season,
which is what puts e.g. Daredevil season 3 on the calendar. This module
remembers, per show, the newest season number and its premiere seen last time,
and turns a change into an announcement for the "new season" toast:

* ``new_season``    – TMDB now lists a higher season ("Season 3 added").
* ``date_set``      – the newest season had no date and now has one.
* ``date_changed``  – its premiere moved to another date.

The very first observation of a show is only recorded (a baseline), so the
feature never greets you with an announcement for every show you track.

It also watches the unreleased games on your linked 🎮 Steam wishlist
(``observe_steam``, fed by the wishlist sync in ``domain/steam_link.py``) and
announces, per game:

* ``steam_dated``   – "Q3 2027" / "To be announced" became an exact day;
* ``steam_moved``   – the exact day changed;
* ``steam_delayed`` – an exact day went back to a rough one ("2028").

Games already out are not watched for dates. Separately, ``observe_price``
announces ``steam_sale`` when a wishlisted game's sale starts (any game,
released or not), noting when it's the lowest price seen.

State lives in a small JSON file beside the data file (``<data>.season_watch.json``)
so each data file — including the copies tests use — keeps its own memory.
"""
from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

from ..infra.logging_setup import get_logger

log = get_logger(__name__)

#: Announcements older than this are dropped from the file.
KEEP_DAYS = 30
#: A date edit on a season that premiered longer ago than this is TMDB
#: housekeeping, not news.
RECENT_PAST_DAYS = 7

NEW_SEASON, DATE_SET, DATE_CHANGED = "new_season", "date_set", "date_changed"
STEAM_DATED, STEAM_MOVED, STEAM_DELAYED = "steam_dated", "steam_moved", "steam_delayed"
STEAM_SALE = "steam_sale"
#: A show's TMDB status changed (``observe_status``): cancelled, finished, or
#: back after it had ended / been cancelled.
STATUS_CANCELED, STATUS_ENDED, STATUS_REVIVED = "status_canceled", "status_ended", "status_revived"
STATUS_KINDS = (STATUS_CANCELED, STATUS_ENDED, STATUS_REVIVED)
#: TMDB statuses of a show that still has more coming / that has stopped.
_RUNNING = {"Returning Series", "In Production", "Planned", "Pilot"}
_OVER = {"Ended", "Canceled"}

#: One process-wide lock for the memory file: the air-date refresh and the
#: Steam sync can run at the same time, and each rewrites the whole file.
FILE_LOCK = threading.RLock()


def _short(iso: str | None) -> str:
    return date.fromisoformat(iso).strftime("%b %d, %Y").replace(" 0", " ") if iso else ""


def _long(d: date) -> str:
    return d.strftime("%a, %b %d, %Y").replace(" 0", " ")


@dataclass(frozen=True)
class SeasonEvent:
    show_id: str
    name: str
    season: int
    kind: str                    # NEW_SEASON | DATE_SET | DATE_CHANGED
    premiere: str | None         # ISO date as shown on the calendar, or None (TBA)
    previous: str | None         # previous ISO premiere (DATE_CHANGED), else None
    detected_on: str             # ISO date the change was first seen
    tmdb_id: int | None = None
    # Steam games only:
    url: str | None = None               # store page
    label: str | None = None             # Steam's wording now ("2028") / sale price
    previous_label: str | None = None    # ... and before ("Q3 2027") / full price
    note: str | None = None              # extra detail ("lowest price seen · until Jan 5")

    @property
    def premiere_date(self) -> date | None:
        return date.fromisoformat(self.premiere) if self.premiere else None

    @property
    def is_steam(self) -> bool:
        return self.kind.startswith("steam_")

    @property
    def is_status(self) -> bool:
        return self.kind in STATUS_KINDS

    def headline(self) -> str:
        if self.kind == STATUS_CANCELED:
            return "Cancelled"
        if self.kind == STATUS_ENDED:
            return "Series ended"
        if self.kind == STATUS_REVIVED:
            return "Renewed"
        if self.kind == STEAM_DATED:
            return "Release date announced"
        if self.kind == STEAM_MOVED:
            return "Release date moved"
        if self.kind == STEAM_DELAYED:
            return "Delayed"
        if self.kind == STEAM_SALE:
            return "On sale"
        if self.kind == NEW_SEASON:
            return f"Season {self.season} added"
        if self.kind == DATE_SET:
            return f"Season {self.season} premiere date set"
        return f"Season {self.season} premiere moved"

    def when_text(self) -> str:
        if self.kind == STATUS_CANCELED:
            return f"Season {self.season} was its last" if self.season else "No more seasons are coming"
        if self.kind == STATUS_ENDED:
            n = self.season
            return f"Finished after {n} season{'s' if n != 1 else ''}" if n else "No more seasons are coming"
        if self.kind == STATUS_REVIVED:
            was = "cancelled" if self.previous_label == "Canceled" else "ended"
            return f"Back after it {'was ' if was == 'cancelled' else ''}{was}"
        d = self.premiere_date
        if self.kind == STEAM_SALE:
            text = f"{self.label} (was {self.previous_label})" if self.previous_label else str(self.label)
            return f"{text} · {self.note}" if self.note else text
        if self.is_steam:
            was = self.previous_label or _short(self.previous)
            if self.kind == STEAM_DELAYED:
                text = f"Now {self.label or 'to be announced'}"
            else:
                text = f"Comes out {_long(d)}" if d else ""
            return f"{text} (was {was})" if was else text
        if d is None:
            return "Premiere date TBA"
        text = f"Premieres {d.strftime('%a, %b %d, %Y').replace(' 0', ' ')}"
        if self.kind == DATE_CHANGED and self.previous:
            old = date.fromisoformat(self.previous)
            text += f" (was {old.strftime('%b %d').replace(' 0', ' ')})"
        return text

    def message(self) -> str:
        """One-line form, e.g. for logs: 'Daredevil: Born Again — Season 3 added · Premieres …'."""
        return f"{self.name} — {self.headline()} · {self.when_text()}"


def store_path_for(data_file: str | os.PathLike) -> Path:
    p = Path(data_file)
    return p.with_name(p.stem + ".season_watch.json")


class SeasonWatchStore:
    """The JSON memory: ``known`` (per show) and recent ``events``."""

    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.known: dict[str, dict] = {}
        self.events: list[dict] = []
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.known = dict(raw.get("known") or {})
            self.events = list(raw.get("events") or [])
        except FileNotFoundError:
            pass
        except Exception as exc:  # a corrupt memory file must never break a refresh
            log.warning("Season watch file unreadable (%s); starting fresh.", exc)

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"known": self.known, "events": self.events},
                                  indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    # ------------------------------------------------------------------
    def observe(self, show_id: str, name: str, season: int | None,
                premiere: date | None, today: date, tmdb_id: int | None = None) -> SeasonEvent | None:
        """Record what TMDB says now; return an announcement if it is news."""
        if not show_id or not season:
            return None
        iso = premiere.isoformat() if premiere else None
        with self._lock:
            prev = self.known.get(show_id)
            self.known[show_id] = {"season": int(season), "premiere": iso, "name": name}
            if prev is None:
                return None  # first sighting: baseline only

            prev_season = int(prev.get("season") or 0)
            prev_iso = prev.get("premiere")
            kind = previous = None
            if season > prev_season:
                kind = NEW_SEASON
            elif season == prev_season and iso and iso != prev_iso:
                if premiere < today - timedelta(days=RECENT_PAST_DAYS):
                    return None
                kind, previous = (DATE_SET, None) if not prev_iso else (DATE_CHANGED, prev_iso)
            if kind is None:
                return None

            event = SeasonEvent(show_id=show_id, name=name, season=int(season), kind=kind,
                                premiere=iso, previous=previous,
                                detected_on=today.isoformat(), tmdb_id=tmdb_id)
            self.events.append(asdict(event))
            return event

    def observe_status(self, show_id: str, name: str, status: str | None, today: date,
                       tmdb_id: int | None = None, seasons: int | None = None) -> SeasonEvent | None:
        """Record a tracked show's TMDB status ("Returning Series", "Ended",
        "Canceled", ...); announce a cancellation, an ending, or a show coming
        back. The first sighting is only a baseline."""
        if not show_id or not status:
            return None
        key = f"status-{show_id}"
        with self._lock:
            prev = self.known.get(key)
            self.known[key] = {"status": status, "name": name}
            before = (prev or {}).get("status")
            if prev is None or before == status:
                return None
            if status == "Canceled":
                kind = STATUS_CANCELED
            elif status == "Ended" and before != "Canceled":   # TMDB often tidies one into the other
                kind = STATUS_ENDED
            elif status in _RUNNING and before in _OVER:
                kind = STATUS_REVIVED
            else:
                return None
            event = SeasonEvent(show_id=show_id, name=name, season=int(seasons or 0), kind=kind,
                                premiere=None, previous=None, detected_on=today.isoformat(),
                                tmdb_id=tmdb_id, label=status, previous_label=before)
            self.events.append(asdict(event))
            return event

    def observe_steam(self, game, today: date) -> SeasonEvent | None:
        """Record what Steam says about an unreleased wishlisted game now (a
        :class:`~tv_calendar.api.steam_wishlist.WishlistGame`); return an
        announcement if its release date is news. Released games are not
        watched (and are forgotten)."""
        key = f"steam-{game.appid}"
        if game.is_released:
            with self._lock:
                self.known.pop(key, None)
            return None
        when = game.release_date
        now = {"precision": game.precision, "date": when.isoformat() if when else None,
               "label": game.label, "name": game.name}
        with self._lock:
            prev = self.known.get(key)
            self.known[key] = now
            if prev is None:
                return None                                   # newly wishlisted: baseline
            was_exact = prev.get("precision") == "full"
            kind = previous = previous_label = None
            if game.precision == "full":
                if not was_exact:
                    kind, previous_label = STEAM_DATED, prev.get("label")
                elif now["date"] != prev.get("date"):
                    kind, previous = STEAM_MOVED, prev.get("date")
            elif was_exact:
                kind, previous = STEAM_DELAYED, prev.get("date")
            if kind is None:
                return None
            if kind != STEAM_DELAYED and when and when < today - timedelta(days=RECENT_PAST_DAYS):
                return None
            event = SeasonEvent(
                show_id=key, name=game.name, season=0, kind=kind,
                premiere=now["date"] if kind != STEAM_DELAYED else None, previous=previous,
                detected_on=today.isoformat(), url=game.store_url,
                label=game.label if kind == STEAM_DELAYED else None, previous_label=previous_label)
            self.events.append(asdict(event))
            return event

    def observe_price(self, game, today: date) -> SeasonEvent | None:
        """Record a wishlisted game's price; announce a sale that just started."""
        if game.price_cents is None:
            return None
        key = f"price-{game.appid}"
        with self._lock:
            prev = self.known.get(key)
            low = min(int(prev.get("low", game.price_cents)), game.price_cents) if prev else game.price_cents
            self.known[key] = {"low": low, "sale": game.discount_pct, "name": game.name}
            if prev is None or not game.on_sale or int(prev.get("sale") or 0) > 0:
                return None             # baseline, not on sale, or the same sale continuing
            notes = []
            if game.price_cents <= int(prev.get("low", game.price_cents)):
                notes.append("lowest price seen")
            if game.sale_end:
                notes.append(f"until {game.sale_end.strftime('%b %d').replace(' 0', ' ')}")
            event = SeasonEvent(
                show_id=f"steam-{game.appid}", name=game.name, season=0, kind=STEAM_SALE,
                premiere=None, previous=None, detected_on=today.isoformat(), url=game.store_url,
                label=f"−{game.discount_pct}% · {game.price_text}", previous_label=game.original_text,
                note=" · ".join(notes) or None)
            self.events.append(asdict(event))
            return event

    def lowest_prices(self) -> dict[int, int]:
        """appid -> lowest price seen (cents), for the wishlist cards."""
        out = {}
        for key, value in self.known.items():
            if key.startswith("price-"):
                try:
                    out[int(key[6:])] = int(value.get("low"))
                except (TypeError, ValueError):
                    pass
        return out

    def prune(self, today: date) -> None:
        cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
        with self._lock:
            self.events = [e for e in self.events if e.get("detected_on", "") >= cutoff]

    def recent(self, today: date, days: int = 1) -> list[SeasonEvent]:
        """Announcements first seen in the last ``days`` days (1 = today only),
        newest first, one per show+season (the latest wins)."""
        cutoff = (today - timedelta(days=days - 1)).isoformat()
        latest: dict[tuple, SeasonEvent] = {}
        for raw in self.events:
            if raw.get("detected_on", "") < cutoff:
                continue
            try:
                ev = SeasonEvent(**raw)
            except TypeError:
                continue
            bucket = "sale" if ev.kind == STEAM_SALE else "status" if ev.is_status else "season"
            latest[(ev.show_id, ev.season, bucket)] = ev
        return sorted(latest.values(), key=lambda e: (e.detected_on, e.name), reverse=True)


def load_store(data_file) -> SeasonWatchStore:
    return SeasonWatchStore(store_path_for(data_file))


@contextmanager
def editing(data_file, today: date | None = None):
    """Load the memory, let the caller observe, then prune and save — all
    under :data:`FILE_LOCK`, so two writers never lose each other's changes."""
    with FILE_LOCK:
        store = load_store(data_file)
        yield store
        store.prune(today or date.today())
        store.save()
