"""Copy the calendar into your own Google Calendar, once a day.

Everything goes into one calendar of its own, "TV Calendar", in your Google
account. Google Home / Gemini read secondary calendars, so "Hey Google, what's
on my calendar tomorrow?" includes your episodes.

How it gets there: a small Google Apps Script (``tools/TVCalendar.gs``) runs
in your own Google account as a web app. Once a day the PC app sends it the
events, signed with a secret only the two of them know, and the script makes
the calendar match. No Google Cloud project, no app to publish, no login that
expires: the script acts as you, with the Calendar permission you gave it once.

* Each calendar entry becomes an all-day event: "Daredevil: Born Again, season
  2 episode 5", "Dune: Part Three (movie release)", "Ghost of Yotei (game
  release)". The description lists episode titles and whether you watched it.
* A sync makes Google match the app for the window (``GOOGLE_CALENDAR_PAST_DAYS``
  back to ``GOOGLE_CALENDAR_AHEAD_DAYS`` ahead): new entries are added, moved or
  renamed ones updated, ones gone from the app removed. Older events stay as
  history. Events you add to that calendar yourself are never touched (only
  events tagged by this app are).

Setup (once): ``python tools/google_calendar_setup.py`` (see README.md).
Settings in .env: ``GOOGLE_SCRIPT_URL``, ``GOOGLE_SCRIPT_SECRET``.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

log = logging.getLogger(__name__)

TIMEOUT = 360           # Apps Script may take a minute on the first sync
FILE_LOCK = threading.Lock()


class GcalError(RuntimeError):
    pass


class NotSetUp(GcalError):
    pass


# --------------------------------------------------------------------------
# Small state file (last sync) in GOOGLE_DIR
# --------------------------------------------------------------------------
def google_dir() -> Path:
    from .. import settings
    return Path(settings.GOOGLE_DIR)


def _read_state() -> dict:
    try:
        return json.loads((google_dir() / "state.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _write_state(data: dict) -> None:
    d = google_dir()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "state.json.tmp"
    tmp.write_text(json.dumps(data, indent=2), "utf-8")
    os.replace(tmp, d / "state.json")


def is_set_up() -> bool:
    from .. import settings
    return bool(settings.GOOGLE_SCRIPT_URL and settings.GOOGLE_SCRIPT_SECRET)


# --------------------------------------------------------------------------
# What the app's calendar shows -> events
# --------------------------------------------------------------------------
_LABEL = re.compile(r"S(\d+)E(\d+)(?:\s*~\s*E(\d+))?")
_MARK_WORDS = {"premiere": "season premiere", "series_premiere": "series premiere",
               "finale": "season finale", "break": "mid-season finale"}


def spoken_title(show: dict) -> str:
    """A title that reads well aloud: no emoji, no 'S02E05'."""
    name = re.sub(r"^\W+\s*", "", str(show.get("name", ""))).strip()
    if show.get("is_game") or show.get("media_type") == "game":
        return f"{name} (game release)"
    if show.get("media_type") == "movie":
        return f"{name} (movie release)"
    m = _LABEL.search(show.get("episode_label") or "")
    if not m:
        return name
    s, a, b = (int(x) if x else None for x in m.groups())
    part = f"season {s} episode {a}" if not b or b == a else f"season {s} episodes {a} to {b}"
    marks = [_MARK_WORDS[k] for k in show.get("marks") or [] if k in _MARK_WORDS]
    return f"{name}, {part}" + (f" ({', '.join(marks)})" if marks else "")


def event_body(day: date, show: dict) -> tuple[str, dict]:
    """``(key, event)``; the key ties a Google event to one calendar entry."""
    key = f"{show.get('show_id') or show.get('name')}|{day.isoformat()}"
    lines = [ln for ln in str(show.get("tooltip") or "").splitlines()
             if ln and ln not in ("Game Release", "Movie Release")]
    if not (show.get("is_game") or show.get("media_type") == "game"):
        lines.append("✅ Watched" if show.get("checked") else "Not watched yet")
    if show.get("link"):
        lines.append(str(show["link"]))
    return key, {"key": key, "title": spoken_title(show), "date": day.isoformat(),
                 "description": "\n".join(lines)}


def desired_events(today: date, past_days: int, ahead_days: int) -> dict[str, dict]:
    """Every entry the app's own calendar shows in the window, keyed."""
    from ..state import state
    from ..ui import calendar_view

    start, end = today - timedelta(days=past_days), today + timedelta(days=ahead_days)
    out: dict[str, dict] = {}
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        schedule, _ = calendar_view.generate_calendar_from_dicts(
            y, m, state.tv_dict_by_day, state.movie_dict_by_day, state.xlsx)
        for days in schedule.values():
            for day, shows in days.items():
                if start <= day <= end:
                    for show in shows:
                        key, body = event_body(day, show)
                        out[key] = body
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


