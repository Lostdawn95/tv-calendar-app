from __future__ import annotations

"""MCU Phase-by-phase reference data, and your own watched checklist for it.

Static, curated data — sourced from Wikipedia's "Marvel Cinematic Universe:
Phase Five/Six" articles, not fetched from anywhere, because there's no API
for "which MCU phase is this in." Phases 1-5 are long-settled public record;
Phase 6 is partially still in flux (release dates move, a couple of titles
remain unconfirmed), so anything not yet locked is marked
``confirmed=False`` rather than presented with false certainty.

Watched state is entirely separate from the rest of the app's tracking. It
does NOT go through :class:`~tv_calendar.domain.watchlist.WatchlistIndex` or
touch the Shows sheet at all — this widget is its own self-contained
checklist by design. See :class:`EntryStatus` for why.
"""

from dataclasses import dataclass, field

#: One accent colour per phase — the Infinity Saga (1-3) follows the Infinity
#: Stones' own colours (Space, Reality/Power/Soul, Time), which is the most
#: recognisable colour language this franchise has. The Multiverse Saga (4-6)
#: shifts to a cosmic purple/pink family to read as visually distinct from
#: the saga it follows.
PHASE_ACCENTS: dict[int, tuple[str, str]] = {
    # (primary, secondary) — used as a gradient
    1: ("#3d5afe", "#1a237e"),   # Space Stone blue
    2: ("#ffd600", "#c79100"),   # Mind Stone yellow
    3: ("#d500f9", "#7b1fa2"),   # Power/Reality/Soul purple-magenta
    4: ("#ff4081", "#880e4f"),   # Multiverse Saga pink
    5: ("#00e5ff", "#00838f"),   # Multiverse Saga cyan
    6: ("#7c4dff", "#311b92"),   # Multiverse Saga violet, endgame-adjacent
}

SAGA_NAMES = {1: "Infinity Saga", 2: "Infinity Saga", 3: "Infinity Saga",
             4: "Multiverse Saga", 5: "Multiverse Saga", 6: "Multiverse Saga"}

#: The film that closes the CURRENT saga in the static data below. Used only
#: to decide whether a brand-new title discovered live belongs to "more of
#: the saga already in progress" or "a saga Marvel hasn't named yet".
#:
#: NOT "any title containing the word Avengers" — that heuristic looks
#: tempting but is wrong on real MCU data: Phase 3 contains BOTH
#: "Avengers: Infinity War" and "Avengers: Endgame", and only the second is
#: the actual phase/saga closer. One explicit name, matched exactly, avoids
#: that trap.
CURRENT_SAGA_CLOSER_NAME = "Avengers: Secret Wars"


@dataclass(frozen=True)
class PhaseEntry:
    name: str
    media_type: str          # "movie" | "tv"
    year: int | None = None
    tmdb_id: int | None = None
    confirmed: bool = True   # False for an announced-but-not-locked Phase 6 title


@dataclass(frozen=True)
class Phase:
    number: int
    entries: tuple[PhaseEntry, ...]

    @property
    def title(self) -> str:
        return f"Phase {self.number}"

    @property
    def saga(self) -> str:
        return SAGA_NAMES.get(self.number, "New Saga (not yet named)")

    @property
    def accent(self) -> tuple[str, str]:
        return PHASE_ACCENTS.get(self.number, ("#8e44ad", "#4a148c"))


