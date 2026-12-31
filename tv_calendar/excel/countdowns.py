from __future__ import annotations

"""Storage for the countdown widget.

Countdowns live in the same YAML file as the shows (under the ``countdowns``
key), so they travel with any copy or backup of the data file. Two kinds of
entry share it:

``custom``
    A date you typed — a birthday, a holiday, a flight. ``Date`` is
    authoritative and nothing external can change it.

``show``
    A pin to a row in the shows list, identified by ``Show ID``. The date is
    **not** stored; it is read live from that row every render, so a pinned
    series or game whose release slips shows the corrected date automatically.

This used to be its own XLSX sheet with its own lock. It now delegates to
:mod:`tv_calendar.excel.yaml_backend`, the same single-lock, single-file
backend the shows repository uses — see that module's docstring for why two
independent locks guarding one physical file was a latent bug, not a feature.
"""

from typing import Any

from ..infra.logging_setup import get_logger
from . import yaml_backend

log = get_logger(__name__)

SOURCE_CUSTOM = "custom"
SOURCE_SHOW = "show"


class CountdownRepository:
    """Read/write access to the countdowns list."""

    def __init__(self, path: str | None = None, sheet: str | None = None) -> None:
        # None means "use the live data file" — see repository.py's __init__
        # for why this isn't resolved here.
        self.path = path
        self.sheet = sheet or "Countdowns"

    def ensure_sheet(self) -> None:
        """Create the data file if it isn't there yet. A missing file just
        means no countdowns have been added — never an error."""
        yaml_backend.ensure_file(self.path)

    def read(self) -> list[dict[str, Any]]:
        """Every stored countdown, as dicts.

        Returns an empty list on any failure — a corrupt or missing file
        should hide the widget's contents, never break the page.
        """
        try:
            records = yaml_backend.read_doc(self.path).get("countdowns", [])
        except Exception as exc:
            log.warning("Couldn't read countdowns: %s", exc)
            return []
        return [r for r in records if str(r.get("Label", "") or "").strip()]

    def add(self, label: str, date: str = "", icon: str = "",
            source: str = SOURCE_CUSTOM, show_id: str = "") -> None:
        """Append one countdown."""
        record = {"Label": label, "Date": date, "Icon": icon,
                  "Source": source, "Show ID": show_id}

        def mutate(doc):
            doc["countdowns"].append(record)

        yaml_backend.update_doc(mutate, self.path)
        log.info("Added countdown %r (%s)", label, source)

    def delete(self, label: str, show_id: str = "") -> bool:
        """Remove the first entry matching ``label`` (and ``show_id`` if given)."""
        removed = {"value": False}

        def mutate(doc):
            countdowns = doc.get("countdowns", [])
            for index, record in enumerate(countdowns):
                row_label = str(record.get("Label", "") or "").strip()
                row_show = str(record.get("Show ID", "") or "").strip()
                if row_label == label.strip() and (not show_id or row_show == show_id.strip()):
                    del countdowns[index]
                    removed["value"] = True
                    break

        yaml_backend.update_doc(mutate, self.path)
        if removed["value"]:
            log.info("Deleted countdown %r", label)
        return removed["value"]


#: Module-level default, mirroring how the shows repository is used.
repository = CountdownRepository()
