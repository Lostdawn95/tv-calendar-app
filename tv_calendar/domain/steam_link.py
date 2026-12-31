"""Your linked Steam wishlist: the saved link and the calendar sync.

The link (profile you pasted, its SteamID64, whether sync is on) is kept in
``<data>.steam.json`` beside the data file, so it survives restarts and any
browser.

Sync puts wishlist games on the calendar as ordinary game rows:

* only games with an **exact** Steam date ("Feb 24, 2027") — "Q2 2027" or
  "To be announced" can't go on a day yet, and join once Steam names one;
* a game already on the calendar (same Steam store link, or same name) is
  never added twice. A same-name row you made yourself with no link is
  adopted: it gets the Steam link, so its date follows Steam from then on;
* when Steam **moves** a synced game's date, its calendar row moves too;
* Steam games dated before the current month are **cleared** from the
  calendar (``prune_past_games``, at every start and every sync), and the
  sync never adds a game dated before the current month — so a cleared game
  never comes back;
* nothing else is ever deleted — removing a game from your wishlist leaves the
  calendar alone (you may have bought it, or still want the date).

With auto-add on, every sync also feeds the release-date watch
(``season_watch.observe_steam``), which announces "Q3 2027 → Sep 14, 2027"
style news in the notification toast.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from ..infra.logging_setup import get_logger

log = get_logger(__name__)

_APP_IN_LINK = re.compile(r"store\.steampowered\.com/app/(\d+)", re.I)


def month_start(today: date) -> date:
    """The first day of the current month: older Steam games leave the calendar."""
    return today.replace(day=1)


def link_path_for(data_file) -> Path:
    p = Path(data_file)
    return p.with_name(p.stem + ".steam.json")


def load_link(data_file) -> dict:
    """``{"input", "steamid", "name", "sync"}``, or ``{}`` when not linked."""
    try:
        return json.loads(link_path_for(data_file).read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        return {}
    except Exception as exc:
        log.warning("Steam link file unreadable (%s); treating as unlinked.", exc)
        return {}


def save_link(data_file, link: dict) -> None:
    path = link_path_for(data_file)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(link, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def unlink(data_file) -> None:
    try:
        link_path_for(data_file).unlink()
    except FileNotFoundError:
        pass


@dataclass
class SyncResult:
    added: list[tuple[str, date]] = field(default_factory=list)
    moved: list[tuple[str, str, date]] = field(default_factory=list)   # name, old dd/mm/yyyy, new
    removed: list[str] = field(default_factory=list)                   # past games cleared
    events: list = field(default_factory=list)                         # release-date news

    @property
    def changed(self) -> bool:
        return bool(self.added or self.moved or self.removed)

    def summary(self) -> str:
        parts = []
        if self.added:
            parts.append(f"added {len(self.added)} game{'s' if len(self.added) != 1 else ''}")
        if self.moved:
            parts.append(f"moved {len(self.moved)} date{'s' if len(self.moved) != 1 else ''}")
        if self.removed:
            parts.append(f"cleared {len(self.removed)} past game{'s' if len(self.removed) != 1 else ''}")
        return ", ".join(parts)


def _ddmmyyyy(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def game_record(name: str, when: date, store_url: str) -> dict:
    """A calendar row exactly like a game added from the 🕹️ browser."""
    return {
        "Day": when.strftime("%A"), "Name": name, "TMDB ID": None, "Link": store_url,
        "Start date": _ddmmyyyy(when), "End date": _ddmmyyyy(when), "Watched": "",
        "Type": "game", "Anime": "not anime", "Updatable": "no", "ShiftOffset": 0,
    }


def appid_of(record: dict) -> int | None:
    m = _APP_IN_LINK.search(str(record.get("Link") or ""))
    return int(m.group(1)) if m else None


def _row_date(record: dict) -> date | None:
    try:
        return datetime.strptime(str(record.get("Start date") or "").strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def is_steam_game(record: dict) -> bool:
    return appid_of(record) is not None and str(record.get("Type") or "").lower() == "game"


def prune_past_games(records: list[dict], today: date) -> list[str]:
    """Remove (in place) Steam game rows dated before the current month;
    returns their names. Other rows are never touched."""
    cutoff = month_start(today)
    keep, removed = [], []
    for rec in records:
        when = _row_date(rec)
        if is_steam_game(rec) and when is not None and when < cutoff:
            removed.append(str(rec.get("Name")))
        else:
            keep.append(rec)
    if removed:
        records[:] = keep
    return removed


def apply_sync(records: list[dict], games, today: date) -> SyncResult:
    """Bring ``records`` (the shows list, edited in place) in line with ``games``."""
    result = SyncResult(removed=prune_past_games(records, today))
    cutoff = month_start(today)
    by_app: dict[int, dict] = {}
    by_name: dict[str, dict] = {}
    for rec in records:
        app = appid_of(rec)
        if app and app not in by_app:
            by_app[app] = rec
        key = str(rec.get("Name") or "").strip().lower()
        if key and key not in by_name:
            by_name[key] = rec

    for game in games:
        when = game.exact_date
        if when is None or when < cutoff:
            continue
        rec = by_app.get(game.appid)
        if rec is None:
            same_name = by_name.get(game.name.strip().lower())
            if same_name is not None:
                if appid_of(same_name) is None and not str(same_name.get("Link") or "").strip() \
                        and str(same_name.get("Type") or "").lower() == "game":
                    same_name["Link"] = game.store_url        # adopt your own row
                    rec = same_name
                else:
                    continue                                  # e.g. a TV show of the same name
        if rec is None:
            new = game_record(game.name, when, game.store_url)
            records.append(new)
            by_app[game.appid] = new
            by_name[game.name.strip().lower()] = new
            result.added.append((game.name, when))
            continue
        old = str(rec.get("Start date") or "").strip()
        if old != _ddmmyyyy(when):
            rec["Start date"] = rec["End date"] = _ddmmyyyy(when)
            rec["Day"] = when.strftime("%A")
            result.moved.append((str(rec.get("Name")), old, when))
    return result


def on_calendar(records: list[dict]) -> tuple[set[int], set[str]]:
    """Steam app ids and lower-cased names already on the calendar (for ✓ badges)."""
    apps = {a for a in (appid_of(r) for r in records) if a}
    names = {str(r.get("Name") or "").strip().lower() for r in records}
    return apps, names


def cleanup_past_games(repository, today: date | None = None) -> list[str]:
    """Start-up housekeeping, no network: clear Steam games dated before the
    current month, linked profile or not."""
    holder: dict = {}

    def change(records):
        holder["removed"] = prune_past_games(records, today or date.today())
        return bool(holder["removed"])

    repository.update_shows(change)
    removed = holder.get("removed") or []
    if removed:
        log.info("Cleared %d past Steam game(s) from the calendar: %s", len(removed), ", ".join(removed))
    return removed


def watch_release_dates(data_file, games, today: date, dates: bool = True, prices: bool = True) -> list:
    """Feed the release-date watch (``dates``) and the sale watch (``prices``);
    returns today's new announcements."""
    from .season_watch import editing

    events = []
    with editing(data_file, today) as store:
        for game in games:
            for on, observe in ((dates, store.observe_steam), (prices, store.observe_price)):
                event = observe(game, today) if on else None
                if event:
                    log.info("Steam watch: %s", event.message())
                    events.append(event)
    return events


