#!/usr/bin/env python3
"""Entrypoint for the TV Calendar Tracker.

    python run.py

Your keys and settings are read from ``.env`` (see .env.example and README.md).
"""
from __future__ import annotations

import sys

# Boot speed: Dash imports IPython (~0.6s) only to ask "am I in a notebook?".
# Launched from a terminal the answer is always no, so mark it unavailable;
# Dash treats that as "no notebook" exactly as when IPython isn't installed.
# Under Jupyter/Spyder IPython is already loaded and is left alone.
if __name__ == "__main__" and "IPython" not in sys.modules:
    sys.modules["IPython"] = None  # type: ignore[assignment]

from tv_calendar.app import main

if __name__ == "__main__":
    sys.exit(main())
