"""
Shared mutable application state.

The original kept ``xlsx``, ``current_month``, ``current_year``,
``tv_dict_by_day``, ``movie_dict_by_day``, ``MAX_NAME_LENGTH`` and friends as
module globals in ``main.py``, mutated from inside callbacks via ``global xlsx``.
That works only while every callback shares one module namespace — which is
exactly what stops the file being split up.

Splitting the callbacks into packages therefore requires one explicit, shared
state object. ``global xlsx`` becomes ``state.xlsx``; the read/write semantics
are unchanged, but the ownership is now visible and the mutation is guarded.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd

from .excel.repository import ShowsRepository, repository
from .infra.logging_setup import get_logger

log = get_logger(__name__)


@dataclass
class AppState:
    """Process-wide state for the calendar app."""

    #: The shows sheet as loaded/refreshed from the workbook.
    xlsx: pd.DataFrame = field(default_factory=pd.DataFrame)

    #: Per-weekday maps built from :attr:`xlsx`.
    tv_dict_by_day: dict[str, Any] = field(default_factory=dict)
    movie_dict_by_day: dict[str, Any] = field(default_factory=dict)

    #: Rendered month.
    current_year: int = field(default_factory=lambda: date.today().year)
    current_month: int = field(default_factory=lambda: date.today().month)

    #: Calendar layout metrics derived from the data.
    max_name_length: int = 15
    max_shows_per_day: int = 3

    #: Ratings side-panel visibility (was a bare module global).
    rating_panel_open: bool = False

    repository: ShowsRepository = field(default=repository)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    # -- derived metrics ---------------------------------------------------

    def recompute_dimensions(self) -> tuple[int, int]:
        """Port of ``analyze_data_dimensions`` — identical defaults and floors."""
        max_name_length = 0
        max_shows_per_day = 0

        if self.xlsx.empty:
            self.max_name_length, self.max_shows_per_day = 15, 3
            return 15, 3

        if "Name" in self.xlsx.columns:
            max_len = self.xlsx["Name"].astype(str).str.len().max()
            if pd.notna(max_len):
                max_name_length = max(max_name_length, max_len)

        if "Day" in self.xlsx.columns:
            day_counts = self.xlsx["Day"].value_counts()
            if not day_counts.empty:
                max_shows_per_day = max(day_counts.max(), 3)

        self.max_name_length = max(int(max_name_length), 15)
        self.max_shows_per_day = max(int(max_shows_per_day), 3)
        return self.max_name_length, self.max_shows_per_day

    # -- data refresh ------------------------------------------------------

    def set_frame(self, frame: pd.DataFrame) -> None:
        """Swap in a new shows frame and refresh derived metrics."""
        with self._lock:
            self.xlsx = frame
            self.recompute_dimensions()

    def rebuild_day_maps(self) -> None:
        """Rebuild the per-weekday TV/movie maps from the current frame."""
        from .domain.schedule import build_tv_and_movie_dicts_by_day_show

        with self._lock:
            self.tv_dict_by_day, self.movie_dict_by_day = (
                build_tv_and_movie_dicts_by_day_show(self.xlsx)
            )

    def reload(self) -> pd.DataFrame:
        """Re-read the workbook without touching the network."""
        self.set_frame(self.repository.read())
        return self.xlsx


#: The single shared instance imported everywhere the globals used to be read.
state = AppState()
