"""One sync a day (PC side) and fetch (phone side).

State lives in ``<data>.sync.json`` beside the data file::

    {"last_check": iso, "last_upload": iso, "message_id": 123, "sha256": "...",
     "last_day": "2026-12-22", "last_sync_at": iso,
     "last_error": "...", "last_error_at": iso}

The first launch of the PC app on a given (local) day syncs: it uploads when
the bundle's content changed since the last upload; otherwise the pinned file
is still current. Either way that day is done (``last_day``) and later
launches that day don't sync. A failed upload doesn't count: it's retried
every ``SYNC_RETRY_MINUTES`` while the app runs, and the error is kept for the
header's 📱 chip until a sync succeeds.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import bundle, crypto, telegram

log = logging.getLogger(__name__)

FILENAME = "tvcalendar-sync.tvc"
FILE_LOCK = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(ts) -> datetime | None:
    try:
        dt = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def load_state(data_file) -> dict:
    try:
        return json.loads(bundle.state_path_for(data_file).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(data_file, state: dict) -> None:
    path = bundle.state_path_for(data_file)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=2), "utf-8")
    os.replace(tmp, path)


def upload_now(data_file, token: str, chat_id: str, password: str, *,
               now: datetime | None = None, force: bool = False) -> dict:
    """Build, encrypt and post the bundle (when changed, or ``force``).

    Returns ``{"status": "uploaded"|"unchanged", "files": n, "bytes": n}``.
    """
    now = now or _now()
    with FILE_LOCK:
        state = load_state(data_file)
        zipped, manifest = bundle.build(data_file, now)
        result = {"files": len(manifest["files"]), "bytes": len(zipped)}
        if not force and state.get("sha256") == manifest["sha256"] and state.get("message_id"):
            state["last_check"] = now.isoformat(timespec="seconds")
            state.pop("last_error", None)  # the phone's copy is current again
            state.pop("last_error_at", None)
            save_state(data_file, state)
            return {"status": "unchanged", **result}

        blob = crypto.encrypt(zipped, password)
        local = now.astimezone()
        caption = (f"📦 TV Calendar sync · {local:%a %d %b %Y, %H:%M} · "
                   f"{len(manifest['files'])} files")
        msg = telegram.send_document(token, chat_id, FILENAME, blob, caption)
        new_id = msg["message_id"]
        telegram.pin(token, chat_id, new_id)
        old_id = state.get("message_id")
        if old_id and old_id != new_id:
            try:  # keep the chat to one file; bots may only delete for 48 h
                telegram.delete(token, chat_id, old_id)
            except telegram.TelegramError:
                try:
                    telegram.unpin(token, chat_id, old_id)
                except telegram.TelegramError:
                    pass
        stamp = now.isoformat(timespec="seconds")
        save_state(data_file, {"last_check": stamp, "last_upload": stamp,
                               "message_id": new_id, "sha256": manifest["sha256"]})
        return {"status": "uploaded", **result}


def is_set_up() -> bool:
    from .. import config

    return bool(config.SYNC_UPLOAD and config.TELEGRAM_BOT_TOKEN
                and config.TELEGRAM_CHAT_ID and config.SYNC_PASSWORD)


def _note_failure(data_file, now: datetime, exc: Exception) -> None:
    try:
        with FILE_LOCK:
            state = load_state(data_file)
            state["last_error"] = str(exc)[:300] or type(exc).__name__
            state["last_error_at"] = now.isoformat(timespec="seconds")
            save_state(data_file, state)
    except OSError:
        pass


def _local_day(dt: datetime) -> str:
    return dt.astimezone().date().isoformat()


def synced_today(state: dict, now: datetime) -> bool:
    """Has this (local) day already had its sync?"""
    day = state.get("last_day")
    if not day:  # state from before the one-a-day rule
        last = _parse(state.get("last_check"))
        day = _local_day(last) if last else None
    return day == _local_day(now)


def maybe_upload(data_file=None, *, now: datetime | None = None) -> str | None:
    """Today's sync, using the settings: uploads if the data changed since the
    last upload. Returns "uploaded", "unchanged" or "failed", or None when sync
    is off, not set up, or today already synced. Never raises."""
    from .. import config

    if not is_set_up():
        return None
    data_file = data_file or config.DATA_FILE
    now = now or _now()
    if synced_today(load_state(data_file), now):
        return None
    try:
        res = upload_now(data_file, config.TELEGRAM_BOT_TOKEN,
                         config.TELEGRAM_CHAT_ID, config.SYNC_PASSWORD, now=now)
    except Exception as exc:  # TelegramError messages are token-free
        log.warning("Phone sync failed (retrying in %g min): %s", config.SYNC_RETRY_MINUTES, exc)
        _note_failure(data_file, now, exc)
        return "failed"
    with FILE_LOCK:
        state = load_state(data_file)
        state["last_day"] = _local_day(now)
        state["last_sync_at"] = now.isoformat(timespec="seconds")
        save_state(data_file, state)
    if res["status"] == "uploaded":
        log.info("Phone sync: today's upload done (%d files, %.0f KB).",
                 res["files"], res["bytes"] / 1024)
    else:
        log.info("Phone sync: nothing changed since the last upload.")
    return res["status"]


def status(data_file=None, now: datetime | None = None) -> dict:
    """For the header's 📱 chip. ``pending`` = the data changed since the last
    upload (it goes with the next day's sync)."""
    from .. import config

    data_file = data_file or config.DATA_FILE
    state = load_state(data_file)
    try:
        pending = bundle.content_hash(bundle.bundle_files(data_file)) != state.get("sha256")
    except OSError:
        pending = False
    return {
        "set_up": is_set_up(),
        "today_done": synced_today(state, now or _now()),
        "last_sync_at": _parse(state.get("last_sync_at") or state.get("last_check")),
        "last_upload": _parse(state.get("last_upload")),
        "error": state.get("last_error", ""),
        "error_at": _parse(state.get("last_error_at")),
        "pending": pending,
        "retry_minutes": config.SYNC_RETRY_MINUTES,
    }


_thread_started = threading.Event()


def start_sync_thread(first_delay: float = 20.0, retry_seconds: float | None = None) -> bool:
    """Do today's sync soon after start (if today hasn't had one), retrying
    every ``SYNC_RETRY_MINUTES`` until it succeeds. Started from
    ``app.main()`` only."""
    from .. import config

    if not config.SYNC_UPLOAD or _thread_started.is_set():
        return False
    if not is_set_up():
        log.info("Phone sync off: set TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID and "
                 "SYNC_PASSWORD in .env to turn it on.")
        return False
    _thread_started.set()
    retry = retry_seconds if retry_seconds is not None else max(1.0, config.SYNC_RETRY_MINUTES) * 60

    def loop():
        time.sleep(first_delay)
        while maybe_upload() == "failed":
            time.sleep(retry)

    threading.Thread(target=loop, name="phone-sync", daemon=True).start()
    return True


# --------------------------------------------------------------------------
# Phone side
# --------------------------------------------------------------------------
def fetch(dest_dir, token: str, chat_id: str, password: str, current_sha: str = "") -> dict:
    """Download the pinned bundle, decrypt it and write its files into
    ``dest_dir``. Returns the manifest. Raises ``crypto.BadPassword`` on a
    wrong password and ``telegram.TelegramError`` on network trouble; in both
    cases nothing in ``dest_dir`` is touched.

    ``current_sha``: the bundle already on the phone. When the pinned one is
    that same bundle (the PC hasn't uploaded since), nothing is written, so
    what the phone found by itself meanwhile (📱 phone refresh) is kept; the
    manifest comes back with ``"unchanged": True``."""
    doc = telegram.pinned_document(token, chat_id)
    if not doc:
        raise telegram.TelegramError("No synced file is pinned in the bot chat yet. "
                                     "Open the app on the PC first.")
    blob = telegram.download(token, doc["file_id"])
    zipped = crypto.decrypt(blob, password)
    if current_sha:
        manifest = bundle.peek_manifest(zipped)
        if manifest.get("sha256") == current_sha and (Path(dest_dir) / manifest.get("data_file", "")).is_file():
            return {**manifest, "unchanged": True}
    return bundle.restore(zipped, Path(dest_dir))
