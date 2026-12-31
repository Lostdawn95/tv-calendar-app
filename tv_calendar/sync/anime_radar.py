"""📡 Anime radar memory: what changed since the last look, and the pings.

Every few hours while the PC app runs (and whenever the 🌸 panel is opened)
the AniList radar is compared with what was seen before:

* 🆕 **Just announced**: a title AniList didn't have before (newer than any
  entry seen so far), if it's big (its own fans, or the show it continues)
  or continues a show on your calendar;
* 📅 **Date announced**: a big upcoming title got a (more precise) date;
* ▶ **New trailer**: a big upcoming title got a new trailer.

Each change is shown as a badge in the 🌸 panel, listed in 🔔 Updates and
sent once to your Telegram bot chat, together with headlines about shows you
watch. The first run only takes a snapshot (no flood of "new" pings).

State lives in ``<data>.anime_radar.json``.
"""
from __future__ import annotations

import html
import json
import logging
import os
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from .. import config

log = logging.getLogger(__name__)

FILE_LOCK = threading.Lock()
_LOCK = threading.Lock()

#: Clout (AniList members of the title or of the show it continues) that
#: makes a change worth a badge and a ping.
NOTABLE_CLOUT = 15000
EVENTS_KEPT_DAYS = 90
#: Changes shown as badges in the panel for this long.
BADGE_DAYS = 14
#: Older changes are not pinged (e.g. after Telegram was switched on later).
PING_DAYS = 3
SEEN_KEPT_DAYS = 240

NEW, DATED, TRAILER, ADDED = "new", "date", "trailer", "added"
KIND_ICON = {NEW: "🆕", DATED: "📅", TRAILER: "▶", ADDED: "✅"}
KIND_HEADLINE = {NEW: "Just announced", DATED: "Date announced", TRAILER: "New trailer",
                 ADDED: "Got a date · added to your calendar"}

#: When a background change last wrote the calendar (the page redraws on it).
last_change = {"stamp": 0.0}


def store_path(data_file=None) -> Path:
    p = Path(data_file or config.DATA_FILE)
    return p.with_name(p.stem + ".anime_radar.json")


class _State:
    def __init__(self) -> None:
        self.pings = False
        self.started = False


_state = _State()


def _empty() -> dict:
    return {"baseline": "", "max_id": 0, "seen": {}, "events": [], "notified": [], "news_sent": [], "tracked": {}}


def _load(data_file=None) -> dict:
    try:
        raw = json.loads(store_path(data_file).read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            data = _empty()
            data.update({k: raw[k] for k in data if k in raw})
            return data
    except FileNotFoundError:
        pass
    except Exception as exc:
        log.warning("📡 Radar file unreadable (%s); starting fresh.", exc)
    return _empty()


def _save(data: dict, data_file=None) -> None:
    path = store_path(data_file)
    with FILE_LOCK:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)


def _precision(key: str) -> int:
    """'' < '2027' < 'fall-2027' < '2027-10' < '2027-10-01'."""
    if not key:
        return 0
    if "-" in key and not key[0].isdigit():
        return 2
    return {4: 1, 7: 3, 10: 4}.get(len(key), 1)


def yours_for(entry, watchlist) -> str | None:
    """The show on your calendar ``entry`` continues (or is), if any."""
    if watchlist is None:
        return None
    find_series = getattr(watchlist, "find_series", None)
    # AniList's prequel link is strong evidence: match those loosely.
    for title in [t for t, _ in entry.prequels]:
        found = (find_series(title) if find_series else None) or watchlist.find(title)
        if found is not None:
            return getattr(found, "name", None) or title
    # Its own title only counts when it really is that show plus more words
    # ("Sakamoto Days Season 2"), not when only "The" differs ("THE ONE
    # PIECE", the remake, is not "One Piece").
    strict = getattr(watchlist, "find_series_exact", None)
    for title in (entry.title, entry.alt_title):
        if not title:
            continue
        found = strict(title) if strict else ((find_series(title) if find_series else None) or watchlist.find(title))
        if found is not None:
            from ..domain.watchlist import same_start
            if same_start(title, getattr(found, "name", "")) == "same":
                continue                      # the title itself is on the calendar: ✓, not "continues"
            return getattr(found, "name", None) or title
    return None


def notable(entry, yours: str | None) -> bool:
    return bool(yours) or entry.clout >= NOTABLE_CLOUT


