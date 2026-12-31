"""Guards for the GUI-responsiveness changes.

Fully offline. Every repository here points at a pytest tmp_path — never the
live data file.
"""
from __future__ import annotations

import os
import threading
import time
from datetime import date

import yaml as pyyaml

from tv_calendar.excel import yaml_backend
from tv_calendar.excel.repository import ShowsRepository
from tv_calendar.infra import cache


def _repo_with_one_show(tmp_path) -> tuple[ShowsRepository, str]:
    path = str(tmp_path / "shows.yaml")
    repo = ShowsRepository(path)
    repo.initialize()
    repo.append_show(["Monday", "Alpha", 1, "", "01/01/2026", "", "", "tv", "not anime", "yes", 0])
    return repo, path


# -- YAML parse cache -------------------------------------------------------

def test_read_doc_returns_independent_copies(tmp_path):
    _, path = _repo_with_one_show(tmp_path)
    first = yaml_backend.read_doc(path)
    first["shows"][0]["Name"] = "MUTATED"
    first["shows"].append({"Name": "extra"})
    second = yaml_backend.read_doc(path)
    assert second["shows"][0]["Name"] == "Alpha"
    assert len(second["shows"]) == 1


def test_external_edit_is_picked_up(tmp_path):
    """A hand edit in a text editor must show on the next read."""
    repo, path = _repo_with_one_show(tmp_path)
    assert repo.read().loc[0, "Name"] == "Alpha"
    with open(path, encoding="utf-8") as fh:
        doc = pyyaml.safe_load(fh)
    doc["shows"][0]["Name"] = "Edited By Hand, longer name"
    time.sleep(0.01)
    with open(path, "w", encoding="utf-8") as fh:
        pyyaml.safe_dump(doc, fh, sort_keys=False)
    assert repo.read().loc[0, "Name"] == "Edited By Hand, longer name"


def test_own_write_is_visible_immediately(tmp_path):
    repo, _ = _repo_with_one_show(tmp_path)
    repo.apply_watched_updates([("Alpha", "05/01/2026", True)])
    assert repo.read().loc[0, "Watched"] == "05/01/2026"


# -- no-op writes are skipped ----------------------------------------------

def test_watched_update_that_changes_nothing_does_not_write(tmp_path):
    repo, path = _repo_with_one_show(tmp_path)
    repo.apply_watched_updates([("Alpha", "05/01/2026", True)])
    before = os.stat(path).st_mtime_ns
    backups_before = sorted(f for f in os.listdir(tmp_path) if ".bak" in f)
    time.sleep(0.01)
    changed = repo.apply_watched_updates([("Alpha", "05/01/2026", True)])  # already ticked
    assert changed is False
    assert os.stat(path).st_mtime_ns == before
    assert sorted(f for f in os.listdir(tmp_path) if ".bak" in f) == backups_before


def test_mutator_returning_none_still_writes(tmp_path):
    """Existing mutators return None -> unchanged always-write behaviour."""
    _, path = _repo_with_one_show(tmp_path)
    before = os.stat(path).st_mtime_ns
    time.sleep(0.01)
    yaml_backend.update_doc(lambda doc: None, path)
    assert os.stat(path).st_mtime_ns != before


# -- adding a show keeps the network caches warm -----------------------------

def test_append_show_does_not_wipe_network_caches(tmp_path):
    calls = []

    @cache.ttl_cache(ttl=60)
    def fake_fetch(x):
        calls.append(x)
        return x

    fake_fetch(1)
    repo, _ = _repo_with_one_show(tmp_path)
    repo.append_show(["Tuesday", "Beta", 2, "", "", "", "", "tv", "not anime", "yes", 0])
    fake_fetch(1)
    assert calls == [1], "append_show must not invalidate unrelated caches"


# -- stale-while-revalidate -----------------------------------------------

def test_stale_off_by_default_blocks_and_refetches():
    calls = []

    @cache.ttl_cache(ttl=0.05)
    def f(x):
        calls.append(x)
        return len(calls)

    assert f("k") == 1
    time.sleep(0.08)
    assert f("k") == 2          # expired, no stale window -> synchronous refetch
    assert calls == ["k", "k"]


