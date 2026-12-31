"""New-season watch: detection rules, persistence, the refresh hook, the toast."""
from __future__ import annotations

from datetime import date, datetime

import pytest

from tv_calendar.domain import season_watch as sw
from tv_calendar.domain.episodes import latest_season_window

TODAY = date(2026, 12, 20)


def _store(tmp_path):
    return sw.SeasonWatchStore(tmp_path / "w.season_watch.json")


# ---------------------------------------------------------------- latest season
def test_latest_season_counts_an_undated_new_season():
    eps = [
        {"Season": 2, "Episode": 1, "Air Date": "2026-03-24"},
        {"Season": 2, "Episode": 8, "Air Date": "2026-05-05"},
        {"Season": 3, "Episode": 1, "Air Date": "Unknown"},
    ]
    season, start, end, first_ep, last_ep = latest_season_window(eps)
    assert season == 3 and start is None and end is None


def test_latest_season_dates_come_from_its_dated_episodes():
    eps = [
        {"Season": 2, "Episode": 1, "Air Date": "2026-03-24"},
        {"Season": 3, "Episode": 1, "Air Date": "2027-03-03"},
        {"Season": 3, "Episode": 2, "Air Date": "2027-03-10"},
    ]
    assert latest_season_window(eps) == (3, datetime(2027, 3, 3), datetime(2027, 3, 10), 1, 2)


def test_latest_season_of_nothing():
    assert latest_season_window([]) == (None, None, None, None, None)


# ---------------------------------------------------------------- detection
def test_first_sighting_is_only_a_baseline(tmp_path):
    store = _store(tmp_path)
    assert store.observe("tv-1", "Daredevil", 2, date(2026, 3, 25), TODAY) is None
    assert store.known["tv-1"]["season"] == 2


def test_new_season_with_a_date(tmp_path):
    store = _store(tmp_path)
    store.observe("tv-1", "Daredevil", 2, date(2026, 3, 25), TODAY)
    ev = store.observe("tv-1", "Daredevil", 3, date(2027, 3, 4), TODAY, tmdb_id=202555)
    assert ev.kind == sw.NEW_SEASON and ev.season == 3 and ev.premiere == "2027-03-04"
    assert ev.headline() == "Season 3 added"
    assert ev.when_text() == "Premieres Thu, Mar 4, 2027"


def test_new_season_without_a_date_then_its_date_is_set(tmp_path):
    store = _store(tmp_path)
    store.observe("tv-1", "Daredevil", 2, date(2026, 3, 25), TODAY)
    ev = store.observe("tv-1", "Daredevil", 3, None, TODAY)
    assert ev.kind == sw.NEW_SEASON and ev.when_text() == "Premiere date TBA"
    ev2 = store.observe("tv-1", "Daredevil", 3, date(2027, 3, 4), date(2027, 1, 5))
    assert ev2.kind == sw.DATE_SET and ev2.headline() == "Season 3 premiere date set"


def test_premiere_moved(tmp_path):
    store = _store(tmp_path)
    store.observe("tv-1", "Daredevil", 3, date(2027, 3, 4), TODAY)
    ev = store.observe("tv-1", "Daredevil", 3, date(2027, 4, 1), TODAY)
    assert ev.kind == sw.DATE_CHANGED and ev.previous == "2027-03-04"
    assert "(was Mar 4)" in ev.when_text()


def test_nothing_changed_is_quiet(tmp_path):
    store = _store(tmp_path)
    store.observe("tv-1", "Daredevil", 2, date(2026, 3, 25), TODAY)
    assert store.observe("tv-1", "Daredevil", 2, date(2026, 3, 25), TODAY) is None
    # TMDB losing the date isn't news either
    assert store.observe("tv-1", "Daredevil", 2, None, TODAY) is None


def test_edits_to_a_long_past_premiere_are_ignored(tmp_path):
    store = _store(tmp_path)
    store.observe("tv-1", "Old Show", 4, date(2025, 1, 10), TODAY)
    assert store.observe("tv-1", "Old Show", 4, date(2025, 1, 11), TODAY) is None


# ---------------------------------------------------------------- persistence
def test_store_round_trips_and_recent_is_today_only(tmp_path):
    store = _store(tmp_path)
    store.observe("tv-1", "Daredevil", 2, date(2026, 3, 25), date(2026, 12, 18))
    store.observe("tv-1", "Daredevil", 3, None, date(2026, 12, 18))          # 2 days ago
    store.observe("tv-2", "Severance", 2, date(2025, 1, 17), TODAY)
    store.observe("tv-2", "Severance", 3, date(2027, 1, 15), TODAY)          # today
    store.save()

    again = _store(tmp_path)
    assert [e.name for e in again.recent(TODAY, days=1)] == ["Severance"]
    assert {e.name for e in again.recent(TODAY, days=3)} == {"Severance", "Daredevil"}