def observe(radar, watchlist=None, today: date | None = None, data_file=None) -> list[dict]:
    """Compare the radar with the last snapshot; record and return the changes."""
    today = today or date.today()
    iso = today.isoformat()
    entries = radar.all()
    if not entries:
        return []
    with _LOCK:
        data = _load(data_file)
        seen: dict = data["seen"]
        first_run = not data["baseline"]
        max_id = int(data.get("max_id") or 0)
        found: list[dict] = []
        for e in entries:
            key = str(e.id)
            prev = seen.get(key)
            yours = None if first_run else yours_for(e, watchlist)
            if not first_run:
                base = {"day": iso, "id": e.id, "title": e.title, "url": e.url, "poster": e.poster,
                        "trailer": e.trailer, "when": e.when_text(), "kind_label": e.kind_label,
                        "yours": yours or "", "clout": e.clout}
                if prev is None:
                    if e.id > max_id and not e.released and notable(e, yours):
                        found.append({**base, "kind": NEW, "key": f"{NEW}|{e.id}"})
                elif not e.released and notable(e, yours):
                    old_date = prev.get("d") or ""
                    # A bare year ("2027") isn't news; a season, month or day is.
                    if (e.date_key and e.date_key != old_date and _precision(e.date_key) >= 2
                            and _precision(e.date_key) >= _precision(old_date)):
                        found.append({**base, "kind": DATED, "key": f"{DATED}|{e.id}|{e.date_key}",
                                      "old_when": old_date})
                    if e.trailer and e.trailer != (prev.get("tr") or ""):
                        found.append({**base, "kind": TRAILER, "key": f"{TRAILER}|{e.id}|{e.trailer}"})
            seen[key] = {"t": e.title, "d": e.date_key, "tr": e.trailer,
                         "first": (prev or {}).get("first") or iso, "last": iso}
        data["max_id"] = max([max_id, *[e.id for e in entries]])
        if first_run:
            data["baseline"] = iso
        known = {ev["key"] for ev in data["events"]}
        fresh = [ev for ev in found if ev["key"] not in known]
        data["events"] = data["events"] + fresh
        cutoff = (today - timedelta(days=EVENTS_KEPT_DAYS)).isoformat()
        data["events"] = [ev for ev in data["events"] if str(ev.get("day", "")) >= cutoff]
        live = {ev["key"] for ev in data["events"]}
        data["notified"] = [k for k in data["notified"] if k in live]
        seen_cut = (today - timedelta(days=SEEN_KEPT_DAYS)).isoformat()
        data["seen"] = {k: v for k, v in seen.items() if str(v.get("last", "")) >= seen_cut}
        _save(data, data_file)
    if fresh:
        log.info("📡 Radar changes: %s", ", ".join(f"{KIND_ICON[ev['kind']]} {ev['title']}" for ev in fresh))
    return fresh


def recent_events(data_file=None, today: date | None = None, days: int = BADGE_DAYS) -> list[dict]:
    today = today or date.today()
    cutoff = (today - timedelta(days=days)).isoformat()
    return [ev for ev in _load(data_file)["events"] if str(ev.get("day", "")) >= cutoff]


def badges_by_id(events: list[dict]) -> dict[int, dict]:
    """The newest change per title (🆕 beats 📅 beats ▶ on the same day)."""
    rank = {ADDED: 4, NEW: 3, DATED: 2, TRAILER: 1}
    out: dict[int, dict] = {}
    for ev in events:
        cur = out.get(ev["id"])
        if cur is None or (ev["day"], rank[ev["kind"]]) > (cur["day"], rank[cur["kind"]]):
            out[ev["id"]] = ev
    return out


def news_items(data_file=None, today: date | None = None, days: int = 30) -> list[dict]:
    """Radar changes for 🔔 Updates."""
    return recent_events(data_file, today, days)


