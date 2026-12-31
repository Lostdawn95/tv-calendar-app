from __future__ import annotations

"""The single YAML data file — one lock, one file, one atomic writer.

Replaces the workbook. Everything the app persists (the shows sheet, the
countdowns list) lives in one YAML document under two top-level keys::

    shows:
      - {Day: Monday, Name: ..., Start date: 25/08/2026, ...}
    countdowns:
      - {Label: ..., Date: ..., Source: custom, ...}

WHY ONE FILE, ONE LOCK
-----------------------
The old workbook kept shows and countdowns as two sheets in one .xlsx, but
``ShowsRepository`` and ``CountdownRepository`` each held their *own*
``threading.RLock``. Two locks guarding one physical file is a real race: a
countdown add and a show edit landing at the same moment could each read the
file, mutate their half, and save — and whichever saved second would silently
discard the other's change. This module is the single choke point both
repositories delegate through, so every read-modify-write cycle, regardless of
which section it touches, is serialised against the others.

ATOMICITY
---------
Writes go to a temp file in the same directory, then ``os.replace()`` onto the
real path. ``os.replace`` is atomic on POSIX and Windows, so a crash or power
loss mid-write leaves either the old file or the new one — never a half-written
one. YAML has no equivalent of a workbook's "at least it's a valid zip"
guarantee, so this matters more here than it did for the old xlsx writer.
"""

import os
import shutil
import threading
from typing import Any, Callable

import yaml

from .. import settings
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

#: Guards every read-modify-write cycle against the data file, shared by both
#: the shows and countdowns repositories — see module docstring.
_LOCK = threading.RLock()

_EMPTY_DOC: dict[str, list] = {"shows": [], "countdowns": [], "mcu_tracked": []}

# PERF: libyaml's C parser/emitter when PyYAML was built with it (the normal
# wheel on Windows/macOS/Linux is). ~10x faster than the pure-Python classes
# and produces the same Python objects / the same YAML. Falls back silently.
_Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_Dumper = getattr(yaml, "CSafeDumper", yaml.SafeDumper)

#: Parsed-document cache: ``{path: ((mtime_ns, size), doc)}``.
#:
#: WHY: one GUI interaction fans out to up to six callbacks (calendar,
#: upcoming, TV shows, countdowns, MCU...), and every one of them re-read and
#: re-parsed this file, often in parallel threads fighting over the GIL. The
#: file only changes when we write it (or the user edits it by hand), so the
#: parse is reused until the file's (mtime, size) fingerprint moves. Our own
#: writes drop the entry explicitly, so a write is always visible to the very
#: next read even if the filesystem's mtime resolution were coarse.
_DOC_CACHE: dict[str, tuple[tuple[int, int], dict[str, list]]] = {}


def _copy_doc(doc: dict[str, Any]) -> dict[str, Any]:
    """Copy deep enough that callers can't corrupt the cache: new top-level
    dict, new section lists, new record dicts. Record values are scalars
    (str/int/float/None), so no deeper copy is needed."""
    out: dict[str, Any] = {}
    for key, value in doc.items():
        if isinstance(value, list):
            out[key] = [dict(r) if isinstance(r, dict) else r for r in value]
        else:
            out[key] = value
    return out


def _fingerprint(path: str) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _resolve(path: str | None) -> str:
    return path or settings.DATA_FILE


def _yaml_safe(value: Any) -> Any:
    """Coerce pandas/NumPy scalars into plain types PyYAML can dump.

    PyYAML's default representer has no idea what to do with ``numpy.int64``,
    ``numpy.float64`` or ``pandas.Timestamp`` — this is the YAML-side
    equivalent of the old ``_excel_safe`` openpyxl helper.
    """
    if value is None:
        return None
    try:
        import pandas as pd
        if isinstance(value, float) and pd.isna(value):
            return None
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        if isinstance(value, pd.Timestamp):
            return value.strftime("%d/%m/%Y")
    except ImportError:
        pass

    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            return value.item()
        except Exception:
            return str(value)
    return value


def _read_doc(path: str | None = None) -> dict[str, list]:
    """The whole document, or an empty skeleton if the file doesn't exist yet.

    Always returns a fresh copy the caller may mutate freely (update_doc's
    mutators do); the parse itself is cached — see ``_DOC_CACHE``.
    """
    path = _resolve(path)
    if not os.path.exists(path):
        return {"shows": [], "countdowns": []}

    fp = _fingerprint(path)
    cached = _DOC_CACHE.get(path)
    if fp is not None and cached is not None and cached[0] == fp:
        return _copy_doc(cached[1])

    try:
        with open(path, "r", encoding="utf-8") as handle:
            doc = yaml.load(handle, Loader=_Loader)
    except Exception as exc:
        log.error("Couldn't parse %s: %s", path, exc)
        return {"shows": [], "countdowns": [], "mcu_tracked": []}

    if not isinstance(doc, dict):
        return {"shows": [], "countdowns": [], "mcu_tracked": []}
    doc.setdefault("shows", [])
    doc.setdefault("countdowns", [])
    doc.setdefault("mcu_tracked", [])
    if doc["shows"] is None:
        doc["shows"] = []
    if doc["countdowns"] is None:
        doc["countdowns"] = []
    if doc["mcu_tracked"] is None:
        doc["mcu_tracked"] = []

    if fp is not None:
        _DOC_CACHE[path] = (fp, doc)
        return _copy_doc(doc)
    return doc


