"""
Shared HTTP layer.

The original code mixed three access patterns — a module-level pooled
``requests.Session`` in ``func.py``, bare ``requests.get`` calls scattered across
every module, and per-thread sessions rebuilt inside two different functions.
Bare ``requests.get`` opens a fresh TCP+TLS connection per call, which was the
single largest source of latency in the fan-out paths (a 100-episode fetch paid
100 handshakes).

This module gives one pooled, retrying, timeout-defaulted session for the whole
process, plus JSON helpers. It is a drop-in for ``requests``:

    http.get(url, params=..., timeout=...)   ->  requests.Response

Behavioural contract kept identical to the original:
  * ``get()`` returns a Response and does NOT raise for HTTP error status —
    callers that checked ``status_code``/``.ok`` still work.
  * ``raise_for_status()`` remains the caller's choice.
  * A network-level failure still raises, so existing ``try/except`` blocks fire
    exactly as before.
"""
from __future__ import annotations

import threading
from typing import Any, Final

import requests
from requests.adapters import HTTPAdapter

try:  # urllib3 v2 and v1 keep Retry in different places
    from urllib3.util.retry import Retry
except ImportError:  # pragma: no cover
    from requests.packages.urllib3.util.retry import Retry  # type: ignore

from .. import settings
from .logging_setup import get_logger

log = get_logger(__name__)

# Retry only on idempotent verbs and transient upstream failures. TMDB answers
# 429 under fan-out; retrying those is what makes the parallel paths reliable.
_RETRY_STATUS: Final[frozenset[int]] = frozenset({429, 500, 502, 503, 504})


def _build_session() -> requests.Session:
    session = requests.Session()

    retry = Retry(
        total=settings.HTTP_RETRY_TOTAL,
        connect=settings.HTTP_RETRY_TOTAL,
        read=settings.HTTP_RETRY_TOTAL,
        status=settings.HTTP_RETRY_TOTAL,
        backoff_factor=settings.HTTP_RETRY_BACKOFF,
        status_forcelist=sorted(_RETRY_STATUS),
        allowed_methods=frozenset({"GET", "HEAD", "OPTIONS"}),
        raise_on_status=False,
        respect_retry_after_header=True,
    )

    adapter = HTTPAdapter(
        pool_connections=settings.HTTP_POOL_SIZE,
        pool_maxsize=settings.HTTP_POOL_SIZE,
        max_retries=retry,
    )
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update(settings.HEADERS)
    return session


_session_lock = threading.Lock()
_session: requests.Session | None = None


def get_session() -> requests.Session:
    """Process-wide pooled session (thread-safe; ``requests.Session`` is safe for
    concurrent GETs against a shared pooled adapter)."""
    global _session
    if _session is None:
        with _session_lock:
            if _session is None:
                _session = _build_session()
    return _session


def get(url: str, **kwargs: Any) -> requests.Response:
    """Pooled GET with a default timeout.

    Signature-compatible with ``requests.get`` / ``session.get``.
    """
    kwargs.setdefault("timeout", settings.HTTP_DEFAULT_TIMEOUT)
    return get_session().get(url, **kwargs)


def post(url: str, **kwargs: Any) -> requests.Response:
    """Pooled POST with a default timeout.

    Needed for GraphQL endpoints (AniList), which only accept POST.
    Signature-compatible with ``requests.post`` / ``session.post``.
    """
    kwargs.setdefault("timeout", settings.HTTP_DEFAULT_TIMEOUT)
    return get_session().post(url, **kwargs)


def head(url: str, **kwargs: Any) -> requests.Response:
    """Pooled HEAD with a default timeout.

    Used to check whether a remote image exists before putting its URL in front
    of the browser, so a missing file shows a placeholder rather than a broken
    image. Signature-compatible with ``requests.head`` / ``session.head``.
    """
    kwargs.setdefault("timeout", settings.HTTP_DEFAULT_TIMEOUT)
    kwargs.setdefault("allow_redirects", True)
    return get_session().head(url, **kwargs)


def post_json(url: str, default: Any = None, **kwargs: Any) -> Any:
    """POST returning parsed JSON, or ``default`` on any failure."""
    try:
        response = post(url, **kwargs)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        log.warning("POST %s failed: %s", url, exc)
        return default


def get_json(url: str, default: Any = None, **kwargs: Any) -> Any:
    """GET returning parsed JSON, or ``default`` on any failure.

    For the many call sites whose entire body was
    ``try: return requests.get(...).json() except: return None``.
    """
    try:
        response = get(url, **kwargs)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        log.warning("GET %s failed: %s", url, exc)
        return default


def get_text(url: str, default: str = "", **kwargs: Any) -> str:
    """GET returning response text, or ``default`` on any failure."""
    try:
        response = get(url, **kwargs)
        response.raise_for_status()
        return response.text
    except Exception as exc:
        log.warning("GET %s failed: %s", url, exc)
        return default


def close() -> None:
    """Release pooled connections (used on shutdown / in tests)."""
    global _session
    with _session_lock:
        if _session is not None:
            _session.close()
            _session = None


# ---------------------------------------------------------------------------
# Backwards-compatible alias
# ---------------------------------------------------------------------------
# ``main`` did ``from func import session``; migrated code that still refers to a
# bare ``session`` object keeps working, now backed by the retrying pool.
session = get_session()
