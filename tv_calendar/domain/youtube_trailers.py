from __future__ import annotations

"""Formatting for the YouTube trailer grid — view counts, "X ago", and
ISO 8601 durations, all pure functions with no I/O, matching how every
other display-only formatter in this app (format_hm, format_watch_time,
badges) is kept separate from the fetch that produces the raw numbers.
"""

import re
from datetime import datetime, timezone


def format_view_count(count: int | str | None) -> str:
    """``2000`` -> ``"2K views"``. YouTube's own convention: under 1,000
    shown exactly, then K/M/B with one decimal place, trailing ``.0``
    dropped so "2.0K" reads as "2K"."""
    if count is None:
        return "— views"
    try:
        count = int(count)
    except (TypeError, ValueError):
        return "— views"

    if count < 1000:
        value = str(count)
    elif count < 1_000_000:
        value = f"{count / 1000:.1f}".rstrip("0").rstrip(".") + "K"
    elif count < 1_000_000_000:
        value = f"{count / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
    else:
        value = f"{count / 1_000_000_000:.1f}".rstrip("0").rstrip(".") + "B"

    return f"{value} view" if count == 1 else f"{value} views"


def format_relative_time(published_at: str, now: datetime | None = None) -> str:
    """An ISO 8601 UTC timestamp -> ``"14 minutes ago"`` / ``"2 hours ago"``
    / ``"3 days ago"`` / ``"2 months ago"`` / ``"1 year ago"``, matching how
    YouTube itself phrases recency."""
    if not published_at:
        return ""
    try:
        published = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    except ValueError:
        return ""

    now = now or datetime.now(timezone.utc)
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)

    delta = now - published
    seconds = max(0, delta.total_seconds())

    if seconds < 60:
        return "just now"
    minutes = seconds / 60
    if minutes < 60:
        n = round(minutes)
        return f"{n} minute{'s' if n != 1 else ''} ago"
    hours = minutes / 60
    if hours < 24:
        n = round(hours)
        return f"{n} hour{'s' if n != 1 else ''} ago"
    days = hours / 24
    if days < 30:
        n = round(days)
        return f"{n} day{'s' if n != 1 else ''} ago"
    months = days / 30.44
    if months < 12:
        n = round(months)
        return f"{n} month{'s' if n != 1 else ''} ago"
    years = days / 365.25
    n = round(years)
    return f"{n} year{'s' if n != 1 else ''} ago"


_DURATION_RE = re.compile(
    r"^PT(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?$"
)


def format_duration(iso_duration: str) -> str:
    """YouTube's ISO 8601 duration (``"PT1M46S"``) -> ``"1:46"`` /
    ``"1:05:03"`` for anything an hour or longer. Empty/unparseable input
    returns an empty string rather than a placeholder like "0:00", which
    would falsely claim a real (zero-length) duration."""
    if not iso_duration:
        return ""
    match = _DURATION_RE.match(iso_duration)
    if not match:
        return ""

    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)

    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"