# ---------------------------------------------------------------------------
# The phases. Movies and TV both included — Phase 4 onward genuinely needs
# the Disney+ shows to follow the story, which is exactly the kind of thing
# a phase-by-phase view should make obvious.
# ---------------------------------------------------------------------------
MCU_PHASES: tuple[Phase, ...] = (
    Phase(1, (
        PhaseEntry("Iron Man", "movie", 2008, 1726),
        PhaseEntry("The Incredible Hulk", "movie", 2008, 1724),
        PhaseEntry("Iron Man 2", "movie", 2010, 10138),
        PhaseEntry("Thor", "movie", 2011, 10195),
        PhaseEntry("Captain America: The First Avenger", "movie", 2011, 1771),
        PhaseEntry("The Avengers", "movie", 2012, 24428),
    )),
    Phase(2, (
        PhaseEntry("Iron Man 3", "movie", 2013, 68721),
        PhaseEntry("Thor: The Dark World", "movie", 2013, 76338),
        PhaseEntry("Captain America: The Winter Soldier", "movie", 2014, 100402),
        PhaseEntry("Guardians of the Galaxy", "movie", 2014, 118340),
        PhaseEntry("Avengers: Age of Ultron", "movie", 2015, 99861),
        PhaseEntry("Ant-Man", "movie", 2015, 102899),
    )),
    Phase(3, (
        PhaseEntry("Captain America: Civil War", "movie", 2016, 271110),
        PhaseEntry("Doctor Strange", "movie", 2016, 284052),
        PhaseEntry("Guardians of the Galaxy Vol. 2", "movie", 2017, 283995),
        PhaseEntry("Spider-Man: Homecoming", "movie", 2017, 315635),
        PhaseEntry("Thor: Ragnarok", "movie", 2017, 284053),
        PhaseEntry("Black Panther", "movie", 2018, 284054),
        PhaseEntry("Avengers: Infinity War", "movie", 2018, 299536),
        PhaseEntry("Ant-Man and the Wasp", "movie", 2018, 363088),
        PhaseEntry("Captain Marvel", "movie", 2019, 299537),
        PhaseEntry("Avengers: Endgame", "movie", 2019, 299534),
        PhaseEntry("Spider-Man: Far From Home", "movie", 2019, 429617),
    )),
    Phase(4, (
        PhaseEntry("WandaVision", "tv", 2021, 85271),
        PhaseEntry("The Falcon and the Winter Soldier", "tv", 2021, 88396),
        PhaseEntry("Loki (Season 1)", "tv", 2021, 84958),
        PhaseEntry("Black Widow", "movie", 2021, 497698),
        PhaseEntry("What If...? (Season 1)", "tv", 2021, 91363),
        PhaseEntry("Shang-Chi and the Legend of the Ten Rings", "movie", 2021, 566525),
        PhaseEntry("Eternals", "movie", 2021, 524434),
        PhaseEntry("Hawkeye", "tv", 2021, 88329),
        PhaseEntry("Spider-Man: No Way Home", "movie", 2021, 634649),
        PhaseEntry("Moon Knight", "tv", 2022, 92749),
        PhaseEntry("Doctor Strange in the Multiverse of Madness", "movie", 2022, 453395),
        PhaseEntry("Ms. Marvel", "tv", 2022, 92782),
        PhaseEntry("Thor: Love and Thunder", "movie", 2022, 616037),
        PhaseEntry("She-Hulk: Attorney at Law", "tv", 2022, 108978),
        PhaseEntry("Werewolf by Night", "movie", 2022, 1029575),
        PhaseEntry("Black Panther: Wakanda Forever", "movie", 2022, 505642),
    )),
    Phase(5, (
        # Sourced from Wikipedia's "Marvel Cinematic Universe: Phase Five"
        # article, in the exact order confirmed there. X-Men '97 season 1
        # also released alongside this phase on Disney+, but Wikipedia is
        # explicit that it is "not set in the Sacred Timeline of the MCU" —
        # left out on purpose, not an oversight.
        PhaseEntry("Ant-Man and the Wasp: Quantumania", "movie", 2023, 640146),
        PhaseEntry("Guardians of the Galaxy Vol. 3", "movie", 2023, 447365),
        PhaseEntry("Secret Invasion", "tv", 2023, 108954),
        PhaseEntry("Loki (Season 2)", "tv", 2023, None),        # id shared with S1 above; name-only match
        PhaseEntry("The Marvels", "movie", 2023, 609681),
        PhaseEntry("What If...? (Season 2)", "tv", 2023, None), # id shared with S1 above; name-only match
        PhaseEntry("Echo", "tv", 2024, 202411),
        PhaseEntry("Deadpool & Wolverine", "movie", 2024, 533535),
        PhaseEntry("Agatha All Along", "tv", 2024, 114472),
        PhaseEntry("What If...? (Season 3)", "tv", 2024, None),
        PhaseEntry("Your Friendly Neighborhood Spider-Man (Season 1)", "tv", 2025, None),
        PhaseEntry("Captain America: Brave New World", "movie", 2025, 822119),
        PhaseEntry("Daredevil: Born Again (Season 1)", "tv", 2025, 202555),
        PhaseEntry("Thunderbolts*", "movie", 2025, 986056),
        PhaseEntry("Ironheart", "tv", 2025, 202589),
    )),
    Phase(6, (
        # Also sourced from Wikipedia's "Marvel Cinematic Universe: Phase Six"
        # article. X-Men '97 seasons 2-3 also release alongside this phase on
        # Disney+, excluded for the same reason as season 1 above.
        PhaseEntry("The Fantastic Four: First Steps", "movie", 2025, 617126),
        PhaseEntry("Eyes of Wakanda", "tv", 2025, None),
        PhaseEntry("Marvel Zombies", "tv", 2025, None),
        PhaseEntry("Wonder Man", "tv", 2026, None),             # season 1, confirmed
        PhaseEntry("Daredevil: Born Again (Season 2)", "tv", 2026, None, confirmed=False),
        PhaseEntry("The Punisher: One Last Kill", "tv", 2026, None, confirmed=False),
        PhaseEntry("Spider-Man: Brand New Day", "movie", 2026, None),
        PhaseEntry("VisionQuest", "tv", 2026, None),
        # "Late 2026", no locked date yet — placed after VisionQuest (Oct 2026)
        # since "late" reads as Q4, ahead of the exact-dated Doomsday below.
        PhaseEntry("Your Friendly Neighborhood Spider-Man (Season 2)", "tv", 2026, None, confirmed=False),
        PhaseEntry("Avengers: Doomsday", "movie", 2026, None),
        PhaseEntry("Daredevil: Born Again (Season 3)", "tv", 2027, None, confirmed=False),
        PhaseEntry("Avengers: Secret Wars", "movie", 2027, None),
    )),
)


