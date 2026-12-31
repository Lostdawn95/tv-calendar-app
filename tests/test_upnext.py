"""Up Next backlog and watch-activity heatmap."""
from __future__ import annotations

from datetime import date

import pandas as pd

from tv_calendar.domain.upnext import (
    compute_genre_heatmap,
    compute_heatmap,
    compute_up_next,
)


def _episodes_for(mapping):
    return lambda tmdb_id: mapping.get(tmdb_id, [])


def test_up_next_finds_oldest_unwatched_aired():
    frame = pd.DataFrame([
        {"Name": "One Piece", "TMDB ID": 37854, "Type": "tv",
         "Watched": "05/04/2026, 12/04/2026", "Link": "x"},
    ])
    episodes = {37854: [
        {"Inferred Season": 1, "Inferred Episode": i, "Air Date": d}
        for i, d in enumerate(
            ["05/04/2026", "12/04/2026", "19/04/2026", "26/04/2026"], 1)
    ]}
    result = compute_up_next(frame, _episodes_for(episodes), today=date(2026, 4, 30))
    assert len(result) == 1
    assert result[0].season == 1 and result[0].episode == 3
    assert result[0].behind_by == 2  # eps 3 & 4 aired-unwatched


def test_up_next_excludes_caught_up():
    frame = pd.DataFrame([
        {"Name": "Caught Up", "TMDB ID": 999, "Type": "tv", "Watched": "01/04/2026"},
    ])
    episodes = {999: [{"Inferred Season": 1, "Inferred Episode": 1, "Air Date": "01/04/2026"}]}
    assert compute_up_next(frame, _episodes_for(episodes), today=date(2026, 4, 30)) == []


def test_up_next_excludes_movies():
    frame = pd.DataFrame([{"Name": "A Movie", "TMDB ID": 111, "Type": "movie", "Watched": ""}])
    assert compute_up_next(frame, _episodes_for({}), today=date(2026, 4, 30)) == []


def test_up_next_excludes_future_episodes():
    frame = pd.DataFrame([{"Name": "Future", "TMDB ID": 5, "Type": "tv", "Watched": ""}])
    episodes = {5: [{"Inferred Season": 1, "Inferred Episode": 1, "Air Date": "01/01/2099"}]}
    assert compute_up_next(frame, _episodes_for(episodes), today=date(2026, 4, 30)) == []


def test_up_next_sorted_most_behind_first():
    frame = pd.DataFrame([
        {"Name": "A", "TMDB ID": 1, "Type": "tv", "Watched": ""},
        {"Name": "B", "TMDB ID": 2, "Type": "tv", "Watched": ""},
    ])
    episodes = {
        1: [{"Inferred Season": 1, "Inferred Episode": 1, "Air Date": "01/04/2026"}],
        2: [{"Inferred Season": 1, "Inferred Episode": i, "Air Date": d}
            for i, d in enumerate(["01/04/2026", "08/04/2026", "15/04/2026"], 1)],
    }
    result = compute_up_next(frame, _episodes_for(episodes), today=date(2026, 4, 30))
    assert [n.name for n in result] == ["B", "A"]  # B is 3 behind, A is 1


def test_up_next_respects_explicit_cutoff():
    """A show dropped long ago must not report a huge phantom backlog."""
    frame = pd.DataFrame([{"Name": "Old", "TMDB ID": 1, "Type": "tv", "Watched": ""}])
    episodes = {1: [
        {"Inferred Season": 1, "Inferred Episode": i, "Air Date": d}
        for i, d in enumerate(
            ["01/01/2025", "08/01/2025", "15/01/2025",   # long ago
             "05/07/2026", "12/07/2026"], 1)             # recent
    ]}
    result = compute_up_next(frame, _episodes_for(episodes),
                             today=date(2026, 8, 13), since="01/07/2026")
    assert len(result) == 1
    assert result[0].behind_by == 2          # only the two recent ones
    assert result[0].episode == 4            # next up is the first recent one


def test_up_next_cutoff_accepts_iso():
    frame = pd.DataFrame([{"Name": "X", "TMDB ID": 1, "Type": "tv", "Watched": ""}])
    episodes = {1: [{"Inferred Season": 1, "Inferred Episode": 1, "Air Date": "05/07/2026"}]}
    result = compute_up_next(frame, _episodes_for(episodes),
                             today=date(2026, 8, 13), since="2026-07-01")
    assert len(result) == 1


def test_up_next_cutoff_can_exclude_everything():
    frame = pd.DataFrame([{"Name": "X", "TMDB ID": 1, "Type": "tv", "Watched": ""}])
    episodes = {1: [{"Inferred Season": 1, "Inferred Episode": 1, "Air Date": "05/07/2026"}]}
    assert compute_up_next(frame, _episodes_for(episodes),
                           today=date(2026, 8, 13), since="01/08/2026") == []


