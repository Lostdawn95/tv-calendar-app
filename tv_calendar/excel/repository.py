"""
Shows data access layer.

WHY THIS EXISTS
----------------
The rest of the app — 30+ callback and domain modules — is written against one
contract: ``repository.read()`` returns a ``pandas.DataFrame`` with a known set
of columns, and ``repository.write_frame(df)`` / ``.append_show(values)``
persist it. That contract is exactly what this class still provides.

What changed underneath is the storage format: this used to open and rewrite
an XLSX workbook cell-by-cell through openpyxl (to preserve formatting on
every save). It now delegates to :mod:`tv_calendar.excel.yaml_backend`, a
single YAML file shared with the countdowns list. Every caller of this class —
``load_current_data``, the search-add flow, the pencil-edit modal, the watched
checkbox — needed **zero changes**, because the DataFrame in, DataFrame out
shape never moved.
"""
from __future__ import annotations

from typing import Any, Final, Sequence

import pandas as pd

from .. import settings
from ..infra.logging_setup import get_logger
from . import yaml_backend

log = get_logger(__name__)

#: Canonical column order for the DataFrame this repository hands back.
#: "Show ID" is assigned lazily by ``domain.identity.assign_show_ids`` on
#: startup, not present on a freshly appended row — same as before.
REQUIRED_COLUMNS: Final[tuple[str, ...]] = (
    "Day", "Name", "Link", "Start date", "End date", "Watched",
    "Type", "Anime", "TMDB ID", "Updatable", "ShiftOffset",
)

#: Positional order ``append_show`` receives values in — unchanged from the
#: workbook era, since ``excel.service.add_show_to_excel`` builds its list in
#: this exact order.
APPEND_COLUMN_ORDER: Final[tuple[str, ...]] = (
    "Day", "Name", "TMDB ID", "Link", "Start date", "End date", "Watched",
    "Type", "Anime", "Updatable", "ShiftOffset",
)

#: The DataFrame's actual column order — append order plus the id column,
#: matching what the workbook physically had.
CANONICAL_COLUMNS: Final[tuple[str, ...]] = APPEND_COLUMN_ORDER + ("Show ID",)


