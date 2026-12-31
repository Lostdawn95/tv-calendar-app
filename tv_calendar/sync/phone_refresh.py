"""📱 Phone refresh: the PC's start-up checks, run by the Android app itself.

The PC app, when it starts, refreshes air dates and runs its background
checks (🌸 anime radar, 🎬 movie & TV radar, 🎁 deals, 🍿 binge, ⏰ drop
times), which fill 🔔 Updates. The phone only ever got that news through the
PC's daily upload, so with the PC off for days, the phone showed nothing new.

Now the phone runs the same checks:

* at start-up, right after the data has loaded (the air dates were just
  refreshed by the boot itself);
* every ``PHONE_REFRESH_HOURS`` while the app stays open;
* when you come back to the app (``refresh_if_stale``, called by
  MainActivity's onResume) and the last refresh is that old: air dates too.

Everything runs one step after another in one background thread, so a phone
isn't hit by five parallel network bursts. Telegram stays quiet: the phone
build turns every ``*_TELEGRAM`` switch off (the PC already pings you), so
the news lands only in 🔔 Updates on the phone.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Callable

from .. import config
from ..infra.logging_setup import get_logger

log = get_logger(__name__)


class _State:
    def __init__(self) -> None:
        self.lock = threading.Lock()          # one refresh at a time
        self.wake = threading.Event()
        self.started = False
        self.last_done = 0.0                  # time.time() of the last finished refresh
        self.last_results: dict[str, str] = {}
        self.version = 0                      # bumps after each refresh
        self.air_version = 0                  # bumps once a refresh's air dates are in (the app reloads the page)


_state = _State()


# ------------------------------------------------------------------ the steps
def _air_dates() -> None:
    """The 🔄 Refresh Updatable Dates button: TMDB air dates, new seasons,
    status changes (cancelled / ended / renewed)."""
    from ..excel.service import update_excel_with_air_dates
    from ..infra import cache
    from ..state import state

    with cache.bypass():                  # re-ask TMDB, like the button (and refill the caches)
        frame = update_excel_with_air_dates(config.DATA_FILE)
    state.set_frame(frame)
    state.rebuild_day_maps()


def _steam() -> None:
    from ..domain import steam_link
    from ..state import state

    if steam_link.load_link(config.DATA_FILE).get("steamid"):
        steam_link.sync_now(config.DATA_FILE, state.repository)


def _anime_radar() -> None:
    if getattr(config, "ANIME_RADAR", True):
        from . import anime_radar
        anime_radar.check()


def _screen_radar() -> None:
    if getattr(config, "SCREEN_RADAR", True):
        from . import screen_radar
        screen_radar.check()


def _deals() -> None:
    if getattr(config, "GAME_DEALS", True):
        from . import game_deals
        game_deals.check_now()


def _binge() -> None:
    from . import binge_watch
    binge_watch.check()


def _drop_times() -> None:
    if getattr(config, "ANIME_DROP_TIMES", True):
        from . import drop_times
        drop_times.refresh()


#: ``(name, step, needs a full refresh)``: in order. The quick, most visible
#: ones first; drop times (paced for AniList, slow) last.
STEPS: tuple[tuple[str, Callable[[], None], bool], ...] = (
    ("air dates", _air_dates, True),
    ("steam", _steam, True),
    ("anime radar", _anime_radar, False),
    ("movie & tv radar", _screen_radar, False),
    ("deals", _deals, False),
    ("binge", _binge, False),
    ("drop times", _drop_times, False),
)


# ------------------------------------------------------------------ running
def refresh_now(air_dates: bool = True, steps=None) -> dict[str, str] | None:
    """Run every step; ``{step: "ok" | error}``. ``air_dates=False`` skips the
    air-date and Steam steps (start-up: the boot just did them). ``None`` when
    a refresh is already running."""
    if not _state.lock.acquire(blocking=False):
        return None
    try:
        results: dict[str, str] = {}
        started = time.perf_counter()
        calendar_pending = False
        for name, step, full in (steps or STEPS):
            if full and not air_dates:
                continue
            if calendar_pending and not full:     # the calendar's steps are done: the page can reload
                _state.air_version += 1
                calendar_pending = False
            try:
                step()
                results[name] = "ok"
            except Exception as exc:          # one failing check never stops the rest
                log.warning("📱 Phone refresh — %s failed: %s", name, exc)
                results[name] = str(exc)[:200] or exc.__class__.__name__
            calendar_pending = calendar_pending or full
        if calendar_pending:
            _state.air_version += 1
        _state.last_done = time.time()
        _state.last_results = results
        _state.version += 1
        log.info("📱 Phone refresh done in %.0fs: %s", time.perf_counter() - started,
                 ", ".join(f"{k} {'✓' if v == 'ok' else '✗'}" for k, v in results.items()))
        return results
    finally:
        _state.lock.release()


def busy() -> bool:
    return _state.lock.locked()


def version() -> int:
    return _state.version


def air_version() -> int:
    return _state.air_version


def last_refresh() -> str:
    """When the last refresh finished ('' if none yet)."""
    if not _state.last_done:
        return ""
    return datetime.fromtimestamp(_state.last_done).strftime("%a %d %b, %H:%M")


def stale(hours: float | None = None, now: float | None = None) -> bool:
    hours = float(getattr(config, "PHONE_REFRESH_HOURS", 3) if hours is None else hours)
    return ((now or time.time()) - _state.last_done) >= hours * 3600


def refresh_in_background(air_dates: bool = True) -> bool:
    """Start a refresh beside the app. False if one is already running."""
    if busy():
        return False
    threading.Thread(target=refresh_now, kwargs={"air_dates": air_dates},
                     name="phone-refresh", daemon=True).start()
    return True


def refresh_if_stale(hours: float | None = None) -> bool:
    """Back in the app: a full refresh when the last one is ``hours`` old (or
    there was none since start-up). True if one started."""
    if not _state.started or busy() or not stale(hours):
        return False
    return refresh_in_background(air_dates=True)


def start(data_ready: threading.Event | None = None, first_delay: float = 3.0) -> bool:
    """Start-up: wait for the data, run the checks once, then again every
    ``PHONE_REFRESH_HOURS`` while the app is open."""
    if _state.started:
        return False
    _state.started = True
    hours = max(1.0, float(getattr(config, "PHONE_REFRESH_HOURS", 3) or 3))

    def loop():
        if data_ready is not None:
            data_ready.wait(timeout=300)
        time.sleep(first_delay)
        refresh_now(air_dates=False)          # the boot just refreshed the air dates
        while True:
            _state.wake.wait(timeout=hours * 3600)
            _state.wake.clear()
            if stale(hours):
                refresh_now(air_dates=True)

    threading.Thread(target=loop, name="phone-refresh-loop", daemon=True).start()
    return True


def reset_for_tests() -> None:
    global _state
    _state = _State()
