"""
Stable per-row show identity.

The problem
-----------
Watch history used to be matched by **show name**::

    if cell_name == show_name.strip().lower():

which breaks in three ways, all of them present in real workbooks:

1. **Renaming a show orphans its entire watch history.** The row keeps its
   ``Watched`` dates but the calendar checkbox no longer finds them.
2. **Trailing whitespace or case drift silently breaks matching.**
3. ``add_show_to_excel`` works around name collisions by appending
   ``" (Live Action)"``. That suffix is a symptom of the missing key, and it
   changes the displayed title as a side effect of a storage problem.

Why not TMDB ID
---------------
The obvious fix — key on ``TMDB ID`` — is also wrong. A real workbook contains
both of these cases:

* ``One Piece`` (TMDB 37854) and ``ONE PIECE (Live Action)`` (TMDB 111110) —
  two genuinely different shows that must stay separate. Distinct IDs, fine.
* ``The Lord of the Rings: The Rings of Power`` appearing **twice on TMDB ID
  84773** — an accidental double-add. Keying on TMDB ID would merge these two
  rows' watch history together.

So the identity has to be per *row*, not per title and not per TMDB id.

The key
-------
A ``Show ID`` column holding a stable, readable token: ``tv-37854``,
``tv-111110``, ``movie-1061474``. When two rows share a TMDB id the second gets
``tv-84773-2``, so accidental duplicates stay independent rather than merging.
Rows without a TMDB id fall back to a slug of the name.

Once assigned, a ``Show ID`` is never rewritten — rename freely, the history
follows. Migration is additive: the column is appended, every other column,
value and cell style is left exactly as it was.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

import pandas as pd

from ..infra.logging_setup import get_logger

log = get_logger(__name__)

#: Column holding the stable per-row identity.
SHOW_ID_COLUMN = "Show ID"

_SLUG_STRIP = re.compile(r"[^a-z0-9]+")


def slugify(value: Any, max_length: int = 40) -> str:
    """Lowercase ASCII slug, for rows that have no TMDB id."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = _SLUG_STRIP.sub("-", text).strip("-")
    return text[:max_length] or "unknown"


def _base_token(row: pd.Series) -> str:
    """``tv-37854`` / ``movie-1061474`` / ``tv-one-piece`` when id is missing."""
    media = str(row.get("Type", "") or "tv").strip().lower() or "tv"
    tmdb_id = row.get("TMDB ID")
    try:
        if tmdb_id is not None and not pd.isna(tmdb_id):
            return f"{media}-{int(float(tmdb_id))}"
    except (TypeError, ValueError):
        pass
    return f"{media}-{slugify(row.get('Name'))}"


def assign_show_ids(frame: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Ensure every row carries a unique, stable ``Show ID``.

    Existing ids are preserved verbatim. Returns the frame plus the number of
    ids newly assigned (0 means nothing needed doing).
    """
    if frame is None or frame.empty:
        return frame, 0

    updated = frame.copy()
    if SHOW_ID_COLUMN not in updated.columns:
        updated[SHOW_ID_COLUMN] = pd.NA

    taken: set[str] = set()
    for value in updated[SHOW_ID_COLUMN]:
        if value is not None and not pd.isna(value) and str(value).strip():
            taken.add(str(value).strip())

    assigned = 0
    for index, row in updated.iterrows():
        current = row.get(SHOW_ID_COLUMN)
        if current is not None and not pd.isna(current) and str(current).strip():
            continue

        base = _base_token(row)
        candidate = base
        suffix = 2
        while candidate in taken:
            # Accidental duplicate of the same TMDB id: keep the rows distinct
            # instead of letting their watch history merge.
            candidate = f"{base}-{suffix}"
            suffix += 1

        updated.at[index, SHOW_ID_COLUMN] = candidate
        taken.add(candidate)
        assigned += 1

    return updated, assigned


def build_show_id_index(frame: pd.DataFrame) -> dict[str, str]:
    """``Show ID`` -> display ``Name``."""
    if frame is None or frame.empty or SHOW_ID_COLUMN not in frame.columns:
        return {}
    return {
        str(row[SHOW_ID_COLUMN]).strip(): str(row.get("Name", "")).strip()
        for _, row in frame.iterrows()
        if row.get(SHOW_ID_COLUMN) is not None and not pd.isna(row.get(SHOW_ID_COLUMN))
    }


def row_show_id(row: Any) -> str | None:
    """Read a row's ``Show ID``, or ``None`` when absent."""
    try:
        value = row.get(SHOW_ID_COLUMN)
    except AttributeError:
        return None
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    return text or None


def find_duplicate_tmdb_rows(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Rows that share a TMDB id — surfaced, never auto-removed.

    Two rows on the same id render the same episodes twice in the calendar.
    That is almost always an accidental double-add, but deleting someone's row
    automatically is not this function's call: it reports, you decide.
    """
    if frame is None or frame.empty or "TMDB ID" not in frame.columns:
        return []

    findings: list[dict[str, Any]] = []
    valid = frame[frame["TMDB ID"].notna()]
    for tmdb_id, group in valid.groupby("TMDB ID"):
        if len(group) < 2:
            continue
        findings.append({
            "tmdb_id": int(float(tmdb_id)),
            "count": len(group),
            "names": [str(n).strip() for n in group.get("Name", [])],
            "show_ids": [
                str(s).strip() for s in group.get(SHOW_ID_COLUMN, [])
                if s is not None and not pd.isna(s)
            ],
        })
    return findings
