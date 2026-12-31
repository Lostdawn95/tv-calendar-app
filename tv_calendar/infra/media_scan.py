"""💾 Find every video file under a set of folders, fast.

The walk is parallel: each folder is listed (``os.scandir``) on a worker
thread, and the sub-folders it finds are queued straight away, so a deep tree
of folders-in-folders keeps every worker busy. ``scandir`` releases the GIL
while it waits on the disk, which is where a big library spends its time,
so threads give a real speed-up, most of all on network drives and HDDs.

On Windows ``DirEntry`` carries the size, modified time and attributes from
the listing itself, so no file is opened or stat'ed separately.

Skipped: the recycle bin, System Volume Information, "$" folders,
symlinked / junction folders (no loops), and release samples.
"""
from __future__ import annotations

import logging
import os
import queue
import stat as stat_mod
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, Iterable

from ..domain.media_names import VIDEO_EXTS, is_sample

log = logging.getLogger(__name__)

_SKIP_DIRS = {"$recycle.bin", "system volume information", "recycler", "@eadir", ".trash",
              ".trashes", "node_modules", ".git", "lost+found", "windowsapps", "#recycle"}
_REPARSE = getattr(stat_mod, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


@dataclass(frozen=True)
class FoundFile:
    path: str
    root: str          # which of the configured folders it was found under
    size: int
    mtime: float


@dataclass
class ScanResult:
    files: list[FoundFile] = field(default_factory=list)
    folders: int = 0
    errors: int = 0
    missing_roots: list[str] = field(default_factory=list)
    seconds: float = 0.0
    cancelled: bool = False


def top_folders(roots: Iterable[str], missing: list[str] | None = None) -> list[str]:
    """The folders to walk: existing ones, each once, and none inside another."""
    picked: list[tuple[str, str]] = []          # (comparison key, folder as written)
    for raw in roots:
        text = str(raw or "").strip().strip('"').strip()
        if not text:
            continue
        folder = os.path.normpath(os.path.expandvars(os.path.expanduser(text)))
        if not os.path.isdir(folder):
            if missing is not None:
                missing.append(text)
            continue
        key = os.path.normcase(os.path.abspath(folder)).rstrip("\\/") + os.sep
        if any(key.startswith(k) for k, _ in picked):
            continue                             # already inside a listed folder
        picked = [(k, f) for k, f in picked if not k.startswith(key)]
        picked.append((key, folder))
    return [f for _, f in picked]


def _skip_dir(entry: os.DirEntry) -> bool:
    name = entry.name.lower()
    if name in _SKIP_DIRS or name.startswith("$"):
        return True
    try:
        if entry.is_symlink():
            return True
        attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return True
    return bool(attrs & _REPARSE)   # junctions / mount points could loop back up the tree


def _list(folder: str, root: str, exts: frozenset[str]):
    files: list[FoundFile] = []
    subdirs: list[str] = []
    try:
        with os.scandir(folder) as it:
            for entry in it:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if not _skip_dir(entry):
                            subdirs.append(entry.path)
                        continue
                    name = entry.name
                    dot = name.rfind(".")
                    if dot < 0 or name[dot:].lower() not in exts:
                        continue
                    st = entry.stat()
                    if is_sample(entry.path, st.st_size):
                        continue
                    files.append(FoundFile(entry.path, root, st.st_size, st.st_mtime))
                except OSError:
                    continue
    except OSError:
        return root, files, subdirs, False
    return root, files, subdirs, True


def scan(roots: Iterable[str], workers: int = 16, exts: frozenset[str] = VIDEO_EXTS,
         cancel: threading.Event | None = None,
         progress: Callable[[int, int], None] | None = None) -> ScanResult:
    """Every video file under ``roots`` (sub-folders of any depth).

    ``cancel`` stops the walk early (the result says ``cancelled``);
    ``progress(folders, files)`` is called now and then from this thread.
    """
    started = time.perf_counter()
    result = ScanResult()
    chosen = top_folders(roots, result.missing_roots)
    workers = max(1, min(int(workers or 1), 64))
    last_report = 0.0
    if chosen:
        # Finished listings land on a queue (not concurrent.futures.wait, which
        # rescans every pending future each time: quadratic on a big tree).
        done: queue.SimpleQueue = queue.SimpleQueue()
        pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="media-scan")
        outstanding = 0

        def submit(folder: str, root: str) -> None:
            nonlocal outstanding
            outstanding += 1
            pool.submit(_list, folder, root, exts).add_done_callback(done.put)

        try:
            for r in chosen:
                submit(r, r)
            while outstanding:
                if cancel is not None and cancel.is_set():
                    result.cancelled = True
                    break
                try:
                    fut = done.get(timeout=0.5)
                except queue.Empty:
                    continue
                outstanding -= 1
                try:
                    root, files, subdirs, ok = fut.result()
                except Exception:  # pragma: no cover - _list catches OSError itself
                    result.errors += 1
                    continue
                result.folders += 1
                if not ok:
                    result.errors += 1
                result.files.extend(files)
                for sub in subdirs:
                    submit(sub, root)
                if progress is not None and time.perf_counter() - last_report > 0.5:
                    last_report = time.perf_counter()
                    progress(result.folders, len(result.files))
        finally:
            pool.shutdown(wait=not result.cancelled, cancel_futures=True)
    result.seconds = time.perf_counter() - started
    if chosen:
        log.info("💾 Scanned %d folders, %d video files in %.1fs (%d unreadable).",
                 result.folders, len(result.files), result.seconds, result.errors)
    return result
