"""🎬 Movie & TV radar memory: what changed since the last look, and the pings.

Every few hours while the PC app runs (and whenever the 🎬 panel is opened)
the radar is compared with what was seen before:

* 🆕 **New on the radar**: a film or series that wasn't in the lists before
  (newly announced, or suddenly popular), if it's big or one of yours;
* 📅 **Date announced / moved**: a film or season got a date, or its date
  changed (a delay, or moved up).

Changes are shown as badges in the 🎬 panel. Only changes to *your* titles
(your shows' next seasons, the next film in a collection you have) and films
you tracked are listed in 🔔 Updates and sent to Telegram, together with real
news about your shows (a date, a renewal, a trailer...). The first run only
takes a snapshot.

State lives in ``<data>.screen_radar.json`` (the 👁 tracked films too).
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

#: TMDB popularity that makes a change worth a badge.
NOTABLE_POPULARITY = 12.0
EVENTS_KEPT_DAYS = 90
BADGE_DAYS = 14
PING_DAYS = 3
SEEN_KEPT_DAYS = 240

NEW, DATED, ADDED = "new", "date", "added"
KIND_ICON = {NEW: "🆕", DATED: "📅", ADDED: "✅"}
KIND_HEADLINE = {NEW: "New on the radar", DATED: "Date announced", ADDED: "Got a date · added to your calendar"}

#: When a background change last wrote the calendar (the page redraws on it).
last_change = {"stamp": 0.0}


def store_path(data_file=None) -> Path:
    p = Path(data_file or config.DATA_FILE)
    return p.with_name(p.stem + ".screen_radar.json")


class _State:
    def __init__(self) -> None:
        self.pings = False
        self.started = False


_state = _State()


def _empty() -> dict:
    return {"baseline": "", "seen": {}, "yours": [], "events": [], "notified": [], "news_sent": [], "tracked": {}}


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
        log.warning("🎬 Radar file unreadable (%s); starting fresh.", exc)
    return _empty()


def _save(data: dict, data_file=None) -> None:
    path = store_path(data_file)
    with FILE_LOCK:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)


def memory_key(e) -> str:
    """One per film, and per season of a show ("tv:94997:s3")."""
    return f"{e.key}:s{e.season}" if e.kind == "season" and e.season else e.key


def _event(e, kind: str, iso: str) -> dict:
    return {"day": iso, "kind": kind, "id": memory_key(e), "media": e.media, "tmdb_id": e.id, "title": e.title,
            "url": e.url, "poster": e.poster, "when": e.when_text(), "kind_label": e.kind_label,
            "yours": e.yours or "", "popularity": e.popularity}


def observe(entries: list, today: date | None = None, data_file=None) -> list[dict]:
    """Compare the radar (and your titles) with the last snapshot; record and
    return the changes."""
    today = today or date.today()
    iso = today.isoformat()
    if not entries:
        return []
    with _LOCK:
        data = _load(data_file)
        seen: dict = data["seen"]
        first_run = not data["baseline"]
        # A title of yours is only "new" if it belongs to a show / film that was
        # already yours last time: adding a show to the calendar isn't news.
        known_yours = set(data["yours"])
        found: list[dict] = []
        for e in entries:
            key = memory_key(e)
            prev = seen.get(key)
            if not first_run and not e.released and (e.yours or e.popularity >= NOTABLE_POPULARITY):
                if prev is None and e.kind != "show" and (not e.yours or e.yours in known_yours):
                    found.append({**_event(e, NEW, iso), "key": f"{NEW}|{key}"})
                elif prev is not None and e.date and e.date != (prev.get("d") or ""):
                    found.append({**_event(e, DATED, iso), "key": f"{DATED}|{key}|{e.date}",
                                  "old_when": prev.get("d") or ""})
            seen[key] = {"t": e.title, "d": e.date, "first": (prev or {}).get("first") or iso, "last": iso}
        if first_run:
            data["baseline"] = iso
        data["yours"] = sorted(known_yours | {e.yours for e in entries if e.yours})[-500:]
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
        log.info("🎬 Radar changes: %s", ", ".join(f"{KIND_ICON[ev['kind']]} {ev['title']}" for ev in fresh))
    return fresh


def recent_events(data_file=None, today: date | None = None, days: int = BADGE_DAYS) -> list[dict]:
    today = today or date.today()
    cutoff = (today - timedelta(days=days)).isoformat()
    return [ev for ev in _load(data_file)["events"] if str(ev.get("day", "")) >= cutoff]


def badges_by_key(events: list[dict]) -> dict[str, dict]:
    """The newest change per title (✅ beats 🆕 beats 📅 on the same day)."""
    rank = {ADDED: 3, NEW: 2, DATED: 1}
    out: dict[str, dict] = {}
    for ev in events:
        cur = out.get(ev["id"])
        if cur is None or (ev["day"], rank[ev["kind"]]) > (cur["day"], rank[cur["kind"]]):
            out[ev["id"]] = ev
    return out


def news_items(data_file=None, today: date | None = None, days: int = 30) -> list[dict]:
    """Radar changes for 🔔 Updates."""
    return recent_events(data_file, today, days)


def record_added(entry, calendar_name: str, today: date | None = None, data_file=None) -> dict:
    """👁 A tracked film got its date and was put on the calendar."""
    today = today or date.today()
    ev = {**_event(entry, ADDED, today.isoformat()), "key": f"{ADDED}|{memory_key(entry)}",
          "calendar_name": calendar_name}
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
    lines = ["🎬 <b>Movie &amp; TV radar</b>"]
    for ev in sorted(events, key=lambda ev: -float(ev.get("popularity") or 0)):
        name = f"<a href=\"{e(ev['url'])}\">{e(ev['title'])}</a>"
        label = e(ev.get("kind_label", ""))
        mine = f" · 🔗 {e(ev['yours'])}" if ev.get("yours") and ev["yours"] != ev["title"] else ""
        if ev["kind"] == ADDED:
            lines.append(f"✅ {name} got a date ({e(ev.get('when', ''))}) — added to your calendar")
        elif ev["kind"] == DATED:
            moved = f" (was {e(ev['old_when'])})" if ev.get("old_when") else ""
            lines.append(f"📅 {name} · {label}: {e(ev.get('when', ''))}{moved}{mine}")
        else:
            lines.append(f"🆕 {name} · {label} · {e(ev.get('when', ''))}{mine}")
    for h in headlines:
        lines.append(f"📰 <b>{e(h.yours)}</b>: <a href=\"{e(h.url)}\">{e(h.title)}</a>")
    return "\n".join(lines)


def pings_ready() -> bool:
    from .game_deals import telegram_ready
    return bool(_state.pings and getattr(config, "SCREEN_RADAR_TELEGRAM", True) and telegram_ready())


def _send(text: str) -> bool:
    from . import telegram
    try:
        telegram.send_message(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID, text)
        return True
    except Exception as exc:
        log.warning("🎬 Telegram ping failed (will retry): %s", exc)
        return False


def notify(headlines: list = (), today: date | None = None, now: datetime | None = None,
           send=None, data_file=None) -> int:
    """Send changes to your titles (and ✅ adds) not sent yet, plus fresh real
    news about your shows, as one message. Returns how many lines were sent."""
    from ..api.screen_radar import NEWSY

    today = today or date.today()
    now = now or datetime.now()
    sender = send if send is not None else (_send if pings_ready() else None)
    if sender is None:
        return 0
    with _LOCK:
        data = _load(data_file)
        cutoff = (today - timedelta(days=PING_DAYS)).isoformat()
        done = set(data["notified"])
        events = [ev for ev in data["events"] if ev["key"] not in done and str(ev.get("day", "")) >= cutoff
                  and (ev.get("yours") or ev["kind"] == ADDED)]
        sent_links = set(data["news_sent"])
        news = [h for h in headlines if h.yours and set(h.tags) & NEWSY and h.url not in sent_links
                and h.published and (now - h.published) <= timedelta(days=2)][:6]
        if not events and not news:
            return 0
        if not sender(message(events, news)):
            return 0
        data["notified"] = data["notified"] + [ev["key"] for ev in events]
        data["news_sent"] = (data["news_sent"] + [h.url for h in news])[-300:]
        _save(data, data_file)
    return len(events) + len(news)


def calendar_frame():
    from ..excel.service import load_current_data
    try:
        return load_current_data()
    except Exception:
        return None


def check(today: date | None = None) -> int:
    """Fetch, compare, ping. Used by the background thread."""
    from ..api import screen_radar as api
    from ..domain.watchlist import WatchlistIndex

    frame = calendar_frame()
    watchlist = WatchlistIndex(frame)
    try:
        from ..domain import screen_track
        screen_track.check(today, watchlist=watchlist)
    except Exception as exc:
        log.warning("👁 Tracked-film check failed: %s", exc)
    radar = api.fetch_radar()
    try:
        yours = api.fetch_yours(*api.calendar_rows(frame))
    except Exception as exc:
        log.warning("🎬 Your titles: %s", exc)
        yours = []
    observe([*yours, *radar.movies, *radar.series, *radar.returning], today)
    try:
        headlines = api.annotate(api.fetch_news(), radar.all() + yours, watchlist.names())
    except Exception as exc:
        log.warning("📰 News check failed: %s", exc)
        headlines = []
    sent = notify(headlines, today)
    if not getattr(config, "TRAILER_WARMUP", True):
        return sent
    try:
        # Warm the ▶ check so the 🎬 window opens with every trailer known.
        from ..api.trailers import official_trailers
        from ..ui.screen_radar import trailer_key
        official_trailers([trailer_key(e) for e in [*yours, *radar.all()]], timeout=120)
    except Exception as exc:
        log.warning("▶ Trailer warm-up: %s", exc)
    return sent


def start_thread(data_ready: threading.Event | None = None, first_delay: float = 75) -> None:
    if _state.started or not getattr(config, "SCREEN_RADAR", True):
        return
    _state.started = True
    _state.pings = True
    hours = max(1, int(getattr(config, "SCREEN_RADAR_HOURS", 6) or 6))

    def loop():
        if data_ready is not None:
            data_ready.wait(timeout=300)
        time.sleep(first_delay)
        while True:
            try:
                check()
            except Exception as exc:
                log.warning("🎬 Radar check failed: %s", exc)
            time.sleep(hours * 3600)

    threading.Thread(target=loop, name="screen-radar", daemon=True).start()


def reset_for_tests() -> None:
    global _state
    _state = _State()
