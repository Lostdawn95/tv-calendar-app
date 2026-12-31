"""Structured logging.

Replaces the ~180 bare ``print()`` calls of the original with a configured
``logging`` hierarchy. Levels were chosen from the marker each original message
carried (``❌``/"Error" -> ERROR, ``⚠️``/"Warning"/"Skipping" -> WARNING, else INFO),
so operational meaning is preserved rather than flattened.
"""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from typing import Final

from .. import settings

_CONFIGURED = False

_FORMAT: Final[str] = "%(asctime)s %(levelname)-8s %(name)-28s %(message)s"
_DATEFMT: Final[str] = "%H:%M:%S"


class _SafeStreamHandler(logging.StreamHandler):
    """Never let an un-encodable emoji from a log message kill a request.

    The original messages are full of emoji; on a Windows cp1252 console those
    raise UnicodeEncodeError inside logging. Degrade instead of crashing.
    """

    def emit(self, record: logging.LogRecord) -> None:
        try:
            super().emit(record)
        except UnicodeEncodeError:
            try:
                msg = self.format(record).encode("ascii", "replace").decode("ascii")
                self.stream.write(msg + self.terminator)
                self.flush()
            except Exception:  # pragma: no cover - last resort
                self.handleError(record)


def configure(level: str | None = None, logfile: str | None = None) -> None:
    """Idempotently configure root logging for the application."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    resolved = (level or settings.LOG_LEVEL or "INFO").upper()
    root = logging.getLogger()
    root.setLevel(getattr(logging, resolved, logging.INFO))

    formatter = logging.Formatter(_FORMAT, datefmt=_DATEFMT)

    console = _SafeStreamHandler(stream=sys.stdout)
    console.setFormatter(formatter)
    root.addHandler(console)

    target = logfile if logfile is not None else settings.LOG_FILE
    if target:
        file_handler = RotatingFileHandler(
            target, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    # Third-party noise that the original silenced implicitly by not logging.
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Module-level logger; configures the root handler on first use."""
    configure()
    return logging.getLogger(name)
