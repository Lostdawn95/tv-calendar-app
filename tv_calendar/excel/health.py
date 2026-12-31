"""🩺 List health: carrying out the one-click fixes, and remembering ignores.

Every fix is one locked read-modify-write of ``tv_shows.yaml`` (so it's
backed up and phone-synced like any other edit). Ignored issues are kept
under their own ``health_ignore`` key, as the issue keys from
:mod:`tv_calendar.domain.health`.
"""
from __future__ import annotations

from typing import Callable

from ..domain import health as hc
from ..infra.logging_setup import get_logger
from . import yaml_backend
from .planner import MOVIE, PlannerRepository

log = get_logger(__name__)

KEY = "health_ignore"


def read_ignored(path: str | None = None) -> list[str]:
    """Ignored issue keys. Stored as records (``- Key: nolink|tv-1``) because
    every list in the data file is a list of records."""
    try:
        records = yaml_backend.read_doc(path).get(KEY) or []
    except Exception as exc:
        log.warning("Couldn't read the ignored health issues: %s", exc)
        return []
    return [str(r.get("Key")) for r in records if isinstance(r, dict) and r.get("Key")]


def ignore(issue_key: str, path: str | None = None) -> bool:
    issue_key = str(issue_key or "").strip()
    if not issue_key:
        return False

    added = {"value": False}

    def mutate(doc):
        records = doc.get(KEY)
        if records is None:
            records = doc[KEY] = []
        if any(isinstance(r, dict) and r.get("Key") == issue_key for r in records):
            return False
        records.append({"Key": issue_key})
        added["value"] = True
        return None

    yaml_backend.update_doc(mutate, path)
    return added["value"]


def _edit_row(show_id: str, change: Callable[[list, dict], bool], path: str | None) -> bool:
    """Run ``change(records, record)`` on the row with ``show_id``."""
    done = {"value": False}

    def mutate(doc):
        records = doc.get("shows") or []
        record = next((r for r in records if str(r.get("Show ID", "")).strip() == show_id), None)
        if record is None or not change(records, record):
            return False
        done["value"] = True
        return None

    yaml_backend.update_doc(mutate, path)
    return done["value"]


def apply_fix(action: str, show_id: str, issue_key: str = "", path: str | None = None) -> str:
    """Carry out one fix. Returns a short message for the panel ("" = nothing done)."""
    show_id = str(show_id or "").strip()
    if action == hc.IGNORE:
        return "Ignored." if ignore(issue_key, path) else ""

    name = {"value": ""}

    def remember(record):
        name["value"] = str(record.get("Name", "") or "").strip()

    if action == hc.REMOVE:
        def change(records, record):
            remember(record)
            records.remove(record)
            return True
        if _edit_row(show_id, change, path):
            PlannerRepository(path).remove(show_id)
            log.info("List health: removed %r", name["value"])
            return f"Removed “{name['value']}”."
        return ""

    if action in (hc.PIN, hc.UNPIN):
        want = "no" if action == hc.PIN else "yes"

        def change(records, record):
            remember(record)
            if str(record.get("Updatable", "")).strip().lower() == want:
                return False
            record["Updatable"] = want
            return True
        if _edit_row(show_id, change, path):
            return (f"“{name['value']}” won't be looked up on Refresh any more." if want == "no"
                    else f"“{name['value']}” will pick up new seasons on Refresh.")
        return ""

    if action == hc.WATCHED:
        def change(records, record):
            remember(record)
            day = str(record.get("Start date", "") or "").strip()
            ticks = [d.strip() for d in str(record.get("Watched", "") or "").split(",") if d.strip()]
            if not day or day in ticks:
                return False
            record["Watched"] = ", ".join([*ticks, day])
            return True
        return f"Marked “{name['value']}” as watched." if _edit_row(show_id, change, path) else ""

    if action == hc.LINK:
        def change(records, record):
            remember(record)
            try:
                tid = int(float(record.get("TMDB ID")))
            except (TypeError, ValueError):
                return False
            kind = str(record.get("Type", "tv") or "tv").strip().lower()
            record["Link"] = hc.tmdb_link(kind, tid)
            return True
        return f"Linked “{name['value']}” to its TMDB page." if _edit_row(show_id, change, path) else ""

    if action == hc.DATES:
        def change(records, record):
            remember(record)
            changed = False
            for column in ("Start date", "End date"):
                fixed = hc.excel_serial(record.get(column))
                if fixed:
                    record[column] = fixed.strftime("%d/%m/%Y")
                    if column == "Start date":
                        record["Day"] = fixed.strftime("%A")
                    changed = True
            return changed
        return f"Fixed the dates of “{name['value']}”." if _edit_row(show_id, change, path) else ""

    if action == hc.PLAN:
        def change(records, record):
            remember(record)
            return False          # read only
        _edit_row(show_id, change, path)
        if name["value"] and PlannerRepository(path).add(show_id, name["value"], MOVIE):
            return f"Added “{name['value']}” to 🍿 Need to watch."
        return ""

    log.warning("List health: unknown fix %r", action)
    return ""
