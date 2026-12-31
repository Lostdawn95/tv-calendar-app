from __future__ import annotations

"""Concurrent cache warming.

Every network lookup in this app is memoised (:func:`~tv_calendar.infra.cache.ttl_cache`
or :func:`functools.lru_cache`). What used to cost seconds was not the lookups
themselves but *calling them one row at a time*, so a cold panel paid the
latency of every request end to end.

:func:`prefetch` runs a batch of those calls through a small thread pool before
the render loop starts, so the loop reads warm caches and the wall-clock cost
collapses to roughly the slowest single request rather than their sum.
"""

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Iterable

from .logging_setup import get_logger

log = get_logger(__name__)


def prefetch(fn: Callable[..., Any], arguments: Iterable[Any],
             workers: int = 8, label: str = "") -> None:
    """Warm ``fn``'s cache for every argument in ``arguments``, concurrently.

    Arguments are deduplicated (a rolling show contributes one row per upcoming
    episode, so the raw lists repeat heavily) and ``None`` is dropped.

    Exceptions are swallowed on purpose: each of these lookups already returns
    a safe fallback when called directly, and the render path calls them again
    anyway. A prefetch failure must never be worse than not prefetching — the
    row simply pays for its own request, exactly as it did before.
    """
    unique = [a for a in dict.fromkeys(arguments) if a is not None]
    if not unique:
        return

    started = time.time()
    with ThreadPoolExecutor(max_workers=min(workers, len(unique))) as pool:
        futures = [pool.submit(fn, arg) for arg in unique]
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as e:
                log.debug(f"prefetch {label} failed: {e}")
    log.debug(f"prefetched {len(unique)} {label} in {time.time() - started:.2f}s")
