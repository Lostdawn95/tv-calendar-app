"""💾 Downloads tracker: what's on disk, kept up to date in the background.

* Folders come from the 💾 widget (saved in ``<data>.media.json``), or from
  ``MEDIA_DIRS`` until the widget has been used. No folders, no scanning.
* A scan walks every folder in parallel (:mod:`tv_calendar.infra.media_scan`),
  reads each file name (:mod:`tv_calendar.domain.media_names`) and matches it
  to your calendar rows and planner titles (:mod:`tv_calendar.domain.downloads`).
* It runs shortly after start-up, then every ``MEDIA_SCAN_MINUTES``, on the
  widget's "Scan now", and again (from memory, without touching the disk)
  when your list changes.
* The result is saved, so the 💾 badges are there at the next start straight
  away, before the first scan finishes.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path

from .. import config
from ..domain import downloads as dl
from ..domain.media_names import Parsed, parse_path

log = logging.getLogger(__name__)

FILE_LOCK = threading.Lock()          # the JSON file (shutdown waits on it)
_SCAN_LOCK = threading.Lock()         # one scan at a time
_STATE_LOCK = threading.Lock()


def store_path(data_file: str | os.PathLike | None = None) -> Path:
    p = Path(data_file or config.DATA_FILE)
    return p.with_name(p.stem + ".media.json")


class _State:
    def __init__(self) -> None:
        self.loaded_for: str | None = None
        self.folders: list[str] | None = None     # None = never set in the widget
        self.library = dl.Library()
        self.info: dict = {}                       # scanned_at, seconds, folders, errors, missing
        self.version = 0
        self.running = False
        self.progress = (0, 0)                     # folders listed, files found
        self.files: list[tuple[str, str, float]] = []   # (path, root, mtime) of the last scan
        self.titles_sig: tuple = ()
        self.wake = threading.Event()
        self.requested = False


_state = _State()
_parse_cache: dict[tuple[str, str], Parsed | None] = {}


# ---------------------------------------------------------------------------
# Saved state
# ---------------------------------------------------------------------------
def _ensure_loaded() -> None:
    path = str(store_path())
    if _state.loaded_for == path:
        return
    with _STATE_LOCK:
        if _state.loaded_for == path:
            return
        _state.loaded_for = path
        _state.folders, _state.library, _state.info = None, dl.Library(), {}
        _state.files, _state.titles_sig = [], ()
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            folders = raw.get("folders")
            _state.folders = [str(f) for f in folders] if isinstance(folders, list) else None
            _state.library = dl.Library.from_json(raw.get("library"))
            _state.info = dict(raw.get("info") or {})
        except FileNotFoundError:
            pass
        except Exception as exc:  # a broken file must never stop the app
            log.warning("💾 Downloads file unreadable (%s); starting fresh.", exc)


def _save() -> None:
    path = store_path()
    payload = {"folders": _state.folders, "info": _state.info, "library": _state.library.to_json()}
    with FILE_LOCK:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)


def folders() -> list[str]:
    _ensure_loaded()
    if _state.folders is not None:
        return list(_state.folders)
    return list(getattr(config, "MEDIA_DIRS", ()) or ())


def set_folders(paths) -> list[str]:
    """Save the folder list (blank lines and repeats dropped) and ask for a scan."""
    _ensure_loaded()
    clean = []
    for p in paths or []:
        p = str(p or "").strip().strip('"').strip()
        if p and p.lower() not in {c.lower() for c in clean}:
            clean.append(p)
    with _STATE_LOCK:
        _state.folders = clean
        if not clean:
            _state.library, _state.info, _state.files = dl.Library(), {}, []
            _state.version += 1
    _save()
    if clean:
        request_scan()
    return clean


def library() -> dl.Library:
    _ensure_loaded()
    return _state.library


def version() -> int:
    _ensure_loaded()
    return _state.version


def status() -> dict:
    _ensure_loaded()
    busy = _state.running or (_state.requested and bool(folders()))   # queued counts as running
    return {**_state.info, "running": busy, "progress": _state.progress, "folders": folders()}


# ---------------------------------------------------------------------------
# What to match against
# ---------------------------------------------------------------------------
def _int(v) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _year(text) -> int | None:
    s = str(text or "").strip()
    for part in (s[-4:], s[:4]):
        if part.isdigit() and part[:2] in ("19", "20"):
            return int(part)
    return None


def collect_titles() -> list[dl.Title]:
    """Every show and movie on the calendar, plus planner-only titles, with
    all the names they go by."""
    from ..api.tmdb import get_alternative_titles, get_media_profile
    from ..domain.identity import row_show_id
    from ..excel.planner import repository as planner_repo
    from ..excel.service import load_current_data
    from ..infra.prefetch import prefetch

    raw: list[tuple[str, str, str, int | None, int | None]] = []   # sid, kind, name, tmdb, year
    frame = load_current_data()
    if frame is not None and not frame.empty:
        for _, row in frame.iterrows():
            kind = str(row.get("Type", "") or "tv").strip().lower()
            if kind not in ("tv", "movie"):
                continue
            sid = row_show_id(row)
            if not sid:
                continue
            year = _year(row.get("Start date")) if kind == "movie" else None
            raw.append((sid, kind, str(row.get("Name", "") or "").strip(), _int(row.get("TMDB ID")), year))
    seen = {r[0] for r in raw}
    try:
        for rec in planner_repo.read():
            sid = str(rec.get("Show ID") or "")
            tid = _int(rec.get("TMDB ID"))
            kind = str(rec.get("Type") or "").lower()
            if sid and sid not in seen and tid and kind in ("tv", "movie"):
                raw.append((sid, kind, str(rec.get("Name") or ""), tid, _int(rec.get("Year"))))
                seen.add(sid)
    except Exception as exc:
        log.debug("💾 planner titles skipped: %s", exc)

    lookups = list(dict.fromkeys((kind, tid) for _, kind, _, tid, _ in raw if tid))
    prefetch(lambda p: get_media_profile(p[1], p[0]), lookups, workers=10, label="profiles for downloads")
    tv = [p for p in lookups if p[0] == "tv"]
    prefetch(lambda p: get_alternative_titles(p[1], "tv"), tv, workers=10, label="alt titles for downloads")

    titles = []
    for sid, kind, name, tid, year in raw:
        names = [name]
        if tid:
            try:
                profile = get_media_profile(tid, kind)
                if profile and profile.name:
                    names.append(profile.name)
                    if kind == "movie" and not year:
                        year = profile.first_year
            except Exception:
                pass
            if kind == "tv":
                try:
                    names.extend(get_alternative_titles(tid, "tv"))
                except Exception:
                    pass
        titles.append(dl.Title(sid, kind, tuple(n for n in dict.fromkeys(names) if n), year))
    return titles


def _episodes_for(title: dl.Title):
    from ..domain.episodes import get_show_episode_details

    tid = _int(title.show_id.split("-", 1)[1]) if "-" in title.show_id else None
    return get_show_episode_details(tid) if tid else []


def _parse(path: str, root: str) -> Parsed | None:
    key = (path, root)
    if key not in _parse_cache:
        if len(_parse_cache) > 400_000:
            _parse_cache.clear()
        _parse_cache[key] = parse_path(path, root)
    return _parse_cache[key]


def _match(files, titles) -> dl.Library:
    parsed = ((path, mtime, _parse(path, root)) for path, root, mtime in files)
    return dl.build_library(parsed, titles, _episodes_for)


def _publish(lib: dl.Library) -> bool:
    """Swap in a new result; True if anything a badge shows changed."""
    old = _state.library
    changed = (lib.episodes != old.episodes or lib.movies != old.movies or lib.aliases != old.aliases)
    with _STATE_LOCK:
        _state.library = lib
        if changed:
            _state.version += 1
    return changed


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------
def scan_now() -> dict:
    """Walk the folders and match. Returns the new status (or the running one)."""
    from ..infra.media_scan import scan

    _ensure_loaded()
    roots = folders()
    if not roots:
        _state.requested = False
        return status()
    if not _SCAN_LOCK.acquire(blocking=False):
        return status()
    try:
        _state.running, _state.progress, _state.requested = True, (0, 0), False
        result = scan(roots, workers=int(getattr(config, "MEDIA_SCAN_WORKERS", 16) or 16),
                      progress=lambda d, f: setattr(_state, "progress", (d, f)))
        _state.files = [(f.path, f.root, f.mtime) for f in result.files]
        titles = collect_titles()
        _state.titles_sig = _signature(titles)
        lib = _match(_state.files, titles)
        _state.info = {"scanned_at": datetime.now().isoformat(timespec="seconds"),
                       "seconds": round(result.seconds, 1), "folders_listed": result.folders,
                       "errors": result.errors, "missing": result.missing_roots}
        changed = _publish(lib)
        _save()
        log.info("💾 %d video files, %d matched to your list (%s).", lib.files, lib.matched,
                 "changed" if changed else "no change")
    except Exception as exc:
        log.warning("💾 Downloads scan failed: %s", exc)
    finally:
        _state.running = False
        _SCAN_LOCK.release()
    return status()


def _signature(titles) -> tuple:
    return tuple(sorted((t.show_id, t.names, t.year) for t in titles))


def rematch_if_list_changed() -> bool:
    """Your list changed (a show added, renamed, removed): match the files of
    the last scan again, without touching the disk."""
    if not _state.files or _state.running or not _SCAN_LOCK.acquire(blocking=False):
        return False
    try:
        titles = collect_titles()
        sig = _signature(titles)
        if sig == _state.titles_sig:
            return False
        _state.titles_sig = sig
        changed = _publish(_match(_state.files, titles))
        if changed:
            _save()
        return changed
    except Exception as exc:
        log.warning("💾 Re-match failed: %s", exc)
        return False
    finally:
        _SCAN_LOCK.release()


def request_scan() -> None:
    """Ask the background thread to scan soon (or scan on a thread of its own
    when the loop isn't running, e.g. MEDIA_SCAN=0)."""
    _state.requested = True
    if _loop_started.is_set():
        _state.wake.set()
    else:
        threading.Thread(target=_scan_until_done, name="media-scan-once", daemon=True).start()


def _scan_until_done() -> None:
    while _state.requested and folders():
        if _SCAN_LOCK.locked():      # one is running: go again once it's done
            time.sleep(0.5)
            continue
        scan_now()


_loop_started = threading.Event()


def start_thread(data_ready: threading.Event | None = None, first_delay: float = 8.0) -> bool:
    """Scan a few seconds after start-up, then every MEDIA_SCAN_MINUTES; check
    once a minute whether the list changed. Started from app.main() only."""
    if not getattr(config, "MEDIA_SCAN", True) or _loop_started.is_set():
        return False
    _loop_started.set()
    every = max(1, int(getattr(config, "MEDIA_SCAN_MINUTES", 30) or 30)) * 60

    def loop():
        time.sleep(first_delay)
        if data_ready is not None:
            data_ready.wait(timeout=600)
        last_scan = 0.0
        data_mtime = None
        while True:
            try:
                if folders() and (_state.requested or time.monotonic() - last_scan >= every):
                    scan_now()
                    last_scan = time.monotonic()
                    data_mtime = _data_mtime()
                elif _data_mtime() != data_mtime:
                    data_mtime = _data_mtime()
                    rematch_if_list_changed()
            except Exception as exc:  # the loop must survive anything
                log.warning("💾 Downloads loop: %s", exc)
            _state.wake.wait(timeout=60)
            _state.wake.clear()

    threading.Thread(target=loop, name="media-watch", daemon=True).start()
    return True


def _data_mtime():
    try:
        return os.path.getmtime(config.DATA_FILE)
    except OSError:
        return None


def reset_for_tests() -> None:
    global _state
    _state = _State()
    _parse_cache.clear()