def _write_doc(doc: dict[str, list], path: str | None = None) -> None:
    """Atomic write: temp file in the same directory, then ``os.replace``.

    Serialises every top-level key present in ``doc`` whose value is a list
    of records, rather than a hardcoded ``shows``/``countdowns`` pair — a
    section this backend doesn't yet know about by name (added later, by a
    new repository) must never be silently dropped from what actually lands
    on disk. ``shows`` and ``countdowns`` are still written first, in that
    order, purely so a human opening the file sees the familiar layout
    first; any further keys follow in the order Python encountered them.
    """
    path = _resolve(path)
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    tmp_path = f"{path}.tmp-{os.getpid()}"

    def clean_section(records) -> list[dict]:
        return [{k: _yaml_safe(v) for k, v in record.items()} for record in (records or [])]

    ordered_keys = ["shows", "countdowns"] + [
        k for k in doc.keys() if k not in ("shows", "countdowns")
    ]
    clean = {key: clean_section(doc.get(key, [])) for key in ordered_keys}

    _DOC_CACHE.pop(path, None)
    with open(tmp_path, "w", encoding="utf-8") as handle:
        yaml.dump(clean, handle, Dumper=_Dumper, sort_keys=False, allow_unicode=True,
                  default_flow_style=False, width=100)
    os.replace(tmp_path, path)
    _DOC_CACHE.pop(path, None)


def update_doc(mutator: Callable[[dict[str, list]], None],
               path: str | None = None) -> dict[str, list]:
    """Read, let ``mutator`` change the document in place, write it back.

    The single read-modify-write primitive every mutation in this app goes
    through, so the lock is held for the whole cycle and no two writers can
    interleave. ``path`` defaults to the live data file; tests and isolated
    tooling can point this at a scratch file instead — the module-level lock
    is shared regardless (harmless over-synchronization, never a bug, and
    simpler than per-path locks for an app this size).

    A mutator may return ``False`` (exactly ``False``, not just falsy) to say
    it changed nothing; the backup rotation and the write are then skipped.
    Existing mutators return ``None`` and keep the always-write behaviour.
    """
    with _LOCK:
        doc = _read_doc(path)
        if mutator(doc) is False:
            return doc
        rotating_backup(path=path)
        _write_doc(doc, path)
        return doc


def ensure_file(path: str | None = None) -> None:
    """Create an empty data file if none exists yet."""
    resolved = _resolve(path)
    with _LOCK:
        if not os.path.exists(resolved):
            _write_doc(dict(_EMPTY_DOC), resolved)
            log.info("Created data file %s", resolved)


def read_doc(path: str | None = None) -> dict[str, list]:
    """A snapshot of the whole document. Callers should not mutate it."""
    with _LOCK:
        return _read_doc(path)


def backup_base(path: str) -> str:
    """The path backups of ``path`` are named after (``<base>.bak1`` …).

    Your own data file is backed up into ``settings.BACKUP_DIR`` (the
    project's Backup/Data folder); any other file (a test copy) beside itself.
    """
    target = settings.BACKUP_DIR
    if target and os.path.abspath(path) == os.path.abspath(settings.DATA_FILE):
        os.makedirs(target, exist_ok=True)
        return os.path.join(target, os.path.basename(path))
    return path


def backup(suffix: str = ".bak", path: str | None = None) -> str | None:
    """Side-copy before a destructive operation."""
    path = _resolve(path)
    if not os.path.exists(path):
        return None
    try:
        destination = f"{backup_base(path)}{suffix}"
        shutil.copy2(path, destination)
        return destination
    except Exception as exc:
        log.warning("Backup failed: %s", exc)
        return None


def rotating_backup(keep: int = 3, path: str | None = None) -> str | None:
    """Snapshot before a save, keeping the ``keep`` most recent.

    Called from inside :func:`update_doc`, so every persisted change is
    recoverable without the backups growing without bound. Best-effort: a
    failure here never blocks the actual save.
    """
    path = _resolve(path)
    if not os.path.exists(path):
        return None
    try:
        base = backup_base(path)
        for index in range(keep - 1, 0, -1):
            older = f"{base}.bak{index}"
            newer = f"{base}.bak{index + 1}"
            if os.path.exists(older):
                shutil.copy2(older, newer)
        destination = f"{base}.bak1"
        shutil.copy2(path, destination)
        return destination
    except Exception as exc:
        log.warning("Rotating backup failed (continuing with save): %s", exc)
        return None