# --------------------------------------------------------------------------
# Talking to the Apps Script
# --------------------------------------------------------------------------
def _post(payload: dict) -> dict:
    from .. import settings
    if not is_set_up():
        raise NotSetUp("Google Calendar isn't connected yet (run tools/google_calendar_setup.py).")
    try:
        # The web app answers with a redirect to its result; requests follows it.
        r = requests.post(settings.GOOGLE_SCRIPT_URL, json=payload, timeout=TIMEOUT)
        body = r.json()
    except ValueError:
        raise GcalError(f"The Google script didn't answer with data (HTTP {r.status_code}). "
                        "Is it deployed as a web app with access 'Anyone'?") from None
    except requests.RequestException as exc:
        raise GcalError(f"Couldn't reach the Google script: {type(exc).__name__}") from None
    if not body.get("ok"):
        raise GcalError(f"Google script: {body.get('error', 'failed')}")
    return body


def ping() -> dict:
    """Check the link and secret without changing anything."""
    from .. import settings
    return _post({"secret": settings.GOOGLE_SCRIPT_SECRET, "action": "ping"})


def sync(today: date | None = None) -> dict:
    """Make the Google calendar match the app for the window. Returns counts."""
    from .. import settings

    today = today or date.today()
    past, ahead = settings.GOOGLE_CALENDAR_PAST_DAYS, settings.GOOGLE_CALENDAR_AHEAD_DAYS
    want = desired_events(today, past, ahead)
    with FILE_LOCK:
        res = _post({
            "secret": settings.GOOGLE_SCRIPT_SECRET,
            "action": "sync",
            "calendar": settings.GOOGLE_CALENDAR_NAME,
            "start": (today - timedelta(days=past)).isoformat(),
            "end": (today + timedelta(days=ahead)).isoformat(),
            "events": sorted(want.values(), key=lambda e: (e["date"], e["key"])),
        })
        st = _read_state()
        st["last_sync"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _write_state(st)
    return {k: int(res.get(k, 0)) for k in ("added", "updated", "removed", "total")}


# --------------------------------------------------------------------------
# Once a day while the app runs (like the Telegram upload)
# --------------------------------------------------------------------------
def due(now: datetime, every_hours: float) -> bool:
    try:
        t = datetime.fromisoformat(_read_state().get("last_sync"))
    except (TypeError, ValueError):
        return True
    return now - t >= timedelta(hours=every_hours)


def maybe_sync(now: datetime | None = None) -> str | None:
    """Scheduled check. None when off / not set up / not due. Never raises."""
    from .. import settings
    if not settings.GOOGLE_CALENDAR_SYNC or not is_set_up():
        return None
    if not due(now or datetime.now(timezone.utc), settings.GOOGLE_CALENDAR_EVERY_HOURS):
        return None
    try:
        res = sync()
        log.info("Google Calendar: %d events (+%d added, %d updated, %d removed).",
                 res["total"], res["added"], res["updated"], res["removed"])
        return "synced"
    except Exception as exc:
        log.warning("Google Calendar sync failed: %s", exc)
        return "failed"


_thread_started = threading.Event()


def start_daily_thread(data_ready: threading.Event | None = None,
                       first_delay: float = 30.0, every_seconds: float = 3600.0) -> bool:
    """Checks 30 s after start (once the data has loaded), then hourly; syncs
    at most once per GOOGLE_CALENDAR_EVERY_HOURS. Started from app.main() only."""
    from .. import settings
    if not settings.GOOGLE_CALENDAR_SYNC or _thread_started.is_set():
        return False
    if not is_set_up():
        log.info("Google Calendar sync off: run tools/google_calendar_setup.py once to connect it.")
        return False
    _thread_started.set()

    def loop():
        time.sleep(first_delay)
        if data_ready is not None:
            data_ready.wait(timeout=600)
        while True:
            maybe_sync()
            time.sleep(every_seconds)

    threading.Thread(target=loop, name="google-calendar", daemon=True).start()
    return True