def record_added(entry, calendar_name: str, today: date | None = None, data_file=None, on_row: bool = False) -> dict:
    """👁 A tracked title got its date and was put on the calendar."""
    today = today or date.today()
    ev = {"day": today.isoformat(), "id": entry.id, "title": entry.title, "url": entry.url,
          "poster": entry.poster, "trailer": entry.trailer, "when": entry.when_text(),
          "kind_label": entry.kind_label, "yours": "", "clout": entry.clout, "kind": ADDED,
          "key": f"{ADDED}|{entry.id}", "calendar_name": calendar_name, "on_row": on_row}
    with _LOCK:
        data = _load(data_file)
        if ev["key"] not in {x["key"] for x in data["events"]}:
            data["events"].append(ev)
            _save(data, data_file)
    last_change["stamp"] = time.time()
    return ev


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------
def message(events: list[dict], headlines: list = ()) -> str:
    e = html.escape
    lines = ["🌸 <b>Anime radar</b>"]
    for ev in sorted(events, key=lambda ev: (not ev.get("yours"), -int(ev.get("clout") or 0))):
        mine = f" · 🔗 you watch {e(ev['yours'])}" if ev.get("yours") else ""
        name = f"<a href=\"{e(ev['url'])}\">{e(ev['title'])}</a>" if ev.get("url", "#") != "#" else f"<b>{e(ev['title'])}</b>"
        trailer = (f" · <a href=\"https://www.youtube.com/watch?v={e(ev['trailer'])}\">▶ trailer</a>"
                   if ev.get("trailer") else "")
        if ev["kind"] == ADDED:
            where = (f"your {e(ev.get('calendar_name', ''))} row shows it" if ev.get("on_row")
                     else "added to your calendar")
            lines.append(f"✅ {name} got a date ({e(ev.get('when', ''))}) — {where}{trailer}")
        elif ev["kind"] == NEW:
            lines.append(f"🆕 {name} announced · {e(ev.get('kind_label', ''))} · {e(ev.get('when', ''))}{trailer}{mine}")
        elif ev["kind"] == DATED:
            lines.append(f"📅 {name}: {e(ev.get('when', ''))}{trailer}{mine}")
        else:
            lines.append(f"▶ New trailer: {name} ({e(ev.get('when', ''))}){trailer}{mine}")
    for h in headlines:
        lines.append(f"📰 <b>{e(h.yours)}</b>: <a href=\"{e(h.url)}\">{e(h.title)}</a>")
    return "\n".join(lines)


def pings_ready() -> bool:
    from .game_deals import telegram_ready
    return bool(_state.pings and getattr(config, "ANIME_RADAR_TELEGRAM", True) and telegram_ready())


def _send(text: str) -> bool:
    from . import telegram
    try:
        telegram.send_message(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID, text)
        return True
    except Exception as exc:
        log.warning("📡 Telegram ping failed (will retry): %s", exc)
        return False


def notify(headlines: list = (), today: date | None = None, now: datetime | None = None,
           send=None, data_file=None) -> int:
    """Send changes not sent yet (from the last few days) and new headlines
    about your shows, as one message. Returns how many lines were sent."""
    today = today or date.today()
    now = now or datetime.now()
    sender = send if send is not None else (_send if pings_ready() else None)
    if sender is None:
        return 0
    with _LOCK:
        data = _load(data_file)
        cutoff = (today - timedelta(days=PING_DAYS)).isoformat()
        done = set(data["notified"])
        events = [ev for ev in data["events"] if ev["key"] not in done and str(ev.get("day", "")) >= cutoff]
        sent_links = set(data["news_sent"])
        news = [h for h in headlines if h.yours and h.url not in sent_links and h.published
                and (now - h.published) <= timedelta(days=2)][:6]
        if not events and not news:
            return 0
        if not sender(message(events, news)):
            return 0
        data["notified"] = data["notified"] + [ev["key"] for ev in events]
        data["news_sent"] = (data["news_sent"] + [h.url for h in news])[-300:]
        _save(data, data_file)
    return len(events) + len(news)


def watch_names(watchlist) -> list[str]:
    names = getattr(watchlist, "names", None)
    return list(names()) if callable(names) else []


def check(today: date | None = None) -> int:
    """Fetch, compare, ping. Used by the background thread."""
    from ..api import anime_radar as api
    from ..domain.watchlist import WatchlistIndex
    from ..excel.service import load_current_data

    try:
        watchlist = WatchlistIndex(load_current_data())
    except Exception:
        watchlist = WatchlistIndex(None)
    # 👁 Tracked titles first: one that got its date goes on the calendar.
    try:
        from ..domain import anime_track
        anime_track.check(today, watchlist=watchlist)
    except Exception as exc:
        log.warning("👁 Tracked-anime check failed: %s", exc)
    radar = api.fetch_radar()
    observe(radar, watchlist, today)
    try:
        headlines = api.annotate(api.fetch_news(), radar, watch_names(watchlist))
    except Exception as exc:
        log.warning("📰 News check failed: %s", exc)
        headlines = []
    return notify(headlines, today)


def start_thread(data_ready: threading.Event | None = None, first_delay: float = 45) -> None:
    if _state.started or not getattr(config, "ANIME_RADAR", True):
        return
    _state.started = True
    _state.pings = True
    hours = max(1, int(getattr(config, "ANIME_RADAR_HOURS", 3) or 3))

    def loop():
        if data_ready is not None:
            data_ready.wait(timeout=300)
        time.sleep(first_delay)
        while True:
            try:
                check()
            except Exception as exc:
                log.warning("📡 Radar check failed: %s", exc)
            time.sleep(hours * 3600)

    threading.Thread(target=loop, name="anime-radar", daemon=True).start()


def reset_for_tests() -> None:
    global _state
    _state = _State()
