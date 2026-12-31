"""🔔 Updates (show status alerts + feed) and 🍿 Watch Planner."""
from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from tv_calendar import config
from tv_calendar.domain import date_watch, planner as plan, season_watch, updates_feed
from tv_calendar.domain.season_watch import (STATUS_CANCELED, STATUS_ENDED, STATUS_REVIVED,
                                             SeasonWatchStore)

TODAY = date(2026, 12, 22)


# ---------------------------------------------------------------- status alerts
@pytest.fixture
def store(tmp_path):
    return SeasonWatchStore(tmp_path / "x.season_watch.json")


def test_first_sighting_is_only_a_baseline(store):
    assert store.observe_status("tv-1", "Show", "Canceled", TODAY, 1, 2) is None
    assert store.observe_status("tv-1", "Show", "Canceled", TODAY, 1, 2) is None


@pytest.mark.parametrize("before, after, kind", [
    ("Returning Series", "Canceled", STATUS_CANCELED),
    ("Returning Series", "Ended", STATUS_ENDED),
    ("In Production", "Ended", STATUS_ENDED),
    ("Ended", "Returning Series", STATUS_REVIVED),
    ("Canceled", "In Production", STATUS_REVIVED),
    ("Canceled", "Ended", None),               # TMDB tidying, not news
    ("Returning Series", "In Production", None),
    ("Planned", "Returning Series", None),
])
def test_status_changes(store, before, after, kind):
    store.observe_status("tv-1", "Daredevil", before, TODAY - timedelta(days=1), 1, 3)
    event = store.observe_status("tv-1", "Daredevil", after, TODAY, 1, 3)
    assert (event.kind if event else None) == kind


def test_status_texts(store):
    store.observe_status("tv-1", "Daredevil", "Returning Series", TODAY, 1, 3)
    cancelled = store.observe_status("tv-1", "Daredevil", "Canceled", TODAY, 1, 3)
    assert cancelled.headline() == "Cancelled" and cancelled.when_text() == "Season 3 was its last"
    store.observe_status("tv-2", "Gen V", "Returning Series", TODAY, 2, 1)
    ended = store.observe_status("tv-2", "Gen V", "Ended", TODAY, 2, 1)
    assert ended.headline() == "Series ended" and ended.when_text() == "Finished after 1 season"
    back = store.observe_status("tv-1", "Daredevil", "Returning Series", TODAY, 1, 3)
    assert back.headline() == "Renewed" and back.when_text() == "Back after it was cancelled"


def test_status_and_new_season_same_day_both_kept(store):
    store.observe("tv-1", "Show", 2, None, TODAY - timedelta(days=2), 1)
    store.observe_status("tv-1", "Show", "Ended", TODAY - timedelta(days=2), 1, 2)
    store.observe("tv-1", "Show", 3, None, TODAY, 1)
    store.observe_status("tv-1", "Show", "Returning Series", TODAY, 1, 3)
    kinds = {e.kind for e in store.recent(TODAY)}
    assert kinds == {season_watch.NEW_SEASON, STATUS_REVIVED}


def test_toast_handles_status_events(store):
    from tv_calendar.ui import season_toast
    store.observe_status("tv-1", "Daredevil", "Returning Series", TODAY, 1, 3)
    ev = store.observe_status("tv-1", "Daredevil", "Canceled", TODAY, 1, 3)
    body = season_toast.build_body([ev])
    assert "Show status from TMDB." in str(body)
    assert season_toast.badge_colour(ev.kind) == "#DC2626"


