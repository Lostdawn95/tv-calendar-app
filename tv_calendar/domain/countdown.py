from __future__ import annotations

"""Countdown events: custom dates plus pinned shows and games.

Pure logic. Given the stored countdown rows and the shows frame, this works out
what each entry's date actually is, how far away it is, and what order to show
them in. No I/O, so it is straightforward to test.

The two entry kinds differ in where the date comes from:

* a ``custom`` entry carries its own date and never changes;
* a ``show`` entry stores only a Show ID, and the date is looked up live on the
  Shows sheet — so pinning a series or game means the countdown tracks the
  release even when it slips.
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable

from ..infra.logging_setup import get_logger

log = get_logger(__name__)

DATE_FORMAT = "%d/%m/%Y"          # the workbook's day-first convention

#: Fallback icons when an entry doesn't specify one.
DEFAULT_ICONS = {
    "tv": "📺",
    "movie": "🎬",
    "game": "🎮",
    "custom": "📅",
}


@dataclass(frozen=True)
class CountdownEvent:
    """One resolved countdown, ready to render."""

    label: str
    when: date
    icon: str
    source: str                    # "custom" or "show"
    show_id: str = ""
    media_type: str = ""

    @property
    def days_until(self) -> int:
        return (self.when - date.today()).days

    @property
    def is_past(self) -> bool:
        return self.days_until < 0

    @property
    def is_today(self) -> bool:
        return self.days_until == 0

    @property
    def countdown_text(self) -> str:
        """Human phrasing — and yes, "Tomorrow" rather than "In 1 days"."""
        days = self.days_until
        if days == 0:
            return "Today"
        if days == 1:
            return "Tomorrow"
        if days == -1:
            return "Yesterday"
        if days < 0:
            return f"{abs(days)} days ago"
        return f"In {days} days"


def parse_date(raw: Any) -> date | None:
    """Parse a workbook date, tolerating what Excel and humans actually produce.

    Accepts real datetimes (Excel may hand back a datetime rather than text),
    the workbook's own ``DD/MM/YYYY``, and ISO ``YYYY-MM-DD`` for anyone who
    types the sheet by hand.
    """
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw

    text = str(raw).strip()
    for fmt in (DATE_FORMAT, "%Y-%m-%d", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _show_lookup(frame: Any) -> dict[str, dict[str, Any]]:
    """Index the shows frame by Show ID for pinned-entry resolution."""
    index: dict[str, dict[str, Any]] = {}
    if frame is None:
        return index
    try:
        for _, row in frame.iterrows():
            show_id = str(row.get("Show ID", "") or "").strip()
            if show_id:
                index[show_id] = row
    except Exception as exc:
        log.warning("Couldn't index shows for countdowns: %s", exc)
    return index


def resolve_countdowns(records: Iterable[dict[str, Any]], frame: Any = None,
                       include_past: bool = False,
                       past_grace_days: int = 1) -> list[CountdownEvent]:
    """Turn stored rows into sorted :class:`CountdownEvent` objects.

    Nearest future event first. Past events are dropped by default, except
    within ``past_grace_days`` — something that happened yesterday is usually
    still worth seeing before it disappears.

    Rows that can't be resolved (a bad date, or a pin to a show since deleted)
    are skipped with a warning rather than raising: one broken row must not
    take the whole widget down.
    """
    shows = _show_lookup(frame)
    events: list[CountdownEvent] = []

    for record in records:
        label = str(record.get("Label", "") or "").strip()
        if not label:
            continue

        source = str(record.get("Source", "custom") or "custom").strip().lower()
        icon = str(record.get("Icon", "") or "").strip()
        show_id = str(record.get("Show ID", "") or "").strip()
        media_type = ""

        if source == "show" and show_id:
            row = shows.get(show_id)
            if row is None:
                log.warning("Countdown %r pins unknown show %r — skipped", label, show_id)
                continue
            when = parse_date(row.get("Start date"))
            media_type = str(row.get("Type", "") or "").strip().lower()
            if not icon:
                icon = DEFAULT_ICONS.get(media_type, DEFAULT_ICONS["custom"])
        else:
            source = "custom"
            when = parse_date(record.get("Date"))
            if not icon:
                icon = DEFAULT_ICONS["custom"]

        if when is None:
            log.warning("Countdown %r has no usable date — skipped", label)
            continue

        events.append(CountdownEvent(
            label=label, when=when, icon=icon,
            source=source, show_id=show_id, media_type=media_type,
        ))

    if not include_past:
        cutoff = -abs(past_grace_days)
        events = [e for e in events if e.days_until >= cutoff]

    events.sort(key=lambda e: (e.when, e.label))
    return events


def show_options(frame: Any) -> list[dict[str, str]]:
    """Dropdown options for pinning: every show/movie/game with a Show ID.

    Labelled with the type icon so a game and a series of the same name stay
    distinguishable in the list.
    """
    options: list[dict[str, str]] = []
    if frame is None:
        return options
    try:
        for _, row in frame.iterrows():
            show_id = str(row.get("Show ID", "") or "").strip()
            name = str(row.get("Name", "") or "").strip()
            if not show_id or not name:
                continue
            media_type = str(row.get("Type", "") or "").strip().lower()
            icon = DEFAULT_ICONS.get(media_type, "•")
            options.append({"label": f"{icon} {name}", "value": show_id})
    except Exception as exc:
        log.warning("Couldn't build countdown show options: %s", exc)

    options.sort(key=lambda o: o["label"].lower())
    return options
