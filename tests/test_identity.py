"""Show identity: stable ids, rename-safety, collision handling."""
from __future__ import annotations

import pandas as pd

from tv_calendar.domain.identity import (
    SHOW_ID_COLUMN,
    assign_show_ids,
    find_duplicate_tmdb_rows,
    row_show_id,
    slugify,
)


def test_assign_gives_every_row_a_unique_id(sample_frame):
    result, assigned = assign_show_ids(sample_frame)
    assert assigned == len(sample_frame)
    assert result[SHOW_ID_COLUMN].is_unique


def test_distinct_tmdb_ids_stay_separate(sample_frame):
    result, _ = assign_show_ids(sample_frame)
    op = result[result["Name"].str.contains("One Piece", case=False)]
    ids = set(op[SHOW_ID_COLUMN])
    assert ids == {"tv-37854", "tv-111110"}


def test_same_tmdb_id_on_two_rows_does_not_merge(sample_frame):
    result, _ = assign_show_ids(sample_frame)
    rop = result[result["TMDB ID"] == 84773]
    ids = list(rop[SHOW_ID_COLUMN])
    assert ids[0] != ids[1]
    assert ids == ["tv-84773", "tv-84773-2"]


def test_assign_is_idempotent(sample_frame):
    once, _ = assign_show_ids(sample_frame)
    twice, assigned = assign_show_ids(once)
    assert assigned == 0
    assert twice[SHOW_ID_COLUMN].equals(once[SHOW_ID_COLUMN])


def test_rename_preserves_id(sample_frame):
    once, _ = assign_show_ids(sample_frame)
    original_id = once.loc[0, SHOW_ID_COLUMN]
    once.loc[0, "Name"] = "One Piece (renamed)"
    again, assigned = assign_show_ids(once)
    assert assigned == 0
    assert again.loc[0, SHOW_ID_COLUMN] == original_id


def test_row_without_tmdb_id_falls_back_to_slug():
    frame = pd.DataFrame([{"Name": "My Show", "Type": "tv", "TMDB ID": None}])
    result, _ = assign_show_ids(frame)
    assert result.loc[0, SHOW_ID_COLUMN] == "tv-my-show"


def test_find_duplicate_tmdb_rows(sample_frame):
    result, _ = assign_show_ids(sample_frame)
    dupes = find_duplicate_tmdb_rows(result)
    assert len(dupes) == 1
    assert dupes[0]["tmdb_id"] == 84773
    assert dupes[0]["count"] == 2


def test_empty_frame_is_safe():
    result, assigned = assign_show_ids(pd.DataFrame())
    assert assigned == 0
    assert find_duplicate_tmdb_rows(pd.DataFrame()) == []


def test_row_show_id_reads_and_handles_missing():
    row = pd.Series({SHOW_ID_COLUMN: "tv-1", "Name": "X"})
    assert row_show_id(row) == "tv-1"
    assert row_show_id(pd.Series({"Name": "X"})) is None


def test_slugify():
    assert slugify("One Piece!") == "one-piece"
    assert slugify("Löwenzahn: Über Alles") == "lowenzahn-uber-alles"
    assert slugify("") == "unknown"
