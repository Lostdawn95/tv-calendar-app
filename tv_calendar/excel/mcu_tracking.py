from __future__ import annotations

"""Storage for the MCU Phases widget's watched checklist.

Click any chip in the MCU Phases widget and it's marked watched here — no
dates, no calendar entry, entirely separate from the Shows sheet. This is a
deliberate design choice: the widget is its own self-contained checklist, and
whether a title happens to also be on the calendar has no bearing on it.
Lives in the same YAML file as everything else, under its own
``mcu_tracked`` key, through the same shared lock as
:mod:`~tv_calendar.excel.repository` and :mod:`~tv_calendar.excel.countdowns`
— see :mod:`~tv_calendar.excel.yaml_backend` for why one lock, one file.
"""

from typing import Any

from ..infra.logging_setup import get_logger
from . import yaml_backend

log = get_logger(__name__)


class MCUTrackingRepository:
    """Read/write access to the manually-tracked MCU titles list."""

    def __init__(self, path: str | None = None) -> None:
        self.path = path   # None means "use the live data file"

    def read(self) -> list[dict[str, Any]]:
        """Every manually-tracked title. Empty list on any failure — a
        corrupt or missing entry should hide, never break the widget."""
        try:
            records = yaml_backend.read_doc(self.path).get("mcu_tracked", [])
        except Exception as exc:
            log.warning("Couldn't read MCU tracking: %s", exc)
            return []
        return [r for r in records if str(r.get("name", "") or "").strip()]

    def add(self, name: str, tmdb_id: int | None, media_type: str) -> None:
        record = {"name": name, "tmdb_id": tmdb_id, "media_type": media_type}

        def mutate(doc):
            doc.setdefault("mcu_tracked", []).append(record)

        yaml_backend.update_doc(mutate, self.path)
        log.info("Manually tracking %r", name)

    def remove(self, name: str, tmdb_id: int | None) -> bool:
        removed = {"value": False}

        def mutate(doc):
            records = doc.setdefault("mcu_tracked", [])
            for index, record in enumerate(records):
                same_id = tmdb_id and record.get("tmdb_id") == tmdb_id
                same_name = str(record.get("name", "")).strip().lower() == name.strip().lower()
                if same_id or (not tmdb_id and same_name):
                    del records[index]
                    removed["value"] = True
                    break

        yaml_backend.update_doc(mutate, self.path)
        if removed["value"]:
            log.info("Stopped tracking %r", name)
        return removed["value"]

    def set_watched_bulk(self, entries: list[dict[str, Any]], watched: bool) -> None:
        """Mark every title in ``entries`` watched (or unwatched) in one
        atomic write — the "mark all watched" button for a whole phase,
        rather than N separate read-modify-write cycles.

        Each entry needs ``name``, ``tmdb_id`` (may be ``None``) and
        ``media_type``. Matching follows the same id-first-then-name rule
        as :meth:`remove`. Already-watched entries are left alone when
        marking watched (no duplicate records); already-absent entries are
        simply skipped when marking unwatched.
        """
        def mutate(doc):
            records = doc.setdefault("mcu_tracked", [])

            def find_index(name: str, tmdb_id: int | None) -> int | None:
                for index, record in enumerate(records):
                    same_id = tmdb_id and record.get("tmdb_id") == tmdb_id
                    same_name = str(record.get("name", "")).strip().lower() == name.strip().lower()
                    if same_id or (not tmdb_id and same_name):
                        return index
                return None

            for entry in entries:
                name = str(entry.get("name", "")).strip()
                if not name:
                    continue
                tmdb_id = entry.get("tmdb_id") or None
                existing = find_index(name, tmdb_id)
                if watched and existing is None:
                    records.append({"name": name, "tmdb_id": tmdb_id,
                                    "media_type": entry.get("media_type", "movie")})
                elif not watched and existing is not None:
                    del records[existing]

        yaml_backend.update_doc(mutate, self.path)
        log.info("Bulk-set watched=%s for %d titles", watched, len(entries))


#: Shared default instance.
repository = MCUTrackingRepository()