def test_refresh_fetches_status_for_every_tv_show(monkeypatch):
    """Pinned rows (Updatable "no") count too; movies and games don't."""
    from tv_calendar.api import tmdb
    from tv_calendar.excel import service
    monkeypatch.setattr(config, "SHOW_STATUS_NOTIFY", True)
    asked = []

    def profile(tmdb_id, kind):
        asked.append((tmdb_id, kind))
        return SimpleNamespace(status="Ended", number_of_seasons=2)
    monkeypatch.setattr(tmdb, "get_media_profile", profile)
    frame = pd.DataFrame([
        {"Name": "A", "Type": "tv", "TMDB ID": 1.0, "Updatable": "no", "Show ID": "tv-1"},
        {"Name": "B", "Type": "movie", "TMDB ID": 2.0, "Show ID": "movie-2"},
        {"Name": "C", "Type": "tv", "TMDB ID": None, "Show ID": "tv-c"},
        {"Name": "D", "Type": "game", "TMDB ID": None, "Show ID": "game-d"},
    ])
    assert service._fetch_show_statuses(frame) == [("tv-1", "A", 1, "Ended", 2)]
    assert asked == [(1, "tv")]
    monkeypatch.setattr(config, "SHOW_STATUS_NOTIFY", False)
    assert service._fetch_show_statuses(frame) == []


# ---------------------------------------------------------------- 🔔 feed
def test_feed_collects_both_memories_newest_first(tmp_path):
    data = tmp_path / "tv_shows.yaml"
    with season_watch.editing(data, TODAY) as s:
        s.observe_status("tv-1", "Daredevil", "Returning Series", TODAY - timedelta(days=5), 1, 3)
        s.observe_status("tv-1", "Daredevil", "Canceled", TODAY - timedelta(days=4), 1, 3)
        s.observe("tv-2", "The Bear", 4, None, TODAY - timedelta(days=9), 2)
        s.observe("tv-2", "The Bear", 5, date(2027, 6, 1), TODAY, 2)
    ds = date_watch.DateWatchStore(date_watch.store_path_for(data))
    entry = lambda iso: date_watch.Entry(key="m-3", name="Dune", label="Movie", tmdb=iso, shown=iso,
                                         tmdb_id=3, kind="movie")
    ds.observe({"m-3": entry("2026-12-30")}, TODAY - timedelta(days=3))
    ds.observe({"m-3": entry("2027-01-13")}, TODAY - timedelta(days=1))
    ds.save()

    items = updates_feed.collect(data, TODAY, 30)
    assert [(i.name, i.headline) for i in items] == [
        ("The Bear", "Season 5 added"), ("Dune", "Delayed 14 days"), ("Daredevil", "Cancelled")]
    assert items[1].detail == "Wed, Dec 30 → Wed, Jan 13" and items[1].tone == "bad"
    assert items[2].icon == "🪦" and items[2].href == "https://www.themoviedb.org/tv/1"
    assert len({i.key for i in items}) == 3
    assert updates_feed.collect(data, TODAY, 3)[-1].name == "Dune"     # shorter window
    assert updates_feed.day_label("2026-12-21", TODAY) == "Yesterday"


def test_feed_body_marks_new_items(tmp_path):
    from tv_calendar.ui import watch_panels as view
    item = updates_feed.FeedItem(key="k", day=TODAY.isoformat(), icon="📺", name="X",
                                 headline="Renewed", detail="d", tone="good")
    assert "tvc-upd-row--new" in str(view.updates_body([item], TODAY, set(), 30))
    assert "tvc-upd-row--new" not in str(view.updates_body([item], TODAY, {"k"}, 30))
    assert "Nothing new" in str(view.updates_body([], TODAY, set(), 30))
    assert view.updates_header(0) == "🔔 Updates" and "3" in str(view.updates_header(3))


# ---------------------------------------------------------------- 🍿 storage
def test_planner_storage(tmp_path):
    from tv_calendar.excel import yaml_backend
    from tv_calendar.excel.planner import PlannerRepository
    path = str(tmp_path / "d.yaml")
    yaml_backend._write_doc({"shows": [{"Name": "A", "Show ID": "tv-1"}], "countdowns": []}, path)
    repo = PlannerRepository(path)
    assert repo.add("tv-1", "A", "binge", TODAY)
    assert not repo.add("tv-1", "A", "binge", TODAY)            # no duplicates
    assert not repo.add("x", "X", "nonsense", TODAY)
    assert repo.read() == [{"Show ID": "tv-1", "Name": "A", "Kind": "binge", "Added": "2026-12-22"}]
    assert yaml_backend.read_doc(path)["shows"] == [{"Name": "A", "Show ID": "tv-1"}]
    assert repo.remove("tv-1") and not repo.remove("tv-1")
    assert repo.read() == []