def test_prune_drops_old_announcements(tmp_path):
    store = _store(tmp_path)
    store.events = [{"show_id": "a", "name": "A", "season": 2, "kind": sw.NEW_SEASON,
                     "premiere": None, "previous": None, "detected_on": "2026-10-01",
                     "tmdb_id": None}]
    store.prune(TODAY)
    assert store.events == []


def test_corrupt_file_starts_fresh(tmp_path):
    path = tmp_path / "w.season_watch.json"
    path.write_text("{not json", encoding="utf-8")
    store = sw.SeasonWatchStore(path)
    assert store.known == {} and store.events == []


def test_store_path_sits_beside_the_data_file(tmp_path):
    assert sw.store_path_for(tmp_path / "tv_shows.yaml") == tmp_path / "tv_shows.season_watch.json"


# ---------------------------------------------------------------- refresh hook
@pytest.fixture
def data_file(tmp_path, monkeypatch):
    from tv_calendar import config
    from tv_calendar.excel import service
    from tv_calendar.excel.repository import ShowsRepository

    path = str(tmp_path / "shows.yaml")
    repo = ShowsRepository(path)
    repo.initialize()
    repo.append_show(["Wednesday", "Daredevil: Born Again", 202555, "", "25/03/2026",
                      "06/05/2026", "", "tv", "not anime", "yes", 0])
    monkeypatch.setattr(service, "repository", repo)
    monkeypatch.setattr(config, "DATA_FILE", path)
    monkeypatch.setattr(config, "AUTO_DETECT_ANIME", False)
    return path, repo


def _tmdb(monkeypatch, season, start, end):
    from tv_calendar.excel import service
    monkeypatch.setattr(service, "get_latest_season_by_id",
                        lambda _id: (season, start, end, 1, 8 if end else None))


def test_refresh_moves_the_calendar_and_announces_the_new_season(data_file, monkeypatch):
    from tv_calendar.excel import service
    path, repo = data_file

    _tmdb(monkeypatch, 2, datetime(2026, 3, 24), datetime(2026, 5, 5))
    service.update_excel_with_air_dates(path)           # baseline: season 2
    assert sw.load_store(path).recent(date.today()) == []

    _tmdb(monkeypatch, 3, datetime(2027, 3, 3), datetime(2027, 4, 21))
    frame = service.update_excel_with_air_dates(path)   # TMDB added season 3

    # calendar row follows the new season (+1 day non-anime shift, as before)
    assert frame.loc[0, "Start date"] == "04/03/2027"
    assert repo.read().loc[0, "Start date"] == "04/03/2027"
    [event] = sw.load_store(path).recent(date.today())
    assert (event.name, event.season, event.kind, event.premiere) == \
        ("Daredevil: Born Again", 3, sw.NEW_SEASON, "2027-03-04")


def test_refresh_announces_an_undated_season_without_moving_the_calendar(data_file, monkeypatch):
    from tv_calendar.excel import service
    path, repo = data_file

    _tmdb(monkeypatch, 2, datetime(2026, 3, 24), datetime(2026, 5, 5))
    service.update_excel_with_air_dates(path)
    _tmdb(monkeypatch, 3, None, None)
    service.update_excel_with_air_dates(path)

    assert repo.read().loc[0, "Start date"] == "25/03/2026"     # season 2 stays
    [event] = sw.load_store(path).recent(date.today())
    assert event.premiere is None and event.when_text() == "Premiere date TBA"


def test_watch_can_be_switched_off(data_file, monkeypatch):
    from tv_calendar import config
    from tv_calendar.excel import service
    path, _ = data_file
    monkeypatch.setattr(config, "NEW_SEASON_NOTIFY", False)
    _tmdb(monkeypatch, 2, datetime(2026, 3, 24), datetime(2026, 5, 5))
    service.update_excel_with_air_dates(path)
    assert not sw.store_path_for(path).exists()


# ---------------------------------------------------------------- toast
def test_toast_text():
    from tv_calendar.ui import season_toast
    one = sw.SeasonEvent("tv-1", "Daredevil: Born Again", 3, sw.NEW_SEASON, "2027-03-04",
                         None, "2026-12-20", 202555)
    two = sw.SeasonEvent("tv-2", "Severance", 3, sw.DATE_SET, None, None, "2026-12-20")
    assert season_toast.header_text([one]) == "📺  Daredevil: Born Again: Season 3 added"
    assert season_toast.header_text([one, two]) == "📺  2 season updates for your shows"
    assert season_toast.event_key(one) == "tv-1|3|new_season|2027-03-04"
    body = str(season_toast.build_body([one]))
    assert "Premieres Thu, Mar 4, 2027" in body and "themoviedb.org/tv/202555" in body


def test_toast_callbacks_are_registered():
    import tv_calendar.app as app_module
    app = app_module.create_app(refresh_air_dates=False)
    names = {spec["callback"].__name__ for spec in app.callback_map.values()
             if spec.get("callback") is not None}
    assert {"announce_new_seasons", "remember_dismissed_seasons"} <= names
