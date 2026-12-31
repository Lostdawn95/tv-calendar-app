"""🎁 Free games & 🔥 deals: checked in the background, new finds sent to Telegram.

* Every ``GAME_DEALS_MINUTES`` (and on the widget's 🔄) it reads Epic's free
  games, Steam's free-to-keep offers and Steam's top sellers on sale
  (:mod:`tv_calendar.api.game_deals`).
* Something new — a giveaway not seen before, or a top seller that reached
  the widget's "% off" (or went deeper, or came back after a week away) — is
  sent as one Telegram message to your bot chat, with a Claim / Store link
  per line. A failed send is retried at the next check.
* The lists, what was already announced, what you marked claimed and the
  "% off" are kept in ``<data>.deals.json``, so nothing is announced twice
  across restarts.

Only the PC app's ``main()`` starts the loop and allows pings: tests, tools and
the phone app (which call ``create_app``) never message anyone.
"""
from __future__ import annotations

import html
import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path

from .. import config
from ..api import game_deals as api
from ..api.game_deals import Deal, FreeGame

log = logging.getLogger(__name__)

FILE_LOCK = threading.Lock()      # the JSON file (shutdown waits on it)
_LOCK = threading.Lock()          # the in-memory state
_CHECK_LOCK = threading.Lock()    # one check at a time

FLOOR = 50              # deals at this much off or more are kept, so the "% off" can change instantly
REPEAT_DAYS = 7         # a deal that disappears this long and comes back is announced again
FORGET_DAYS = 60        # announcements older than this are forgotten
NEWS_KEPT = 300
DEALS_IN_MESSAGE = 15
DISCOUNTS = (50, 60, 70, 75, 80, 85, 90)


def store_path(data_file: str | os.PathLike | None = None) -> Path:
    p = Path(data_file or config.DATA_FILE)
    return p.with_name(p.stem + ".deals.json")


class _State:
    def __init__(self) -> None:
        self.loaded_for: str | None = None
        self.data: dict = {}
        self.version = 0
        self.running = False
        self.requested = False          # 🔄 pressed, check not finished yet
        self.pings = False              # set by start_thread (the PC app only)
        self.wake = threading.Event()
        self.started = False


_state = _State()


def _empty() -> dict:
    return {"checked_at": None, "free": [], "upcoming": [], "deals": [], "errors": {},
            "notified": {}, "claimed": [], "min_discount": None, "news": []}


def _ensure_loaded() -> None:
    path = str(store_path())
    if _state.loaded_for == path:
        return
    with _LOCK:
        if _state.loaded_for == path:
            return
        _state.loaded_for = path
        _state.data = _empty()
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                _state.data.update(raw)
        except FileNotFoundError:
            pass
        except Exception as exc:  # a broken file must never stop the app
            log.warning("🎁 Deals file unreadable (%s); starting fresh.", exc)


def _save() -> None:
    path = store_path()
    with FILE_LOCK:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(_state.data, ensure_ascii=False, separators=(",", ":")),
                       encoding="utf-8")
        os.replace(tmp, path)


# ---------------------------------------------------------------------------
# What the widget reads
# ---------------------------------------------------------------------------
@dataclass
class Snapshot:
    free: list[FreeGame] = field(default_factory=list)       # free now, games first
    upcoming: list[FreeGame] = field(default_factory=list)   # free next on Epic
    deals: list[Deal] = field(default_factory=list)          # at min_discount or more
    min_discount: int = 75
    checked_at: datetime | None = None
    errors: dict = field(default_factory=dict)
    claimed: set = field(default_factory=set)
    running: bool = False
    pings: bool = False

    @property
    def free_games(self) -> list[FreeGame]:
        return [g for g in self.free if g.kind == "game"]

    @property
    def free_dlc(self) -> list[FreeGame]:
        return [g for g in self.free if g.kind != "game"]


def min_discount() -> int:
    _ensure_loaded()
    value = _state.data.get("min_discount")
    if value is None:
        value = getattr(config, "GAME_DEALS_MIN_DISCOUNT", 75)
    try:
        return max(FLOOR, min(99, int(value)))
    except (TypeError, ValueError):
        return 75