def test_stale_serves_old_value_then_refreshes_in_background():
    release = threading.Event()
    calls = []

    @cache.ttl_cache(ttl=0.05, stale=60)
    def f(x):
        calls.append(x)
        if len(calls) > 1:
            release.wait(2)     # the background refresh is "slow"
        return len(calls)

    assert f("k") == 1
    time.sleep(0.08)
    started = time.perf_counter()
    assert f("k") == 1          # stale value, returned immediately
    assert f("k") == 1          # a second stale read doesn't start another refresh
    assert time.perf_counter() - started < 0.5
    release.set()
    for _ in range(100):
        if len(calls) == 2 and f("k") == 2:
            break
        time.sleep(0.02)
    assert f("k") == 2          # refreshed value now served
    assert calls == ["k", "k"]  # exactly one background refresh


def test_stale_entry_is_still_deep_copied():
    @cache.ttl_cache(ttl=0.01, stale=60)
    def f():
        return [{"a": 1}]

    f()
    time.sleep(0.03)
    stale = f()
    stale[0]["a"] = 999
    assert f()[0]["a"] == 1


def test_invalidate_all_disables_stale_serving():
    calls = []

    @cache.ttl_cache(ttl=60, stale=60)
    def f():
        calls.append(1)
        return len(calls)

    f()
    cache.invalidate_all()
    assert f() == 2             # explicit refresh path stays synchronous


# -- watched ticks feed only the panels that show watched state ------------

def _walk_ids(component, found):
    cid = getattr(component, "id", None)
    if isinstance(cid, str):
        found.add(cid)
    children = getattr(component, "children", None)
    if isinstance(children, (list, tuple)):
        for child in children:
            _walk_ids(child, found)
    elif children is not None and hasattr(children, "to_plotly_json"):
        _walk_ids(children, found)


def test_watched_trigger_is_in_the_static_layout():
    """Every Output id must exist in the STATIC layout."""
    from tv_calendar.ui.layout import build_layout

    ids: set[str] = set()
    _walk_ids(build_layout(calendar_grid=[], today=date.today()), ids)
    assert "watched-trigger" in ids
    assert "refresh-trigger" in ids


def test_watched_tick_no_longer_drives_refresh_trigger():
    import dash
    from tv_calendar.callbacks import calendar_cb, tvshows, upcoming

    app = dash.Dash(__name__, suppress_callback_exceptions=True)
    calendar_cb.register(app)
    upcoming.register(app)
    tvshows.register(app)

    def outputs_of(name):
        for key, spec in app.callback_map.items():
            if spec["callback"].__name__ == name:
                return key
        raise AssertionError(name)

    def inputs_of(name):
        for spec in app.callback_map.values():
            if spec["callback"].__name__ == name:
                return {f'{i["id"]}.{i["property"]}' for i in spec["inputs"]}
        raise AssertionError(name)

    watched_out = outputs_of("update_watched")
    assert "watched-trigger.data" in watched_out
    assert "refresh-trigger" not in watched_out
    assert "watched-trigger.data" in inputs_of("update_upcoming_releases")
    assert "watched-trigger.data" in inputs_of("update_tvshow_results")
    # Adds/edits/refresh button still refresh the calendar as before.
    assert "refresh-trigger.data" in inputs_of("update_calendar")
    assert "edit-action.data" in inputs_of("update_calendar")


def test_tvshows_reuses_discovery_only_for_data_triggers(monkeypatch):
    from tv_calendar.callbacks import tvshows

    calls = []
    monkeypatch.setattr(tvshows, "search_tv_shows",
                        lambda f, q: calls.append((tuple(f), q)) or [{"title": "X"}])
    monkeypatch.setattr(tvshows, "_last_search", None)

    tvshows._shows_for_render(["hbo"], "", data_only_trigger=False)   # user search
    tvshows._shows_for_render(["hbo"], "", data_only_trigger=True)    # watched tick
    assert len(calls) == 1
    tvshows._shows_for_render(["hbo", "netflix"], "", data_only_trigger=True)  # filters changed
    assert len(calls) == 2
    tvshows._shows_for_render(["hbo", "netflix"], "", data_only_trigger=False)  # explicit search
    assert len(calls) == 3
