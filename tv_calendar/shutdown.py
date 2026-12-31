"""⏻ Close: shut the whole app down from the header button.

Waits for any save in progress to finish, then ends the process. The
Start TV Calendar.bat window closes with it, because a clean exit skips its pause.
(No phone upload here: the phone sync is once a day, at the first launch.)
"""
from __future__ import annotations

import logging
import os
import threading
import time

log = logging.getLogger(__name__)

def _hard_exit(code: int) -> None:
    logging.shutdown()  # flush the log first
    os._exit(code)      # ends the server and every background thread at once


_exit = _hard_exit  # tests swap this out
_closing = threading.Event()


def _save_locks() -> list:
    from .domain import date_watch, season_watch
    from .excel import yaml_backend
    from .sync import binge_watch, downloads, drop_times, game_deals, gcal, time_to_beat, uploader

    return [lock for lock in (getattr(yaml_backend, "_LOCK", None), date_watch.FILE_LOCK,
                              season_watch.FILE_LOCK, uploader.FILE_LOCK, gcal.FILE_LOCK,
                              downloads.FILE_LOCK, game_deals.FILE_LOCK, binge_watch.FILE_LOCK,
                              drop_times.FILE_LOCK, time_to_beat.FILE_LOCK) if lock]


def _wait_for_saves(timeout_each: float = 10.0) -> list:
    """Take every file lock, so no save is cut off halfway, and keep holding
    them so nothing starts a new one. Returns the locks taken."""
    held = []
    for lock in _save_locks():
        if lock.acquire(timeout=timeout_each):
            held.append(lock)
        else:
            log.warning("A save was still running after %.0fs; closing anyway.", timeout_each)
    return held


def is_closing() -> bool:
    return _closing.is_set()


def exit_soon(delay: float = 0.8) -> bool:
    """End the process shortly, after the reply reaches the browser. Returns
    False if a close is already under way."""
    if _closing.is_set():
        return False
    _closing.set()

    def run():
        time.sleep(delay)
        held = _wait_for_saves()
        log.info("TV Calendar closed from the ⏻ button.")
        _exit(0)
        for lock in held:  # only reached when _exit is faked (tests)
            lock.release()

    threading.Thread(target=run, name="shutdown", daemon=False).start()
    return True
