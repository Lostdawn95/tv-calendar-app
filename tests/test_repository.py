"""Shows repository: round-tripping, rotating backups, path isolation."""
from __future__ import annotations

import os

import pandas as pd

from tv_calendar.excel.repository import ShowsRepository


def _make_data_file(path: str) -> None:
    repo = ShowsRepository(path)
    repo.initialize()
    repo.append_show(["Monday", "Alpha", None, "", "", "", "01/01/2026", "tv", "not anime", "yes", 0])


def test_roundtrip_preserves_data(tmp_path):
    path = str(tmp_path / "w.yaml")
    _make_data_file(path)
    repo = ShowsRepository(path)
    frame = repo.read()
    repo.write_frame(frame)
    assert repo.read().astype(str).equals(frame.astype(str))


def test_write_then_read_returns_the_new_value(tmp_path):
    path = str(tmp_path / "w.yaml")
    _make_data_file(path)
    repo = ShowsRepository(path)
    frame = repo.read()
    frame.loc[0, "Watched"] = "02/01/2026"
    repo.write_frame(frame)
    assert repo.read().loc[0, "Watched"] == "02/01/2026"


def test_rotating_backup_caps_at_three(tmp_path):
    path = str(tmp_path / "w.yaml")
    _make_data_file(path)
    repo = ShowsRepository(path)
    frame = repo.read()
    for i in range(5):
        frame.loc[0, "Watched"] = f"0{i}/01/2026"
        repo.write_frame(frame)
    backups = [f for f in os.listdir(tmp_path) if ".bak" in f]
    assert len(backups) == 3


def test_backup_holds_previous_state(tmp_path):
    import yaml as pyyaml

    path = str(tmp_path / "w.yaml")
    _make_data_file(path)
    repo = ShowsRepository(path)
    frame = repo.read()
    frame.loc[0, "Watched"] = "first"
    repo.write_frame(frame)
    frame.loc[0, "Watched"] = "second"
    repo.write_frame(frame)
    # Live file has newest; bak1 has the state just before the last save.
    assert repo.read().loc[0, "Watched"] == "second"
    with open(f"{path}.bak1") as handle:
        prior = pyyaml.safe_load(handle)
    assert prior["shows"][0]["Watched"] == "first"


def test_read_reflects_writes_immediately(tmp_path):
    """No cache to invalidate any more — every read is fresh off disk."""
    path = str(tmp_path / "w.yaml")
    _make_data_file(path)
    repo = ShowsRepository(path)
    first = repo.read()
    updated = first.copy()
    updated.loc[0, "Watched"] = "changed"
    repo.write_frame(updated)
    assert repo.read().loc[0, "Watched"] == "changed"


def test_two_instances_at_different_paths_are_fully_isolated(tmp_path):
    """A repository pointed at a scratch path must never touch another
    instance's file — this is what every test (and ad-hoc verification
    script) in this project relies on to test safely against a copy."""
    path_a = str(tmp_path / "a.yaml")
    path_b = str(tmp_path / "b.yaml")
    _make_data_file(path_a)
    _make_data_file(path_b)

    repo_a = ShowsRepository(path_a)
    repo_b = ShowsRepository(path_b)

    frame_a = repo_a.read()
    frame_a.loc[0, "Name"] = "Changed In A"
    repo_a.write_frame(frame_a)

    assert repo_a.read().loc[0, "Name"] == "Changed In A"
    assert repo_b.read().loc[0, "Name"] == "Alpha"


def test_write_is_atomic_no_tmp_file_left_behind(tmp_path):
    path = str(tmp_path / "w.yaml")
    _make_data_file(path)
    repo = ShowsRepository(path)
    repo.write_frame(repo.read())
    leftovers = [f for f in os.listdir(tmp_path) if ".tmp-" in f]
    assert leftovers == []


def test_append_show_positional_values_map_correctly(tmp_path):
    path = str(tmp_path / "w.yaml")
    repo = ShowsRepository(path)
    repo.initialize()
    repo.append_show(["Friday", "Beta", 12345, "http://x", "01/02/2026",
                      "01/02/2026", "", "movie", "not anime", "no", 0])
    frame = repo.read()
    row = frame.iloc[0]
    assert row["Name"] == "Beta"
    assert row["TMDB ID"] == 12345
    assert row["Type"] == "movie"


def test_existing_names(tmp_path):
    path = str(tmp_path / "w.yaml")
    _make_data_file(path)
    repo = ShowsRepository(path)
    repo.append_show(["Tuesday", "Gamma", None, "", "", "", "", "tv", "not anime", "yes", 0])
    assert set(repo.existing_names()) == {"Alpha", "Gamma"}


def test_apply_watched_updates_matches_by_show_id_first(tmp_path):
    path = str(tmp_path / "w.yaml")
    repo = ShowsRepository(path)
    repo.initialize()
    repo.append_show(["Monday", "Same Name", None, "", "", "", "", "tv",
                      "not anime", "yes", 0])
    # Assign the Show ID through a full write rather than frame.loc[...] = —
    # a column that started entirely None infers as float64, and pandas
    # rejects setting a string into a float64 column in place.
    frame = repo.read()
    record = frame.to_dict("records")[0]
    record["Show ID"] = "tv-123"
    repo.write_frame(pd.DataFrame([record]))

    changed = repo.apply_watched_updates([("tv-123", "05/05/2026", True)])
    assert changed is True
    assert "05/05/2026" in repo.read().loc[0, "Watched"]


def test_apply_watched_updates_falls_back_to_name(tmp_path):
    path = str(tmp_path / "w.yaml")
    _make_data_file(path)
    repo = ShowsRepository(path)
    changed = repo.apply_watched_updates([("alpha", "03/01/2026", True)])
    assert changed is True
    assert "03/01/2026" in repo.read().loc[0, "Watched"]


def test_apply_watched_updates_can_unmark(tmp_path):
    path = str(tmp_path / "w.yaml")
    _make_data_file(path)
    repo = ShowsRepository(path)
    repo.apply_watched_updates([("alpha", "01/01/2026", False)])
    assert repo.read().loc[0, "Watched"] == ""


def test_apply_watched_updates_empty_list_is_a_noop(tmp_path):
    path = str(tmp_path / "w.yaml")
    _make_data_file(path)
    repo = ShowsRepository(path)
    assert repo.apply_watched_updates([]) is False
