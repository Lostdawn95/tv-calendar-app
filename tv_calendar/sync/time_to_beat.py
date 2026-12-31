"""⏱ How long to beat: main story / main + extras / completionist, per game.

From IGDB's official API (``game_time_to_beats``, the players' own times; the
same Twitch app as the 🕹️ release browser). A game is found by its Steam app
id (deals, freebies, wishlist), its IGDB id (game search) or its name
(calendar games, Epic freebies).

Everything that draws reads the cache only (no network while rendering).
Missing or old entries are queued and looked up by a background thread
(started by the PC app's ``main()``), which bumps :func:`version` so the
calendar redraws; the deals check, the wishlist and the game search fill the
cache themselves with :func:`ensure` before they draw.

Saved in ``<data>.ttb.json``. Times are refreshed after ``FRESH_DAYS``; a game
IGDB had no times for is asked again after ``MISS_DAYS``.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .. import config

log = logging.getLogger(__name__)

FILE_LOCK = threading.Lock()
_LOCK = threading.Lock()
FRESH_DAYS = 14
MISS_DAYS = 3
ENSURE_BUDGET = 10.0          # seconds a drawing callback may wait for IGDB
MIN_PLAYERS = 2               # a single player's report is too noisy to show


@dataclass(frozen=True)
class TTB:
    main: int                 # seconds: main story ("hastily" on IGDB)
    extras: int               # main + extras ("normally")
    full: int                 # completionist ("completely")
    players: int = 0

    @classmethod
    def from_list(cls, raw) -> "TTB | None":
        try:
            t = cls(*(int(x or 0) for x in list(raw)[:4]))
        except (TypeError, ValueError):
            return None
        if 0 < t.players < MIN_PLAYERS:
            return None
        return t if (t.main or t.extras or t.full) else None


def hours(seconds: int) -> str:
    """'45 m', '4.5 h', '44 h'."""
    if not seconds:
        return "?"
    h = seconds / 3600
    if h < 1:
        return f"{max(1, round(seconds / 60))} m"
    if h < 10:
        return f"{h:.1f}".rstrip("0").rstrip(".") + " h"
    return f"{round(h)} h"


def norm(name: str) -> str:
    name = re.sub(r"^\W*🎮\s*", "", str(name or ""))
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def key(steam=None, igdb=None, name=None) -> str | None:
    if steam and str(steam).isdigit():
        return f"steam:{steam}"
    if igdb:
        return f"igdb:{int(igdb)}"
    n = norm(name)
    return f"name:{n}" if n else None


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
def store_path(data_file=None) -> Path:
    p = Path(data_file or config.DATA_FILE)
    return p.with_name(p.stem + ".ttb.json")


class _State:
    def __init__(self) -> None:
        self.loaded_for: str | None = None
        self.entries: dict[str, dict] = {}     # key -> {"ttb": [..] | None, "igdb": id | None, "at": iso}
        self.queue: set[str] = set()
        self.version = 0
        self.started = False
        self.wake = threading.Event()


_state = _State()


def _ensure_loaded() -> None:
    path = str(store_path())
    if _state.loaded_for == path:
        return
    with _LOCK:
        if _state.loaded_for == path:
            return
        _state.loaded_for, _state.entries, _state.queue = path, {}, set()
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            _state.entries = {str(k): dict(v) for k, v in (raw.get("entries") or {}).items()
                              if isinstance(v, dict)}
        except FileNotFoundError:
            pass
        except Exception as exc:
            log.warning("⏱ Time-to-beat file unreadable (%s); starting fresh.", exc)


def _save() -> None:
    path = store_path()
    with FILE_LOCK:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"entries": _state.entries}, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)


def version() -> int:
    return _state.version


def _stale(rec: dict | None, now: datetime) -> bool:
    if not rec:
        return True
    try:
        age = now - datetime.fromisoformat(rec.get("at") or "")
    except (TypeError, ValueError):
        return True
    return age > timedelta(days=FRESH_DAYS if rec.get("ttb") else MISS_DAYS)


def get(steam=None, igdb=None, name=None) -> TTB | None:
    """The cached times (no network). A missing or old entry is queued for
    the background lookup."""
    if not getattr(config, "TIME_TO_BEAT", True):
        return None
    k = key(steam, igdb, name)
    if not k:
        return None
    _ensure_loaded()
    rec = _state.entries.get(k)
    if _stale(rec, datetime.now()):
        with _LOCK:
            _state.queue.add(k)
        _state.wake.set()
    return TTB.from_list(rec["ttb"]) if rec and rec.get("ttb") else None


# ---------------------------------------------------------------------------
# Lookups
# ---------------------------------------------------------------------------
def _default_api():
    from ..api import igdb
    return igdb


def resolve(keys, api=None, budget: float | None = None) -> int:
    """Look ``keys`` up on IGDB and store the answers. Returns how many were stored."""
    api = api or _default_api()
    keys = [k for k in dict.fromkeys(keys) if k]
    if not keys:
        return 0
    started = time.monotonic()
    found: dict[str, int | None] = {}
    steam = [k.split(":", 1)[1] for k in keys if k.startswith("steam:")]
    if steam:
        ids = api.igdb_ids_for_steam(steam)
        for a in steam:
            found[f"steam:{a}"] = ids.get(a)
    for k in keys:
        if k.startswith("igdb:"):
            found[k] = int(k.split(":", 1)[1])
    for k in keys:
        if k.startswith("name:"):
            if budget is not None and time.monotonic() - started > budget:
                break                                   # the rest next time
            found[k] = api.igdb_id_for_name(k.split(":", 1)[1])
            time.sleep(0.26)                            # IGDB allows 4 requests a second
    times = api.time_to_beat([g for g in found.values() if g])
    now = datetime.now().isoformat(timespec="seconds")
    with _LOCK:
        for k, gid in found.items():
            t = times.get(gid) if gid else None
            _state.entries[k] = {"ttb": list(t) if t and any(t[:3]) else None, "igdb": gid, "at": now}
            _state.queue.discard(k)
        _state.version += 1
    _save()
    return len(found)


def ensure(steam=(), igdb=(), names=(), api=None, budget: float = ENSURE_BUDGET) -> None:
    """Fill the cache for these games now (only the missing or old ones)."""
    if not getattr(config, "TIME_TO_BEAT", True):
        return
    _ensure_loaded()
    now = datetime.now()
    keys = [key(steam=s) for s in steam] + [key(igdb=i) for i in igdb] + [key(name=n) for n in names]
    todo = [k for k in dict.fromkeys(keys) if k and _stale(_state.entries.get(k), now)]
    if not todo:
        return
    try:
        resolve(todo, api=api, budget=budget)
    except Exception as exc:
        log.warning("⏱ Time-to-beat lookup failed: %s", exc)


def start_thread(data_ready: threading.Event | None = None) -> None:
    """Background lookups for whatever the screens asked for (PC app only)."""
    if not getattr(config, "TIME_TO_BEAT", True) or _state.started:
        return
    _state.started = True

    def loop():
        if data_ready is not None:
            data_ready.wait(timeout=300)
        while True:
            _state.wake.wait(timeout=600)
            _state.wake.clear()
            time.sleep(2)                              # let a screen's burst of requests gather
            with _LOCK:
                todo = sorted(_state.queue)[:60]
            if not todo:
                continue
            try:
                resolve(todo)
            except Exception as exc:
                log.warning("⏱ Time-to-beat lookup failed: %s", exc)
                with _LOCK:                              # don't spin on a dead IGDB
                    _state.queue.difference_update(todo)
                time.sleep(60)

    threading.Thread(target=loop, name="time-to-beat", daemon=True).start()


def reset_for_tests() -> None:
    global _state
    _state = _State()