def test_shifted_watched_ticks_are_counted():
    """Regression: calendar cells are stored under (air date + 1) for non-anime
    because of the shift rule in service.py. Up Next used exact-string matching
    and therefore missed every ticked episode, reporting a huge phantom
    backlog. A one-day tolerance on either side fixes it."""
    frame = pd.DataFrame([{
        "Name": "Weekly Show", "TMDB ID": 1, "Type": "tv", "Link": "",
        # Ticked on the calendar cell = air_date + 1
        "Watched": "06/04/2026, 13/04/2026, 20/04/2026",
    }])
    # TMDB reports the raw air date (a day earlier).
    episodes = [
        {"Inferred Season": 1, "Inferred Episode": 1, "Air Date": "2026-04-05"},
        {"Inferred Season": 1, "Inferred Episode": 2, "Air Date": "2026-04-12"},
        {"Inferred Season": 1, "Inferred Episode": 3, "Air Date": "2026-04-19"},
        {"Inferred Season": 1, "Inferred Episode": 4, "Air Date": "2026-04-26"},
    ]
    result = compute_up_next(frame, _episodes_for({1: episodes}),
                             today=date(2026, 4, 30), since=date(2026, 4, 1))
    assert len(result) == 1
    assert result[0].behind_by == 1     # only ep 4 unwatched
    assert result[0].episode == 4


def test_tolerance_does_not_bleed_across_weekly_episodes():
    """A tick three days off the air date must NOT count as watched."""
    frame = pd.DataFrame([{"Name": "X", "TMDB ID": 1, "Type": "tv",
                           "Watched": "08/04/2026"}])
    episodes = [{"Inferred Season": 1, "Inferred Episode": 1, "Air Date": "2026-04-05"}]
    result = compute_up_next(frame, _episodes_for({1: episodes}),
                             today=date(2026, 4, 30), since=date(2026, 4, 1))
    assert len(result) == 1 and result[0].behind_by == 1


def test_resolve_since_handles_bad_input():
    from tv_calendar.domain.upnext import resolve_since

    today = date(2026, 8, 13)
    assert resolve_since(today, date(2026, 7, 1)) == date(2026, 7, 1)
    assert resolve_since(today, "01/07/2026") == date(2026, 7, 1)
    # Garbage falls back to the rolling window rather than raising.
    assert resolve_since(today, "not-a-date") is not None


def test_heatmap_counts(sample_frame):
    heatmap = compute_heatmap(sample_frame, today=date(2026, 8, 12))
    # Only the three One Piece watches fall inside the trailing-year window;
    # the Dune watch dated 18/12/2026 is in the future relative to "today".
    assert heatmap.total == 3
    assert heatmap.count(date(2026, 4, 7)) == 1
    assert heatmap.max_in_day >= 1


def test_heatmap_respects_window(sample_frame):
    # A tiny window that excludes the April/December watches.
    heatmap = compute_heatmap(sample_frame, days=1, today=date(2026, 8, 12))
    assert heatmap.total == 0


def test_genre_heatmap_attributes_genres():
    frame = pd.DataFrame([
        {"Name": "Anime Show", "TMDB ID": 1, "Type": "tv",
         "Watched": "05/04/2026, 12/04/2026"},
        {"Name": "Comedy Show", "TMDB ID": 2, "Type": "tv", "Watched": "05/04/2026"},
    ])
    genres = {1: ("Animation",), 2: ("Comedy",)}
    heatmap = compute_genre_heatmap(
        frame, lambda tid, mt: genres.get(tid, ()), today=date(2026, 8, 12))
    assert heatmap.by_genre["Animation"] == 2
    assert heatmap.by_genre["Comedy"] == 1
    assert heatmap.dominant_genre(date(2026, 4, 5)) in {"Animation", "Comedy"}


def test_genre_heatmap_defaults_to_other():
    frame = pd.DataFrame([{"Name": "X", "TMDB ID": 9, "Type": "tv", "Watched": "05/04/2026"}])
    heatmap = compute_genre_heatmap(
        frame, lambda tid, mt: (), today=date(2026, 8, 12))
    assert heatmap.by_genre.get("Other") == 1


def test_empty_frame_is_safe():
    assert compute_up_next(pd.DataFrame(), _episodes_for({})) == []
    assert compute_heatmap(pd.DataFrame()).total == 0
    assert compute_genre_heatmap(pd.DataFrame(), lambda t, m: ()).total == 0


def test_calendar_date_reflects_the_shift():
    """The panel should show the date you actually clicked, not TMDB's raw one."""
    frame = pd.DataFrame([{"Name": "Show", "TMDB ID": 1, "Type": "tv",
                           "Anime": "not anime", "Watched": ""}])
    episodes = [{"Inferred Season": 7, "Inferred Episode": 11, "Air Date": "2026-07-28"}]
    result = compute_up_next(frame, _episodes_for({1: episodes}),
                             today=date(2026, 8, 13), since=date(2026, 5, 15))
    assert result[0].air_date == date(2026, 7, 28)       # TMDB's date
    assert result[0].calendar_date == date(2026, 7, 29)  # the cell you tick


def test_calendar_date_unshifted_for_anime():
    frame = pd.DataFrame([{"Name": "Anime", "TMDB ID": 1, "Type": "tv",
                           "Anime": "anime", "Watched": ""}])
    episodes = [{"Inferred Season": 1, "Inferred Episode": 1, "Air Date": "2026-07-05"}]
    result = compute_up_next(frame, _episodes_for({1: episodes}),
                             today=date(2026, 8, 13), since=date(2026, 5, 15))
    assert result[0].calendar_date == date(2026, 7, 5)