class ShowsRepository:
    """Read/write access to the shows data. See module docstring."""

    def __init__(self, path: str | None = None, sheet: str | None = None) -> None:
        # None means "use the live data file" (settings.DATA_FILE), resolved
        # fresh on every call inside yaml_backend rather than captured here —
        # so a test pointing this at a scratch path never touches real data.
        self.path = path
        self.sheet = sheet or settings.SHOWS_SHEET

    # -- lifecycle ---------------------------------------------------------

    def initialize(self) -> None:
        """Create the data file if it doesn't exist yet."""
        yaml_backend.ensure_file(self.path)

    def drop_sheet(self, sheet_name: str) -> bool:
        """Remove a legacy top-level key if present. Almost always a no-op —
        kept for the one startup caller that still invokes it."""
        if sheet_name in ("shows", "countdowns"):
            return False
        snapshot = yaml_backend.read_doc(self.path)
        if sheet_name not in snapshot:
            return False

        def mutate(doc):
            doc.pop(sheet_name, None)

        yaml_backend.update_doc(mutate, self.path)
        return True

    # -- reading -------------------------------------------------------

    def read(self) -> pd.DataFrame:
        """Every show, as a DataFrame with :data:`CANONICAL_COLUMNS` (plus any
        extra keys a record happens to carry, appended at the end).

        Returns an empty frame on any failure, matching the old contract that
        ``load_current_data`` depends on.
        """
        try:
            records = yaml_backend.read_doc(self.path).get("shows", [])
        except Exception as exc:
            log.error("Error loading shows: %s", exc)
            return pd.DataFrame()

        if not records:
            return pd.DataFrame(columns=list(CANONICAL_COLUMNS))

        frame = pd.DataFrame(records)
        extra = [c for c in frame.columns if c not in CANONICAL_COLUMNS]
        ordered = list(CANONICAL_COLUMNS) + sorted(extra)

        # A column absent from every record (a brand-new "Show ID" before
        # migration has ever run, most commonly) gets introduced by reindex
        # filled with NaN, which pandas infers as float64. A float64 column
        # then REFUSES a later string assignment ("tv-60625") with a
        # LossySetitemError — this bit assign_show_ids() on a fresh data file
        # or right after the very first row is ever added. Force object dtype
        # up front so any column can always hold a string later.
        missing = [c for c in ordered if c not in frame.columns]
        for column in missing:
            frame[column] = pd.Series([None] * len(frame), dtype=object)

        return frame.reindex(columns=ordered)

    def _drop_cache(self) -> None:
        """No-op: nothing is cached — every read reflects the file as it is
        right now. Kept because callers (the watched-checkbox handler) call
        this after a manual write and expect the next ``read()`` to be fresh,
        which it always is."""
        return None

    def read_or_empty_schema(self) -> pd.DataFrame:
        """Like :meth:`read` but falls back to an empty *typed* frame."""
        frame = self.read()
        if frame.empty and not len(frame.columns):
            return pd.DataFrame(columns=list(CANONICAL_COLUMNS))
        return frame

    # -- writing -------------------------------------------------------

    def write_frame(self, frame: pd.DataFrame) -> None:
        """Persist ``frame`` as the complete shows list."""
        records = frame.where(pd.notnull(frame), None).to_dict("records")

        def mutate(doc):
            doc["shows"] = records

        yaml_backend.update_doc(mutate, self.path)
        log.info("Wrote %d shows to %s", len(records), self.path or settings.DATA_FILE)

    def append_show(self, values: Sequence[Any]) -> None:
        """Append one record built from positional ``values`` in
        :data:`APPEND_COLUMN_ORDER`."""
        record = dict(zip(APPEND_COLUMN_ORDER, values))

        def mutate(doc):
            doc["shows"].append(record)

        yaml_backend.update_doc(mutate, self.path)
        log.info("Appended show %r", record.get("Name"))
        # PERF: this used to call infra.cache.invalidate_all(), wiping EVERY
        # network cache (TMDB seasons, RT scores, streaming providers, network
        # logos, IGDB art...) on each add. A new row cannot change any other
        # row's API data, and every cached function is keyed by TMDB id/URL —
        # none reads this file. The only data-derived cache, the calendar's
        # day maps, is keyed on a content fingerprint of the shows frame, so
        # it picks the new row up by itself. Measured: the wipe made the next
        # calendar render ~1 s and the Upcoming panel tens of seconds while
        # every cache refilled. The explicit "Refresh Updatable Dates" button
        # still clears + bypasses everything, so a forced refresh is unchanged.

    def existing_names(self) -> list[str]:
        """Names already present (the duplicate-suffix check in add_show)."""
        try:
            records = yaml_backend.read_doc(self.path).get("shows", [])
            return [r.get("Name") for r in records if r.get("Name")]
        except Exception as exc:
            log.warning("Could not read existing names: %s", exc)
            return []

    def apply_watched_updates(self, updates: list[tuple[str, str, bool]]) -> bool:
        """Bulk-toggle watched dates in one read-modify-write pass.

        ``updates`` is a list of ``(token, date_str, is_watched)`` where
        ``token`` is a Show ID if one matches, else a case-insensitive name.
        Mirrors the matching rule the checkbox handler always used: Show ID
        first, name as a fallback. Returns whether anything actually changed,
        so the caller can skip a pointless refresh.
        """
        changed = {"value": False}

        def mutate(doc):
            shows = doc.get("shows", [])
            by_id = {}
            by_name = {}
            for record in shows:
                sid = str(record.get("Show ID", "") or "").strip()
                if sid and sid not in by_id:
                    by_id[sid] = record
                name_key = str(record.get("Name", "") or "").strip().lower()
                if name_key and name_key not in by_name:
                    by_name[name_key] = record

            for token, date_str, is_watched in updates:
                record = by_id.get(token) or by_name.get(token.lower())
                if record is None:
                    continue
                current = str(record.get("Watched", "") or "")
                watched_list = [d.strip() for d in current.split(",") if d.strip()]

                if is_watched and date_str not in watched_list:
                    watched_list.append(date_str)
                    changed["value"] = True
                elif not is_watched and date_str in watched_list:
                    watched_list.remove(date_str)
                    changed["value"] = True

                record["Watched"] = ", ".join(watched_list)

            # Nothing toggled -> tell update_doc to skip the write + backups.
            if not changed["value"]:
                return False

        if updates:
            yaml_backend.update_doc(mutate, self.path)
        return changed["value"]

    def update_shows(self, change) -> bool:
        """Run ``change(records)`` on the live shows list in one locked
        read-modify-write. ``change`` edits/appends the record dicts in place
        and returns whether it changed anything; nothing is written (and no
        backup rotates) when it returns False."""
        changed = {"value": False}

        def mutate(doc):
            changed["value"] = bool(change(doc.setdefault("shows", [])))
            if not changed["value"]:
                return False

        yaml_backend.update_doc(mutate, self.path)
        return changed["value"]

    def backup(self, suffix: str = ".bak") -> str | None:
        return yaml_backend.backup(suffix, self.path)

    def rotating_backup(self, keep: int = 3) -> str | None:
        return yaml_backend.rotating_backup(keep, self.path)


#: Shared default instance.
repository = ShowsRepository()
