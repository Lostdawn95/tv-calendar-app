"""
Caching primitives.

Why this exists
---------------
Profiling a single interaction (ticking a "watched" checkbox) showed the
``refresh-trigger`` store fanning out into ``update_excel_with_air_dates`` **and**
``build_tv_and_movie_dicts_by_day_show``, together issuing several hundred TMDB
round-trips — for an action that only writes one cell in the ``Watched`` column
and cannot possibly have changed any air date.

The fix is not to change the callback graph (that would risk behaviour drift) but
to make the redundant reads free. These caches return *the same data the network
would have returned*, so every downstream calculation is unchanged.

Three properties matter for correctness here:

**Copy-on-return.** Callers mutate what they get back — ``infer_season_numbers``
sorts the episode list in place, ``_process_row`` injects ``TMDB ID`` into each
episode dict, ``apply_smart_season_numbering`` rewrites ``Season``/``Episode``.
Handing out the cached object itself would let one caller corrupt the next one's
data. Entries are therefore deep-copied on the way out. A deep copy of ~50 dicts
costs microseconds against a ~100 ms network call.

**Single-flight.** The fan-out runs 32 threads. Without coordination, N threads
missing on the same key all issue the same request. A per-key lock means the
first thread fetches and the rest wait for its result.

**Explicit-refresh honesty.** A TTL cache that also swallowed the user's
"🔄 Refresh Updatable Dates" click would be a bug, not an optimisation. Use
:func:`bypass` around that path so a deliberate refresh always hits the network.
"""
from __future__ import annotations

import copy as _copy
import datetime as _dt
import functools
import threading
import time
from typing import Any, Callable, TypeVar

from .. import settings
from .logging_setup import get_logger

log = get_logger(__name__)

F = TypeVar("F", bound=Callable[..., Any])

#: Default entry lifetime. Air dates and season line-ups do not change on the
#: timescale of a UI interaction, so anything in the tens of seconds removes the
#: redundant fetches while keeping the app responsive to real upstream edits.
DEFAULT_TTL_SECONDS: float = settings.CACHE_TTL_SECONDS

_registry: list["_TTLCache"] = []
_registry_lock = threading.Lock()

#: Thread-local bypass flag, set by :func:`bypass`.
_local = threading.local()


def _bypassing() -> bool:
    return getattr(_local, "bypass", False)


class bypass:
    """Context manager forcing cache misses on the current thread.

    Used for explicitly user-requested refreshes::

        with bypass():
            frame = update_excel_with_air_dates(path)

    Results computed inside the block still *populate* the cache, so subsequent
    incidental reads benefit from the fresh values.
    """

    def __enter__(self) -> "bypass":
        self._previous = getattr(_local, "bypass", False)
        _local.bypass = True
        return self

    def __exit__(self, *exc: Any) -> None:
        _local.bypass = self._previous


class _TTLCache:
    """Backing store for one decorated function."""

    __slots__ = ("ttl", "stale", "copy", "name", "_data", "_lock", "_keylocks",
                 "_refreshing", "hits", "misses", "stale_hits")

    def __init__(self, ttl: float, copy_result: bool, name: str, stale: float = 0.0) -> None:
        self.ttl = ttl
        self.stale = max(0.0, float(stale or 0.0))
        self.copy = copy_result
        self.name = name
        self._data: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self._keylocks: dict[Any, threading.Lock] = {}
        self._refreshing: set[Any] = set()
        self.hits = 0
        self.misses = 0
        self.stale_hits = 0

    def get_stale(self, key: Any) -> tuple[bool, Any]:
        """An expired-but-within-``stale`` entry, if any (does not evict)."""
        if not self.stale:
            return False, None
        now = time.monotonic()
        with self._lock:
            entry = self._data.get(key)
            if entry is not None and now - entry[0] < self.ttl + self.stale:
                self.stale_hits += 1
                return True, entry[1]
        return False, None

    def claim_refresh(self, key: Any) -> bool:
        """True for exactly one caller per key until :meth:`release_refresh`."""
        with self._lock:
            if key in self._refreshing:
                return False
            self._refreshing.add(key)
            return True

    def release_refresh(self, key: Any) -> None:
        with self._lock:
            self._refreshing.discard(key)

    def _keylock(self, key: Any) -> threading.Lock:
        with self._lock:
            lock = self._keylocks.get(key)
            if lock is None:
                lock = self._keylocks[key] = threading.Lock()
            return lock

    def get(self, key: Any) -> tuple[bool, Any]:
        now = time.monotonic()
        with self._lock:
            entry = self._data.get(key)
            if entry is not None and now - entry[0] < self.ttl:
                self.hits += 1
                return True, entry[1]
            # Keep an expired entry around while it can still be served
            # stale; evict only once it is past the stale window too.
            if entry is not None and now - entry[0] >= self.ttl + self.stale:
                del self._data[key]
        return False, None

    def set(self, key: Any, value: Any) -> None:
        with self._lock:
            self._data[key] = (time.monotonic(), value)
            self.misses += 1

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "name": self.name,
                "entries": len(self._data),
                "hits": self.hits,
                "misses": self.misses,
                "stale_hits": self.stale_hits,
            }


#: Types that are immutable, so a "copy" can hand back the very same object.
_ATOMIC_TYPES: frozenset[type] = frozenset({
    str, bytes, int, float, complex, bool, type(None),
    _dt.date, _dt.datetime, _dt.time, _dt.timedelta,
})