# ---------------------------------------------------------------- 🍿 binge
def _ep(season, n, iso, runtime=40):
    return {"Season": season, "Episode": n, "Air Date": iso, "Runtime": runtime}


def _cal(iso, shift=1):
    """The calendar tick for an episode (air + 1 for non-anime)."""
    return (date.fromisoformat(iso) + timedelta(days=shift)).strftime("%d/%m/%Y")


def test_binge_mid_season():
    eps = [_ep(1, 1, "2025-01-01"), _ep(2, 1, "2026-12-01"), _ep(2, 2, "2026-12-08"),
           _ep(2, 3, "2026-12-15"), _ep(2, 4, "2026-12-29", None), _ep(2, 5, "2027-01-05")]
    b = plan.binge_status("tv-1", "X", 1, eps, _cal("2026-12-01"), False, TODAY)
    assert (b.season, b.total, b.aired, b.watched, b.waiting, b.left) == (2, 5, 3, 1, 2, 4)
    assert b.minutes_left == 4 * 40                 # the missing runtime uses the season's usual one
    assert not b.ready and b.finale == date(2027, 1, 6) and b.next_episode == date(2026, 12, 30)
    assert b.premiere is None and not b.done


def test_binge_ready_and_done():
    eps = [_ep(1, 1, "2026-11-01"), _ep(1, 2, "2026-11-08")]
    b = plan.binge_status("tv-1", "X", 1, eps, "", True, TODAY)
    assert b.ready and b.waiting == 2 and not b.done
    ticks = ", ".join(_cal(e["Air Date"], 0) for e in eps)
    assert plan.binge_status("tv-1", "X", 1, eps, ticks, True, TODAY).done


def test_binge_season_not_started_yet():
    eps = [_ep(1, 1, "2027-01-10"), _ep(1, 2, "2027-01-17"), _ep(1, 3, "Unknown")]
    b = plan.binge_status("tv-1", "X", 1, eps, "", False, TODAY)
    assert b.premiere == date(2027, 1, 11) and b.aired == 0 and b.finale is None


def test_duration_text():
    assert [plan.duration_text(m) for m in (0, 45, 60, 336)] == ["0 m", "45 m", "1 h", "5 h 36 m"]


# ---------------------------------------------------------------- 🍿 movies
@pytest.mark.parametrize("kw, text, tone", [
    (dict(watched=True), "Watched", "done"),
    (dict(streaming=("Netflix", "Max")), "Streaming on Netflix, Max", "good"),
    (dict(releases={"digital": (date(2026, 12, 1), "")}), "Out on digital since Dec 1", "good"),
    (dict(releases={"digital": (date(2027, 1, 6), "")}), "Digital Jan 6, 2027 · in 15 days", "wait"),
    (dict(cinema=date(2026, 12, 19)), "In cinemas since Dec 19 · no digital date yet", "info"),
    (dict(cinema=date(2026, 12, 23)), "In cinemas Dec 23 · tomorrow", "wait"),
    (dict(), "No release date yet", "muted"),
])
def test_movie_status(kw, text, tone):
    args = dict(watched=False, cinema=None, streaming=(), releases={}, minutes=150)
    args.update(kw)
    m = plan.movie_status("movie-1", "Dune", 1, args["watched"], args["cinema"], args["streaming"],
                          args["releases"], args["minutes"], TODAY)
    assert (m.text.replace(", 2026", ""), m.tone) == (text, tone)


