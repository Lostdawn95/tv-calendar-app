"""🍿 Binge-ready: "Black Clover season 2 is ready for binge!".

* A new anime season shows up in the 🍿 Watch Planner as "binge it?" (see
  :func:`tv_calendar.domain.planner.new_season`). ☐ puts it on your binge
  stack, ✕ says no (remembered here per show + season).
* Every hour while the PC app runs (and shortly after start-up) each stacked
  show is checked: once its season has fully aired — and, with the 💾
  tracker on, every episode is downloaded — it is announced once: a Telegram
  message, and 🔔 Updates.
* ✔ Done in the planner takes it off the stack.

State lives in ``<data>.binge.json``: the "no"s, what was announced, news.
"""
from __future__ import annotations

import html
import json
import logging
import os
import threading
import time
from datetime import date, timedelta
from pathlib import Path

from .. import config
from ..domain.planner import BingeStatus, duration_text

log = logging.getLogger(__name__)

FILE_LOCK = threading.Lock()
_LOCK = threading.Lock()
NEWS_KEPT = 200


def store_path(data_file=None) -> Path:
    p = Path(data_file or config.DATA_FILE)
    return p.with_name(p.stem + ".binge.json")


class _State:
    def __init__(self) -> None:
        self.pings = False
        self.started = False
        self.version = 0


_state = _State()


def _load(data_file=None) -> dict:
    try:
        raw = json.loads(store_path(data_file).read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {"dismissed": list(raw.get("dismissed") or []),
                    "announced": dict(raw.get("announced") or {}),
                    "news": list(raw.get("news") or [])}
    except FileNotFoundError:
        pass
    except Exception as exc:
        log.warning("🍿 Binge file unreadable (%s); starting fresh.", exc)
    return {"dismissed": [], "announced": {}, "news": []}


def _save(data: dict) -> None:
    path = store_path()
    with FILE_LOCK:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)


def dismissed() -> set[str]:
    return set(_load()["dismissed"])


def dismiss(show_id: str, season: int) -> None:
    """✕ on a "binge it?" card: don't ask about this season again."""
    with _LOCK:
        data = _load()
        key = f"{show_id}|{season}"
        if key not in data["dismissed"]:
            data["dismissed"] = (data["dismissed"] + [key])[-300:]
            _save(data)
        _state.version += 1


def version() -> int:
    return _state.version


def message(ready: list[BingeStatus]) -> str:
    e = html.escape
    lines = []
    for b in ready:
        extra = f"{b.total} episodes · {duration_text(b.minutes_left)}" if b.left else f"{b.total} episodes"
        lines.append(f"🍿 <b>{e(b.name)}</b> season {b.season} is ready for binge! ({extra})")
    return "\n".join(lines)


def find_ready(statuses: list[BingeStatus], announced: dict) -> list[BingeStatus]:
    return [b for b in statuses if b and b.binge_ready and not b.done and b.key not in announced]


def pings_ready() -> bool:
    from .game_deals import telegram_ready
    return bool(_state.pings and getattr(config, "GAME_DEALS_TELEGRAM", True) and telegram_ready())


def check(statuses: list[BingeStatus] | None = None, today: date | None = None,
          send=None) -> list[BingeStatus]:
    """Announce stacked seasons that just became ready. Returns those announced."""
    today = today or date.today()
    if statuses is None:
        statuses = stacked_statuses(today)
    with _LOCK:
        data = _load()
        ready = find_ready(statuses, data["announced"])
        if not ready:
            return []
        sender = send if send is not None else (_send if pings_ready() else None)
        if sender is not None and not sender(message(ready)):
            return []                  # retried at the next check
        iso = today.isoformat()
        for b in ready:
            data["announced"][b.key] = iso
            data["news"].append({"day": iso, "key": b.key, "name": b.name, "season": b.season,
                                 "total": b.total, "minutes": b.minutes_left, "tmdb_id": b.tmdb_id})
        cutoff = (today - timedelta(days=365)).isoformat()
        data["announced"] = {k: v for k, v in data["announced"].items() if v >= cutoff}
        data["news"] = data["news"][-NEWS_KEPT:]
        _save(data)
        _state.version += 1
    log.info("🍿 Ready for binge: %s", ", ".join(f"{b.name} S{b.season}" for b in ready))
    return ready


def _send(text: str) -> bool:
    from . import telegram
    try:
        telegram.send_message(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID, text)
        return True
    except Exception as exc:
        log.warning("🍿 Telegram ping failed (will retry): %s", exc)
        return False


def stacked_statuses(today: date) -> list[BingeStatus]:
    """Every show on your binge stack, with the 💾 count when the tracker is on."""
    from ..callbacks.watch_panels import binge_statuses
    return binge_statuses(today)


def news_items(data_file=None, today: date | None = None, days: int = 30) -> list[dict]:
    today = today or date.today()
    cutoff = (today - timedelta(days=days)).isoformat()
    return [n for n in _load(data_file)["news"] if str(n.get("day", "")) >= cutoff]


def start_thread(data_ready: threading.Event | None = None, first_delay: float = 90,
                 minutes: int = 60) -> None:
    if _state.started:
        return
    _state.started = True
    _state.pings = True

    def loop():
        if data_ready is not None:
            data_ready.wait(timeout=300)
        time.sleep(first_delay)
        while True:
            try:
                check()
            except Exception as exc:
                log.warning("🍿 Binge check failed: %s", exc)
            time.sleep(minutes * 60)

    threading.Thread(target=loop, name="binge-watch", daemon=True).start()


def reset_for_tests() -> None:
    global _state
    _state = _State()
