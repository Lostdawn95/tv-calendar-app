"""Season progress and watched-date parsing."""
from __future__ import annotations

from datetime import date

from tv_calendar.domain.progress import parse_watched_dates, season_progress


def test_parse_watched_dates_basic():
    assert parse_watched_dates("05/04/2026, 12/04/2026") == {"05/04/2026", "12/04/2026"}


def test_parse_watched_dates_handles_junk():
    assert parse_watched_dates("") == set()
    assert parse_watched_dates(None) == set()
    assert parse_watched_dates("nan") == set()
    # whitespace and trailing commas
    assert parse_watched_dates(" 05/04/2026 ,,") == {"05/04/2026"}


def test_progress_counts_watched_aired_total(episodes_weekly):
    watched = {"05/04/2026", "12/04/2026", "19/04/2026"}
    progress = season_progress(episodes_weekly, watched, season=1, today=date(2026, 5, 20))
    assert progress.watched == 3
    assert progress.aired == 7      # seven have aired by 20 May
    assert progress.total == 12
    assert progress.behind_by == 4
    assert not progress.is_caught_up


def test_progress_caught_up(episodes_weekly):
    watched = {"05/04/2026", "12/04/2026"}
    progress = season_progress(episodes_weekly, watched, season=1, today=date(2026, 4, 13))
    assert progress.aired == 2
    assert progress.is_caught_up
    assert progress.behind_by == 0


def test_progress_before_premiere(episodes_weekly):
    progress = season_progress(episodes_weekly, set(), season=1, today=date(2026, 1, 1))
    assert progress.aired == 0
    assert progress.total == 12
    assert progress.pct_of_aired == 0.0


def test_progress_isolates_seasons(episodes_weekly):
    mixed = episodes_weekly + [{"Inferred Season": 2, "Air Date": "05/04/2026"}]
    progress = season_progress(mixed, set(), season=1, today=date(2026, 5, 20))
    assert progress.total == 12  # season 2 episode excluded


def test_progress_accepts_iso_dates():
    episodes = [{"Inferred Season": 1, "Air Date": "2026-04-05"}]
    progress = season_progress(episodes, {"05/04/2026"}, season=1, today=date(2026, 6, 1))
    assert progress.watched == 1


def test_progress_tolerates_bad_dates():
    episodes = [
        {"Inferred Season": 1, "Air Date": "N/A"},
        {"Inferred Season": 1, "Air Date": None},
        {"Inferred Season": 1, "Air Date": "05/04/2026"},
    ]
    progress = season_progress(episodes, {"05/04/2026"}, season=1, today=date(2026, 6, 1))
    assert progress.aired == 1
    assert progress.watched == 1