# ---------------------------------------------------------------- ⏰ catch up
def test_catch_up_before_premiere():
    eps = [_ep(1, i, f"2026-0{i}-01") for i in range(1, 5)] + [_ep(2, 1, "2027-01-20")]
    c = plan.catch_up("tv-1", "X", 1, eps, _cal("2026-01-01"), False, TODAY)
    assert (c.new_season, c.behind, c.minutes, c.premiere) == (2, 3, 120, date(2027, 1, 21))
    assert c.days_left(TODAY) == 30 and c.per_week(TODAY) == 1


def test_no_catch_up_when_caught_up_far_off_or_never_started():
    eps = [_ep(1, 1, "2026-01-01"), _ep(2, 1, "2027-01-20")]
    assert plan.catch_up("tv-1", "X", 1, eps, _cal("2026-01-01"), False, TODAY) is None   # caught up
    assert plan.catch_up("tv-1", "X", 1, eps, "", False, TODAY) is None                   # never ticked
    far = [_ep(1, 1, "2026-01-01"), _ep(1, 2, "2026-01-08"), _ep(2, 1, "2027-06-01")]
    assert plan.catch_up("tv-1", "X", 1, far, _cal("2026-01-01"), False, TODAY) is None


def test_catch_up_candidates():
    frame = pd.DataFrame([
        {"Name": "Soon", "Type": "tv", "Start date": "10/01/2027", "Watched": "01/01/2026"},
        {"Name": "Never ticked", "Type": "tv", "Start date": "10/01/2027", "Watched": ""},
        {"Name": "Far", "Type": "tv", "Start date": "10/06/2027", "Watched": "01/01/2026"},
        {"Name": "Movie", "Type": "movie", "Start date": "10/01/2027", "Watched": "x"},
    ])
    assert [r["Name"] for r in plan.catch_up_candidates(frame, TODAY)] == ["Soon"]


# ---------------------------------------------------------------- 🍿 panel
def test_add_options_and_layout():
    from tv_calendar.callbacks import watch_panels as wp
    from tv_calendar.ui.layout import build_layout
    rows = {"tv-1": {"Name": "B show", "Type": "tv"}, "movie-2": {"Name": "A film", "Type": "movie"},
            "game-3": {"Name": "Game", "Type": "game"}, "tv-4": {"Name": "Planned", "Type": "tv"}}
    opts = wp.add_options(rows, {"tv-4"})
    assert [o["label"] for o in opts] == ["🎬 A film · need to watch · 📅 on your calendar",
                                          "📺 B show · stack to binge · 📅 on your calendar"]

    def ids(c, out):
        if getattr(c, "id", None):
            out.add(c.id if isinstance(c.id, str) else str(c.id))
        kids = getattr(c, "children", None)
        for k in kids if isinstance(kids, (list, tuple)) else [kids]:
            if hasattr(k, "to_plotly_json"):
                ids(k, out)
        return out
    found = ids(build_layout(calendar_grid=[]), set())
    assert {"toggle-updates", "collapse-updates", "updates-feed", "updates-seen",
            "toggle-planner", "collapse-planner", "planner-add", "planner-list", "planner-version"} <= found


def test_planner_body_renders_everything():
    from tv_calendar.ui import watch_panels as view
    b = plan.BingeStatus("tv-1", "Blue Box", 1, 2, 12, 11, 10, 1, 2, 48, False, date(2026, 12, 27),
                         date(2026, 12, 27), None)
    m = plan.MovieStatus("movie-2", "Dune", 2, False, "In cinemas since Dec 19", "info", 166)
    c = plan.CatchUp("tv-3", "Invincible", 3, 5, date(2027, 2, 18), 3, 120)
    text = str(view.planner_body([b], [m], [c], [{"Show ID": "tv-9", "Name": "Gone"}], TODAY))
    for want in ("Blue Box", "Finale Sun, Dec 27 · in 5 days", "11/12 aired", "Dune", "2 h 46 m",
                 "Catch up before it returns", "about 1 a week", "Gone (no longer in your list)",
                 "planner-remove"):
        assert want in text, want
