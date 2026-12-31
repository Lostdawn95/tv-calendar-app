"""🩺 List health: problems in your list worth a click to fix.

Each check looks at the rows (plus TMDB's cached show status) and returns
:class:`Issue` items, each with one-click :class:`Fix` buttons and an Ignore.
The checks:

* **duplicate**: two rows for the same TMDB title (episodes show twice), or
  two rows whose names are the same once platform words are dropped
  ("Wolverine PS5" / "Marvel's Wolverine"). Names are only compared when the
  rows can't be told apart by TMDB id: two different TMDB ids are two titles.
* **finished**: auto-update is on, TMDB says Ended/Cancelled, and the last
  episode is more than :data:`FINISHED_DAYS` ago. Every Refresh still asks
  TMDB about it for nothing.
* **pinned**: auto-update is off for a show TMDB lists as returning or in
  production, so new seasons won't reach the calendar.
* **unwatched movie**: out more than :data:`MOVIE_DAYS` days, never ticked,
  and not in the 🍿 Watch Planner.
* **no TMDB id** (shows and movies) and **no link**.

Pure: the caller passes the rows, the profiles and what's ignored.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Iterable, Mapping

from .identity import row_show_id
from .progress import parse_watched_dates

FINISHED_DAYS = 60
MOVIE_DAYS = 120

#: Fix actions (excel/health.apply_fix carries them out).
REMOVE, PIN, UNPIN, WATCHED, PLAN, LINK, DATES, IGNORE = (
    "remove", "pin", "unpin", "watched", "plan", "link", "dates", "ignore")

#: Section order and headings.
SECTIONS = {
    "duplicate": "🪞 Listed twice",
    "baddate": "📅 Date the calendar can't read",
    "finished": "🏁 Finished, still auto-updating",
    "pinned": "📌 Returning, but auto-update is off",
    "movie": "🎬 Out a while, never watched",
    "notmdb": "❓ No TMDB id",
    "nolink": "🔗 No link",
}

_ENDED = {"Ended", "Canceled"}
_RUNNING = {"Returning Series", "In Production"}
_STOP = {"the", "a", "an", "of", "and", "ps5", "ps4", "pc", "xbox", "switch", "marvel", "marvels",
         "edition", "remake", "remastered", "game", "series", "x", "s"}


@dataclass(frozen=True)
class Fix:
    action: str
    label: str
    show_id: str = ""


@dataclass(frozen=True)
class Issue:
    key: str            # stable id (what Ignore remembers)
    section: str        # a key of SECTIONS
    title: str
    detail: str
    fixes: tuple[Fix, ...] = ()


def _text(value: Any) -> str:
    text = str(value if value is not None else "").strip()
    return "" if text.lower() in ("nan", "none", "nat") else text


def _tmdb(value: Any) -> int | None:
    try:
        n = int(float(value))
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None


def _date(value: Any) -> date | None:
    text = _text(value)
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            from datetime import datetime
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


#: Day 0 of Excel's date numbers (the old workbook stored some dates as these).
EXCEL_EPOCH = date(1899, 12, 30)


def excel_serial(value: Any) -> date | None:
    """46280 -> 2026-09-15; None unless ``value`` is a plausible Excel day number."""
    try:
        n = float(_text(value))
    except ValueError:
        return None
    if not n.is_integer() or not 20000 <= n <= 80000:     # 1954 .. 2119
        return None
    return EXCEL_EPOCH + timedelta(days=int(n))


def name_tokens(name: str) -> frozenset[str]:
    text = re.sub(r"['’‘`]", "", str(name or ""))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return frozenset(t for t in re.findall(r"[a-z0-9]+", text) if t not in _STOP)


def _rows(frame) -> list[dict]:
    if frame is None or getattr(frame, "empty", True):
        return []
    out = []
    for _, row in frame.iterrows():
        rec = {k: row.get(k) for k in row.index}
        rec["_sid"] = row_show_id(row) or ""
        rec["_type"] = (_text(row.get("Type")) or "tv").lower()
        rec["_name"] = _text(row.get("Name"))
        rec["_tmdb"] = _tmdb(row.get("TMDB ID"))
        out.append(rec)
    return out


def _remove_fixes(rows: Iterable[dict]) -> tuple[Fix, ...]:
    return tuple(Fix(REMOVE, f"Remove “{r['_name']}”", r["_sid"]) for r in rows)


def _duplicates(rows: list[dict]) -> list[Issue]:
    issues: list[Issue] = []
    grouped: dict[tuple, list[dict]] = {}
    for r in rows:
        if r["_tmdb"] and r["_type"] in ("tv", "movie"):
            grouped.setdefault((r["_type"], r["_tmdb"]), []).append(r)
    paired: set[str] = set()
    for (kind, tid), group in grouped.items():
        if len(group) < 2:
            continue
        paired |= {r["_sid"] for r in group}
        what = "show" if kind == "tv" else "movie"
        issues.append(Issue(
            key=f"duplicate|{kind}|{tid}", section="duplicate",
            title=" / ".join(r["_name"] for r in group),
            detail=f"Both rows are the same TMDB {what}, so it shows up twice on the calendar.",
            fixes=_remove_fixes(group)))

    seen: set[frozenset] = set()
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a["_sid"] in paired or b["_sid"] in paired:
                continue
            if a["_tmdb"] and b["_tmdb"]:
                continue        # two TMDB ids are two different titles
            # Different types only when one row is a bare leftover (no TMDB id)
            # next to a game: "Wolverine PS5" typed as TV vs the game itself.
            if a["_type"] != b["_type"] and "game" not in (a["_type"], b["_type"]):
                continue
            ta, tb = name_tokens(a["_name"]), name_tokens(b["_name"])
            if not ta or not tb:
                continue
            gamey = "game" in (a["_type"], b["_type"])
            same = ta == tb or (gamey and (ta <= tb or tb <= ta))
            pair = frozenset((a["_sid"], b["_sid"]))
            if not same or pair in seen:
                continue
            seen.add(pair)
            issues.append(Issue(
                key="duplicate|" + "|".join(sorted(pair)), section="duplicate",
                title=f"{a['_name']} / {b['_name']}",
                detail="These look like the same title under two names.",
                fixes=_remove_fixes((a, b))))
    return issues


def check(frame, profiles: Mapping[tuple[str, int], Any], planned: Iterable[str],
          today: date, ignored: Iterable[str] = ()) -> list[Issue]:
    """Every issue in the list, minus the ignored ones, in :data:`SECTIONS` order.

    ``profiles`` maps ``(type, tmdb_id)`` to a TMDB MediaProfile (or None)."""
    rows = _rows(frame)
    planned = set(planned)
    issues = _duplicates(rows)

    for r in rows:
        sid, kind, name, tid = r["_sid"], r["_type"], r["_name"], r["_tmdb"]
        if not sid:
            continue
        for column in ("Start date", "End date"):
            raw = _text(r.get(column))
            if raw and _date(raw) is None:
                fixed = excel_serial(raw)
                if fixed:
                    issues.append(Issue(
                        key=f"baddate|{sid}", section="baddate", title=name,
                        detail=f"{column} is “{raw}”, an old Excel date number "
                               f"({fixed:%b %d, %Y}).".replace(" 0", " ")
                               + " The calendar can't place it.",
                        fixes=(Fix(DATES, f"Change to {fixed:%d/%m/%Y}", sid),)))
                else:
                    issues.append(Issue(
                        key=f"baddate|{sid}", section="baddate", title=name,
                        detail=f"{column} is “{raw}”, which isn't a date. Fix it in the ✏️ editor "
                               "(dd/mm/yyyy)."))
                break
        profile = profiles.get((kind, tid)) if tid else None
        status = getattr(profile, "status", None)
        updatable = _text(r.get("Updatable")).lower() == "yes"
        if kind == "tv" and status:
            end = _date(r.get("End date"))
            if updatable and status in _ENDED and (end is None or end < today - timedelta(days=FINISHED_DAYS)):
                when = f" · last episode {end:%b %Y}" if end else ""
                word = "Cancelled" if status == "Canceled" else "Ended"
                issues.append(Issue(
                    key=f"finished|{sid}", section="finished", title=name,
                    detail=f"{word} on TMDB{when}. Every Refresh still looks it up.",
                    fixes=(Fix(PIN, "Stop auto-updating", sid),)))
            elif not updatable and status in _RUNNING:
                issues.append(Issue(
                    key=f"pinned|{sid}", section="pinned", title=name,
                    detail=f"TMDB says “{status}”, but its dates are pinned, so a new season "
                           "won't reach the calendar.",
                    fixes=(Fix(UNPIN, "Turn auto-update on", sid),)))
        if kind == "movie" and not parse_watched_dates(r.get("Watched")) and sid not in planned:
            out = _date(r.get("Start date"))
            if out and out < today - timedelta(days=MOVIE_DAYS):
                issues.append(Issue(
                    key=f"movie|{sid}", section="movie", title=name,
                    detail=f"Out since {out:%b %d, %Y}".replace(" 0", " ") + ", never ticked as watched.",
                    fixes=(Fix(WATCHED, "✓ I watched it", sid), Fix(PLAN, "🍿 Need to watch", sid))))
        if kind in ("tv", "movie") and not tid:
            issues.append(Issue(
                key=f"notmdb|{sid}", section="notmdb", title=name,
                detail="Without it its dates can't update. Remove it and add it again from "
                       "🔎 Search Media."))
        if not _text(r.get("Link")):
            fixes = (Fix(LINK, "Add the TMDB page", sid),) if tid and kind in ("tv", "movie") else ()
            issues.append(Issue(key=f"nolink|{sid}", section="nolink", title=name,
                                detail="Clicking it on the calendar goes nowhere.", fixes=fixes))

    hidden = set(ignored)
    order = list(SECTIONS)
    issues = [i for i in issues if i.key not in hidden]
    return sorted(issues, key=lambda i: (order.index(i.section), i.title.lower()))


def tmdb_link(kind: str, tmdb_id: int) -> str:
    return f"https://www.themoviedb.org/{'movie' if kind == 'movie' else 'tv'}/{int(tmdb_id)}"