def lowest_prices(data_file) -> dict[int, int]:
    from .season_watch import load_store

    try:
        return load_store(data_file).lowest_prices()
    except Exception:
        return {}


#: Bumped whenever a sync changed the calendar or found news; the page polls
#: it so a background sync redraws without a reload.
last_change = {"stamp": 0.0}


def sync_now(data_file, repository, today: date | None = None, games=None) -> SyncResult:
    """Fetch the linked wishlist (unless ``games`` given), then:

    * with Auto-add on: apply it to the calendar and watch release dates;
    * with ``STEAM_SALE_NOTIFY`` on (Auto-add on or off): watch prices.

    A no-op (empty result) when nothing is linked or neither applies.
    """
    from .. import config

    link = load_link(data_file)
    dates = bool(link.get("sync", True))
    prices = bool(getattr(config, "STEAM_SALE_NOTIFY", True))
    if not link.get("steamid") or not (dates or prices):
        return SyncResult()
    if games is None:
        from ..api.steam_wishlist import fetch_wishlist
        games = fetch_wishlist(link["steamid"])
    today = today or date.today()
    result = SyncResult()
    if dates:
        holder: dict = {}

        def change(records):
            holder["result"] = apply_sync(records, games, today)
            return holder["result"].changed

        repository.update_shows(change)
        result = holder.get("result") or SyncResult()
    try:
        result.events = watch_release_dates(data_file, games, today, dates=dates, prices=prices)
    except Exception as exc:
        log.warning("Steam watch skipped: %s", exc)
    if result.changed or result.events:
        import time

        last_change["stamp"] = time.time()
    if result.changed:
        log.info("Steam wishlist sync: %s.", result.summary())
    return result