def _fast_copy(value: Any) -> Any:
    """Equivalent of ``copy.deepcopy`` for the JSON-shaped values these caches
    hold (lists/dicts/tuples of scalars), without deepcopy's per-object memo
    bookkeeping.

    PERF: the cached TMDB episode lists are a few hundred flat dicts each and
    are copied on EVERY read (the calendar, Upcoming and the air-date pass all
    read them). ``deepcopy`` spent ~0.6 ms per 100-episode list; this walk
    costs ~0.01 ms. Exact-type checks (``type(x) is list``, not isinstance)
    mean a subclass — a namedtuple, a defaultdict, a DataFrame — is never
    rebuilt as its base type; anything not plainly JSON-shaped still goes
    through ``deepcopy`` exactly as before. The result is a structure that
    shares no mutable container with the cache, which is the only property
    callers rely on (see the module docstring, "Copy-on-return").
    """
    kind = type(value)
    if kind in _ATOMIC_TYPES:
        return value
    if kind is list:
        return [_fast_copy(item) for item in value]
    if kind is dict:
        return {key: _fast_copy(item) for key, item in value.items()}
    if kind is tuple:
        return tuple(_fast_copy(item) for item in value)
    return _copy.deepcopy(value)


def _copy_out(cache: "_TTLCache", value: Any) -> Any:
    """What a caller receives: an independent copy, unless the cache was
    declared ``copy_result=False`` (immutable results)."""
    if not cache.copy:
        return value
    try:
        return _fast_copy(value)
    except RecursionError:  # pragma: no cover - self-referencing structure
        return _copy.deepcopy(value)


def _refresh_in_background(cache: "_TTLCache", func: Callable[..., Any],
                           key: Any, args: tuple, kwargs: dict) -> None:
    """Recompute one entry off the request thread (stale-while-revalidate).

    ``claim_refresh`` guarantees one refresher per key. A failure keeps the
    stale value in place (it'll be retried on the next stale read) — a slow
    or dead upstream must never turn a served-stale page into an error.
    """
    if not cache.claim_refresh(key):
        return

    def run() -> None:
        try:
            with cache._keylock(key):
                value = func(*args, **kwargs)
                cache.set(key, value)
        except Exception as exc:  # pragma: no cover - defensive
            log.debug("Background refresh of %s failed: %s", cache.name, exc)
        finally:
            cache.release_refresh(key)

    threading.Thread(target=run, name=f"swr-{cache.name}", daemon=True).start()


def ttl_cache(
    ttl: float = DEFAULT_TTL_SECONDS,
    copy_result: bool = True,
    typed_key: Callable[..., Any] | None = None,
    stale: float = 0.0,
) -> Callable[[F], F]:
    """Memoise a function for ``ttl`` seconds.

    Args:
        ttl: Entry lifetime in seconds.
        copy_result: Deep-copy values on the way out. **Leave this on** for any
            function returning a mutable structure the caller might modify.
            Only disable for immutable results (str, int, tuple of scalars).
        typed_key: Optional custom key builder, for arguments that are not
            hashable or whose identity should not participate in the key.
        stale: Stale-while-revalidate window in seconds (default 0 = off,
            i.e. the original behaviour). For ``stale`` seconds after an entry
            expires, a call returns the expired value immediately and kicks
            off ONE background recompute, so the user never waits on the
            network just because the TTL happened to lapse while the app sat
            idle. Past ``ttl + stale`` the call blocks and fetches as before.
            :func:`invalidate_all` and :class:`bypass` are unaffected — an
            explicit refresh still always hits the network synchronously.

    The wrapper exposes ``cache_clear()`` and ``cache_stats()``.
    """

    def decorator(func: F) -> F:
        cache = _TTLCache(ttl, copy_result, f"{func.__module__}.{func.__qualname__}", stale)
        with _registry_lock:
            _registry.append(cache)

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if _bypassing():
                value = func(*args, **kwargs)
                try:
                    key = typed_key(*args, **kwargs) if typed_key else _make_key(args, kwargs)
                    cache.set(key, value)
                except TypeError:
                    pass
                return _copy_out(cache, value)

            try:
                key = typed_key(*args, **kwargs) if typed_key else _make_key(args, kwargs)
            except TypeError:
                # Unhashable argument: fall back to calling through.
                return func(*args, **kwargs)

            found, value = cache.get(key)
            if found:
                return _copy_out(cache, value)

            # Stale-while-revalidate (opt-in): serve the expired value now,
            # refresh it off-thread.
            found, value = cache.get_stale(key)
            if found:
                _refresh_in_background(cache, func, key, args, kwargs)
                return _copy_out(cache, value)

            # Single-flight: only one thread computes a given key.
            with cache._keylock(key):
                found, value = cache.get(key)
                if found:
                    return _copy_out(cache, value)
                value = func(*args, **kwargs)
                cache.set(key, value)

            return _copy_out(cache, value)

        wrapper.cache_clear = cache.clear  # type: ignore[attr-defined]
        wrapper.cache_stats = cache.stats  # type: ignore[attr-defined]
        return wrapper  # type: ignore[return-value]

    return decorator


def _make_key(args: tuple, kwargs: dict) -> tuple:
    if kwargs:
        return (args, tuple(sorted(kwargs.items())))
    return args


def invalidate_all() -> None:
    """Drop every cached entry. Called after the workbook changes on disk."""
    with _registry_lock:
        caches = list(_registry)
    for cache in caches:
        cache.clear()
    log.debug("Invalidated %d caches", len(caches))


def all_stats() -> list[dict[str, Any]]:
    """Hit/miss counters for every registered cache (diagnostics)."""
    with _registry_lock:
        return [cache.stats() for cache in _registry]