def snapshot(now: float | None = None) -> Snapshot:
    _ensure_loaded()
    now = time.time() if now is None else now
    d = _state.data
    floor = min_discount()

    def live(g: FreeGame) -> bool:
        return not g.ends or g.ends > now

    free = [g for g in map(FreeGame.from_json, d.get("free") or []) if live(g)]
    upcoming = [g for g in map(FreeGame.from_json, d.get("upcoming") or []) if live(g)]
    deals = [x for x in map(Deal.from_json, d.get("deals") or []) if x.discount >= floor]
    checked = None
    try:
        checked = datetime.fromisoformat(d["checked_at"]) if d.get("checked_at") else None
    except ValueError:
        pass
    return Snapshot(free=free, upcoming=upcoming, deals=deals, min_discount=floor,
                    checked_at=checked, errors=dict(d.get("errors") or {}),
                    claimed=set(d.get("claimed") or []),
                    running=_state.running or _state.requested,
                    pings=pings_ready())


def version() -> int:
    return _state.version


def telegram_ready() -> bool:
    return bool(getattr(config, "TELEGRAM_BOT_TOKEN", "") and getattr(config, "TELEGRAM_CHAT_ID", ""))


def pings_ready() -> bool:
    return bool(_state.pings and getattr(config, "GAME_DEALS_TELEGRAM", True) and telegram_ready())


def set_min_discount(value) -> int:
    _ensure_loaded()
    try:
        value = max(FLOOR, min(99, int(value)))
    except (TypeError, ValueError):
        return min_discount()
    with _LOCK:
        _state.data["min_discount"] = value
        _state.version += 1
    _save()
    return value


def toggle_claimed(key: str) -> bool:
    """Mark / unmark a giveaway as claimed. Returns the new state."""
    _ensure_loaded()
    with _LOCK:
        claimed = list(_state.data.get("claimed") or [])
        now_claimed = key not in claimed
        claimed = claimed + [key] if now_claimed else [k for k in claimed if k != key]
        _state.data["claimed"] = claimed[-200:]
        _state.version += 1
    _save()
    return now_claimed


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------
def _country() -> str:
    return str(getattr(config, "STEAM_COUNTRY", "US") or "US").upper()


def _default_fetchers() -> dict:
    country = _country()
    top = int(getattr(config, "GAME_DEALS_TOP", 200) or 200)
    return {
        "epic": lambda: api.epic_free(country),
        "steam_free": lambda: api.steam_free(country),
        "steam_deals": lambda: api.steam_deals(country, top, FLOOR),
        "lows": lambda appids, known: api.price_lows(appids, known),
    }


def _warm_time_to_beat(free, deals) -> None:
    """⏱ Look up how long the listed games take to beat, so the widget has it."""
    from . import time_to_beat
    steam = [x.appid for x in deals if x.appid]
    names = []
    for g in free:
        if g.kind == "game":
            k = g.ttb_key
            steam += [k["steam"]] if "steam" in k else []
            names += [k["name"]] if "name" in k else []
    time_to_beat.ensure(steam=steam, names=names, budget=30)


def _with_lows(deals: list[Deal], fetch, known: dict, errors: dict,
               before: list[Deal] = ()) -> list[Deal]:
    """Tag each deal with its 🏆 all-time-low status. A deal CheapShark gave
    nothing for this time (unreachable, or its id not looked up yet) keeps
    the status it had last check, if the price hasn't changed since."""
    if fetch is None or not deals:
        return deals
    try:
        lows = fetch([x.appid for x in deals if x.appid], known)
    except Exception as exc:
        errors["lows"] = str(exc)[:200]
        lows = {}
    old = {x.key: x for x in before or ()}
    out = []
    for x in deals:
        status = lows.get(x.appid)
        prev = old.get(x.key)
        if status is not None:
            x = replace(x, lowest=status[0], low_price=status[1], low_date=status[2])
        elif prev is not None and prev.low_price and prev.price == x.price:
            x = replace(x, lowest=prev.lowest, low_price=prev.low_price, low_date=prev.low_date)
        out.append(x)
    return out


def _fresh(rec: dict | None, today: date) -> bool:
    try:
        return rec is not None and (today - date.fromisoformat(rec["last"])).days <= REPEAT_DAYS
    except (KeyError, TypeError, ValueError):
        return False


def find_new(free: list[FreeGame], deals: list[Deal], notified: dict, floor: int,
             today: date, include_dlc: bool = False) -> tuple[list[FreeGame], list[Deal]]:
    """Which giveaways and deals haven't been announced yet."""
    new_free = [g for g in free if (g.kind == "game" or include_dlc)
                and f"free|{g.key}" not in notified]
    new_deals = []
    for d in deals:
        if d.discount < floor:
            continue
        rec = notified.get(f"deal|{d.key}")
        if (not _fresh(rec, today) or d.discount > int(rec.get("pct", 0))
                or (d.lowest == "new" and not rec.get("low"))):
            new_deals.append(d)
    return new_free, new_deals


