"""Library statistics and runtime averaging."""
from __future__ import annotations

from datetime import date

import pandas as pd

from tv_calendar.domain.stats import (
    ASSUMED_EPISODE_MINUTES,
    average_runtimes,
    compute_stats,
)


def test_compute_stats_basic(sample_frame):
    stats = compute_stats(sample_frame, today=date(2026, 8, 12))
    # One Piece (3) + Dune (1) watched entries.
    assert stats.total_watched == 4
    assert stats.total_titles == 5
    assert stats.tv_titles == 4
    assert stats.movie_titles == 1
    assert stats.anime_titles == 1


def test_compute_stats_never_watched(sample_frame):
    stats = compute_stats(sample_frame, today=date(2026, 8, 12))
    # Live-action One Piece and both Rings of Power rows have no history.
    assert "ONE PIECE (Live Action)" in stats.never_watched
    assert len([n for n in stats.never_watched if "Rings" in n]) == 2


def test_compute_stats_top_shows(sample_frame):
    stats = compute_stats(sample_frame, today=date(2026, 8, 12))
    assert stats.top_shows[0] == ("One Piece", 3)


def test_compute_stats_empty():
    stats = compute_stats(pd.DataFrame())
    assert stats.total_watched == 0
    assert stats.total_titles == 0


def test_estimate_used_without_runtimes(sample_frame):
    stats = compute_stats(sample_frame, today=date(2026, 8, 12))
    assert not stats.runtime_is_measured
    # 3 One Piece episodes counted at the flat estimate (movie uses movie rate).
    assert stats.estimated_minutes >= 3 * ASSUMED_EPISODE_MINUTES


def test_real_runtimes_change_total(sample_frame):
    baseline = compute_stats(sample_frame, today=date(2026, 8, 12))
    stats = compute_stats(sample_frame, today=date(2026, 8, 12),
                          runtimes={"One Piece": 24.0})
    assert stats.runtime_is_measured
    assert stats.matched_runtime_shows == 1
    assert stats.estimated_minutes != baseline.estimated_minutes


def test_average_runtimes_from_dataframe_map():
    tv_map = {
        "Monday": {
            "One Piece": pd.DataFrame({"Runtime": [24, 24, 24]}),
            "The Rookie": pd.DataFrame({"Runtime": [43, 45, 44]}),
            "No Runtime": pd.DataFrame({"Episode": [1, 2]}),  # column absent
        }
    }
    result = average_runtimes(tv_map)
    assert result == {"One Piece": 24.0, "The Rookie": 44.0}


def test_average_runtimes_from_episode_lists():
    result = average_runtimes({"One Piece": [{"Runtime": 24}, {"Runtime": 26}]})
    assert result == {"One Piece": 25.0}


def test_average_runtimes_ignores_junk():
    tv_map = {"Mon": {"X": pd.DataFrame({"Runtime": [None, "N/A", 0, -5]})}}
    assert average_runtimes(tv_map) == {}
    assert average_runtimes({}) == {}