def _is_avengers_title(name: str) -> bool:
    return (name or "").strip().lower() == CURRENT_SAGA_CLOSER_NAME.lower()


def merge_with_live_lineup(static_phases: tuple[Phase, ...],
                           live_lineup: tuple[dict, ...] | None) -> tuple[Phase, ...]:
    """Fold newly-discovered Marvel Studios titles into the phase list.

    Pure — no I/O, so this is fully testable without a network. Titles
    already present in ``static_phases`` (by TMDB id) are never duplicated.

    Everything new extends the LAST static phase — until, and only until, a
    title exactly matching :data:`CURRENT_SAGA_CLOSER_NAME` is discovered
    live. That closer, and everything released after it, goes into a
    freshly numbered phase generically labelled "New Saga" — Marvel's own
    branding for whatever comes next isn't knowable ahead of their
    announcement, so this doesn't invent a name for it.

    ``live_lineup`` being ``None`` (the fetch failed) returns
    ``static_phases`` completely unchanged — the widget degrades to exactly
    what it was before this feature existed.
    """
    if not live_lineup:
        return static_phases

    known_ids = {e.tmdb_id for p in static_phases for e in p.entries if e.tmdb_id}
    known_names = {e.name.strip().lower() for p in static_phases for e in p.entries}
    new_items = [
        item for item in live_lineup
        if item.get("tmdb_id") not in known_ids
        and (item.get("name") or "").strip().lower() not in known_names
    ]
    if not new_items:
        return static_phases

    last = static_phases[-1]
    already_closed = any(_is_avengers_title(e.name) for e in last.entries)
    phase_number = last.number if not already_closed else last.number + 1

    numbered: list[tuple[int, PhaseEntry]] = []
    for item in new_items:
        entry = PhaseEntry(
            name=item["name"], media_type=item.get("media_type", "movie"),
            year=item.get("year"), tmdb_id=item.get("tmdb_id"),
            confirmed=bool(item.get("confirmed")),
        )
        numbered.append((phase_number, entry))
        if _is_avengers_title(item["name"]):
            phase_number += 1

    grouped: dict[int, list[PhaseEntry]] = {}
    if not already_closed:
        grouped[last.number] = list(last.entries)
    for number, entry in numbered:
        grouped.setdefault(number, []).append(entry)

    merged = list(static_phases[:-1]) if not already_closed else list(static_phases)
    for number, entries in grouped.items():
        merged.append(Phase(number, tuple(entries)))
    return tuple(merged)


def get_dynamic_phases() -> tuple[Phase, ...]:
    """The phase list, extended with anything Marvel Studios has announced
    since this project's static data was last curated — automatically, no
    code change required for a title added within the current saga.

    Falls back to :data:`MCU_PHASES` untouched on any failure.
    """
    try:
        from ..api.tmdb import get_mcu_lineup
        live = get_mcu_lineup()
    except Exception:
        live = None
    return merge_with_live_lineup(MCU_PHASES, live)


@dataclass
class EntryStatus:
    """One entry's watched state — deliberately independent of the calendar.

    Whether something is on the Shows sheet has no bearing here: this widget
    is its own self-contained checklist. You click a title, it's marked
    watched; click again to undo it. Nothing about the calendar is read or
    written by this module.
    """
    entry: PhaseEntry
    watched: bool = False


@dataclass
class PhaseProgress:
    phase: Phase
    statuses: tuple[EntryStatus, ...]

    @property
    def watched_count(self) -> int:
        return sum(1 for s in self.statuses if s.watched)

    @property
    def total_count(self) -> int:
        return len(self.statuses)

    @property
    def fraction(self) -> float:
        return self.watched_count / self.total_count if self.total_count else 0.0


def _is_watched(entry: PhaseEntry, watched_records: list[dict]) -> bool:
    """Whether ``entry`` was clicked "watched" in the widget. Matches by
    TMDB id when both sides have one, name otherwise — same two-tier rule
    ``domain.watchlist`` uses everywhere else in this app, just without
    touching the calendar at all."""
    from .watchlist import normalise
    entry_name = normalise(entry.name)
    for record in watched_records:
        if entry.tmdb_id and record.get("tmdb_id") == entry.tmdb_id:
            return True
        if normalise(record.get("name", "")) == entry_name:
            return True
    return False


def compute_phase_progress(phase: Phase, watched_records: list[dict] | None = None) -> PhaseProgress:
    """Watched state for every entry in ``phase``, sourced entirely from
    ``watched_records`` — never the calendar."""
    watched_records = watched_records or []
    statuses = tuple(
        EntryStatus(entry, _is_watched(entry, watched_records))
        for entry in phase.entries
    )
    return PhaseProgress(phase=phase, statuses=statuses)


def compute_all_progress(watched_records: list[dict] | None = None,
                         phases: tuple[Phase, ...] | None = None) -> tuple[PhaseProgress, ...]:
    phases = phases if phases is not None else MCU_PHASES
    return tuple(compute_phase_progress(phase, watched_records) for phase in phases)