def _remember(notified: dict, free, deals, floor: int, today: date) -> None:
    """Note today against everything on show (so a running deal stays 'known')."""
    iso = today.isoformat()
    for g in free:
        rec = notified.setdefault(f"free|{g.key}", {"first": iso})
        rec["last"] = iso
    for d in deals:
        if d.discount < floor:
            continue
        rec = notified.get(f"deal|{d.key}")
        if rec is None or not _fresh(rec, today) or d.discount > int(rec.get("pct", 0)):
            rec = {"first": iso, "pct": d.discount}
        rec["last"] = iso
        if d.lowest == "new":
            rec["low"] = True
        notified[f"deal|{d.key}"] = rec


def message(new_free: list[FreeGame], new_deals: list[Deal], floor: int) -> str:
    """The Telegram message (HTML) for a batch of news."""
    e = html.escape
    lines: list[str] = []
    games = [g for g in new_free if g.kind == "game"]
    extras = [g for g in new_free if g.kind != "game"]
    for title, items in (("🎁 <b>Free to keep</b>", games), ("🧩 <b>Free DLC / add-ons</b>", extras)):
        if not items:
            continue
        lines.append(title)
        for g in items:
            store = "Epic" if g.store == "epic" else "Steam"
            until = f" · until {e(g.until)}" if g.until else ""
            lines.append(f"• <b>{e(g.title)}</b> ({store}{until}) — <a href=\"{e(g.url)}\">Claim</a>")
        lines.append("")
    if new_deals:
        lines.append(f"🔥 <b>Steam top sellers at {floor}%+ off</b>")
        for d in sorted(new_deals, key=lambda x: x.rank)[:DEALS_IN_MESSAGE]:
            review = f" · 👍 {d.review_pct}%" if d.review_pct else ""
            was = f" (was {e(d.original)})" if d.original else ""
            low = {"new": " · 🏆 <b>new lowest price!</b>", "match": " · 🏆 lowest price ever"}.get(d.lowest, "")
            lines.append(f"• <b>{e(d.title)}</b> −{d.discount}% {e(d.price)}{was}{review}{low}"
                         f" — <a href=\"{e(d.url)}\">Store</a>")
        more = len(new_deals) - DEALS_IN_MESSAGE
        if more > 0:
            lines.append(f"… and <a href=\"{api.STEAM_DEALS_PAGE}\">{more} more</a> in the 🎁 widget")
    return "\n".join(lines).strip()


def _send(text: str) -> bool:
    from . import telegram
    try:
        telegram.send_message(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID, text)
        return True
    except Exception as exc:   # already token-masked by telegram._call
        log.warning("🎁 Telegram ping failed (will retry next check): %s", exc)
        return False


def check_now(fetchers: dict | None = None, today: date | None = None,
              send=None) -> tuple[list[FreeGame], list[Deal]]:
    """Fetch, store, and announce what's new. Returns the new (announced) items."""
    _ensure_loaded()
    fetchers = fetchers or _default_fetchers()
    today = today or date.today()
    with _CHECK_LOCK:
        _state.running = True
        try:
            return _check(fetchers, today, send)
        finally:
            _state.running = _state.requested = False
            _state.version += 1


