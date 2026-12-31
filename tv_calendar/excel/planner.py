"""Storage for the 🍿 Watch Planner: which shows you're stacking up to binge
and which movies you still need to watch.

Lives in the same YAML file as everything else, under its own ``planner`` key,
through the shared lock in :mod:`~tv_calendar.excel.yaml_backend`, so it rides
along with the backups and the phone sync. Each record points at a row of your
list by its ``Show ID``::

    planner:
    - Show ID: tv-60625
      Name: Rick and Morty
      Kind: binge          # binge (TV) | movie
      Added: '2026-12-22'

A title that isn't on your calendar (picked from the TMDB search) also
carries what's needed to look it up, and its Show ID is the one it would get
on the calendar, so adding it there later simply takes over::

    - Show ID: movie-687163
      Name: Project Hail Mary
      Kind: movie
      Added: '2026-12-22'
      TMDB ID: 687163
      Type: movie
      Year: '2026'
"""
from __future__ import annotations

from datetime import date
from typing import Any

from ..infra.logging_setup import get_logger
from . import yaml_backend

log = get_logger(__name__)

BINGE, MOVIE = "binge", "movie"
KEY = "planner"


class PlannerRepository:
    def __init__(self, path: str | None = None) -> None:
        self.path = path   # None means "use the live data file"

    def read(self) -> list[dict[str, Any]]:
        try:
            records = yaml_backend.read_doc(self.path).get(KEY) or []
        except Exception as exc:
            log.warning("Couldn't read the watch planner: %s", exc)
            return []
        return [r for r in records if str(r.get("Show ID", "") or "").strip()]

    def add(self, show_id: str, name: str, kind: str, today: date | None = None,
            tmdb_id: int | None = None, media_type: str | None = None, year: str = "") -> bool:
        """Plan a title (no-op if it's already planned). Returns True if added.

        ``tmdb_id`` / ``media_type`` / ``year`` are stored for titles that
        aren't on your calendar (found through the TMDB search), so the
        planner can look them up on its own."""
        show_id = str(show_id).strip()
        if not show_id or kind not in (BINGE, MOVIE):
            return False
        added = {"value": False}

        def mutate(doc):
            records = doc.get(KEY)
            if records is None:
                records = doc[KEY] = []
            if any(str(r.get("Show ID")) == show_id for r in records):
                return False
            record = {"Show ID": show_id, "Name": name, "Kind": kind,
                      "Added": (today or date.today()).isoformat()}
            if tmdb_id:
                record.update({"TMDB ID": int(tmdb_id), "Type": media_type or "tv", "Year": str(year or "")})
            records.append(record)
            added["value"] = True
            return None

        yaml_backend.update_doc(mutate, self.path)
        if added["value"]:
            log.info("Watch planner: added %r (%s)", name, kind)
        return added["value"]

    def remove(self, show_id: str) -> bool:
        show_id = str(show_id).strip()
        removed = {"value": False}

        def mutate(doc):
            records = doc.get(KEY) or []
            kept = [r for r in records if str(r.get("Show ID")) != show_id]
            if len(kept) == len(records):
                return False
            doc[KEY] = kept
            removed["value"] = True
            return None

        yaml_backend.update_doc(mutate, self.path)
        return removed["value"]


#: Shared default instance.
repository = PlannerRepository()