def _check(fetchers: dict, today: date, send) -> tuple[list[FreeGame], list[Deal]]:
    d = _state.data
    errors: dict = {}
    free: list[FreeGame] = [FreeGame.from_json(g) for g in d.get("free") or []]
    upcoming: list[FreeGame] = [FreeGame.from_json(g) for g in d.get("upcoming") or []]
    deals: list[Deal] = [Deal.from_json(x) for x in d.get("deals") or []]
    before = list(deals)

    epic_now = [g for g in free if g.store == "epic"]
    steam_now = [g for g in free if g.store == "steam"]
    try:
        epic_now, upcoming = fetchers["epic"]()
    except Exception as exc:
        errors["epic"] = str(exc)[:200]
    try:
        steam_now = fetchers["steam_free"]()
    except Exception as exc:
        errors["steam_free"] = str(exc)[:200]
    try:
        deals = fetchers["steam_deals"]()
    except Exception as exc:
        errors["steam_deals"] = str(exc)[:200]
    known_ids = dict(d.get("cheapshark") or {})
    deals = _with_lows(deals, fetchers.get("lows"), known_ids, errors, before)
    for name, err in errors.items():
        log.warning("🎁 %s check failed: %s", name, err)
    _warm_time_to_beat(list(epic_now) + list(steam_now), deals)

    free = sorted(list(epic_now) + list(steam_now),
                  key=lambda g: (g.kind != "game", g.ends or 9e12))
    floor = min_discount()
    notified = dict(d.get("notified") or {})
    new_free, new_deals = find_new(free, deals, notified, floor, today,
                                   bool(getattr(config, "GAME_DEALS_FREE_DLC", False)))

    sent_ok = True
    if (new_free or new_deals):
        sender = send if send is not None else (_send if pings_ready() else None)
        if sender is not None:
            sent_ok = bool(sender(message(new_free, new_deals, floor)))

    if sent_ok:
        _remember(notified, free, deals, floor, today)
        news = list(d.get("news") or [])
        iso = today.isoformat()
        for g in new_free:
            news.append({"day": iso, "kind": "free", "key": g.key, "title": g.title,
                         "detail": f"Free on {'Epic' if g.store == 'epic' else 'Steam'}"
                                   + (f" until {g.until}" if g.until else ""),
                         "url": g.url, "image": g.image, "ends": g.ends})
        for x in new_deals:
            news.append({"day": iso, "kind": "deal", "key": x.key, "title": x.title,
                         "detail": f"−{x.discount}% · {x.price}"
                                   + (f" (was {x.original})" if x.original else ""),
                         "url": x.url, "image": x.image})
        d["news"] = news[-NEWS_KEPT:]
    else:
        new_free, new_deals = [], []

    cutoff = today - timedelta(days=FORGET_DAYS)
    notified = {k: v for k, v in notified.items()
                if str(v.get("last", "")) >= cutoff.isoformat()}

    with _LOCK:
        d.update({
            "checked_at": datetime.now().isoformat(timespec="seconds"),
            "free": [g.to_json() for g in free],
            "upcoming": [g.to_json() for g in upcoming],
            "deals": [x.to_json() for x in deals],
            "errors": errors, "notified": notified, "cheapshark": known_ids,
        })
    try:
        _save()
    except Exception as exc:
        log.warning("🎁 Deals file not saved: %s", exc)
    log.info("🎁 Deals checked: %d free, %d upcoming, %d deals ≥%d%%, %d new.",
             len(free), len(upcoming), sum(1 for x in deals if x.discount >= floor), floor,
             len(new_free) + len(new_deals))
    return new_free, new_deals


def news_items(data_file=None, today: date | None = None, days: int = 30,
               now: float | None = None) -> list[dict]:
    """Announced finds of the last ``days`` days (for 🔔 Updates), read-only.

    Free games get ``"ended": True`` once the offer is over: past the end
    time stored with the news, or (news saved before that was kept) no longer
    in the free lists the later checks wrote, which drop ended offers."""
    today = today or date.today()
    now = time.time() if now is None else now
    try:
        raw = json.loads(store_path(data_file).read_text(encoding="utf-8"))
    except Exception:
        return []
    cutoff = (today - timedelta(days=days)).isoformat()
    listed = (raw.get("free") or []) + (raw.get("upcoming") or [])
    # News saved before pictures were kept borrow one from the stored lists.
    art = {str(x.get("key")): x.get("image") for x in listed + (raw.get("deals") or [])}
    ends = {str(x.get("key")): float(x.get("ends") or 0) for x in listed}
    out = []
    for n in raw.get("news") or []:
        if str(n.get("day", "")) < cutoff:
            continue
        item = {**n, "image": n.get("image") or art.get(str(n.get("key"))) or ""}
        if n.get("kind") == "free":
            key = str(n.get("key"))
            end = float(n.get("ends") or ends.get(key) or 0)
            item["ended"] = bool(end and end <= now) or (not n.get("ends") and key not in ends)
        out.append(item)
    return out


# ---------------------------------------------------------------------------
# Background loop (PC app only)
# ---------------------------------------------------------------------------
def request_check() -> None:
    _state.requested = True
    if _state.started:
        _state.wake.set()
    else:
        threading.Thread(target=_check_safely, name="game-deals-once", daemon=True).start()


def _check_safely() -> None:
    try:
        check_now()
    except Exception as exc:
        log.warning("🎁 Deals check failed: %s", exc)


def start_thread(data_ready: threading.Event | None = None, first_delay: float = 20) -> None:
    if not getattr(config, "GAME_DEALS", True) or _state.started:
        return
    _state.started = True
    _state.pings = True
    minutes = max(5, int(getattr(config, "GAME_DEALS_MINUTES", 60) or 60))

    def loop():
        if data_ready is not None:
            data_ready.wait(timeout=300)
        time.sleep(first_delay)
        while True:
            _state.wake.clear()
            _check_safely()
            _state.wake.wait(timeout=minutes * 60)

    threading.Thread(target=loop, name="game-deals", daemon=True).start()


def reset_for_tests() -> None:
    global _state
    _state = _State()
