"""🎮 Steam wishlist: parsing, calendar sync, link file, ➕ entry, callback wiring."""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from tv_calendar.api import steam_wishlist as steam
from tv_calendar.api.steam_wishlist import WishlistGame, parse_store_item
from tv_calendar.domain import steam_link

TODAY = date(2026, 12, 20)


def ts(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc).timestamp())


def game(appid, name, precision="full", when=date(2027, 2, 24), **kw):
    return WishlistGame(appid=appid, name=name, precision=precision,
                        release_ts=ts(when) if when else None, **kw)


# ------------------------------------------------------------------ parsing
class TestParse:
    def test_exact_date(self):
        g = parse_store_item({"appid": 1, "name": "Fable", "release": {
            "is_coming_soon": True, "coming_soon_display": "date_full",
            "steam_release_date": ts(date(2027, 2, 24))}})
        assert g.precision == "full" and g.exact_date == date(2027, 2, 24)
        assert g.label == "Feb 24, 2027"
        assert g.store_url == "https://store.steampowered.com/app/1/"

    @pytest.mark.parametrize("display,label", [
        ("date_month", "February 2027"), ("date_quarter", "Q1 2027"), ("date_year", "2027")])
    def test_rough_dates_never_reach_the_calendar(self, display, label):
        g = parse_store_item({"appid": 2, "name": "X", "release": {
            "is_coming_soon": True, "coming_soon_display": display,
            "steam_release_date": ts(date(2027, 2, 1))}})
        assert g.exact_date is None and g.label == label

    def test_tba_uses_steams_wording(self):
        g = parse_store_item({"appid": 3, "name": "W4", "release": {
            "is_coming_soon": True, "coming_soon_display": "text_tba",
            "custom_release_date_message": "When it's ready"}})
        assert g.precision == "tba" and g.label == "When it's ready"

    def test_released_and_header_art(self):
        g = parse_store_item({"appid": 4, "name": "Old", "release": {
            "steam_release_date": ts(date(2020, 5, 1))},
            "assets": {"asset_url_format": "steam/apps/4/${FILENAME}?t=1", "header": "header.jpg"}})
        assert g.is_released and g.label.startswith("Out since")
        assert g.header_url.endswith("steam/apps/4/header.jpg?t=1")

    def test_missing_name_is_skipped(self):
        assert parse_store_item({"appid": 5}) is None

    @pytest.mark.parametrize("text,target", [
        ("https://steamcommunity.com/profiles/76561197960287930/", ("profiles", "76561197960287930")),
        ("76561197960287930", ("profiles", "76561197960287930")),
        ("https://steamcommunity.com/id/gabelogannewell", ("id", "gabelogannewell")),
        ("gabelogannewell", ("id", "gabelogannewell")),
    ])
    def test_profile_target(self, text, target):
        assert steam._profile_target(text) == target

    def test_bad_profile_text(self):
        with pytest.raises(steam.SteamProfileError):
            steam._profile_target("not a profile!!")


# ------------------------------------------------------------------ sync
class TestApplySync:
    def test_adds_only_exact_future_dates(self):
        records = []
        games = [game(1, "Fable"), game(2, "Rough", "quarter"), game(3, "TBA", "tba", None),
                 game(4, "Long out", "full", date(2026, 1, 1))]
        result = steam_link.apply_sync(records, games, TODAY)
        assert [r["Name"] for r in records] == ["Fable"]
        rec = records[0]
        assert rec["Type"] == "game" and rec["Updatable"] == "no" and rec["ShiftOffset"] == 0
        assert rec["Start date"] == rec["End date"] == "24/02/2027"
        assert rec["Day"] == "Wednesday"
        assert rec["Link"] == "https://store.steampowered.com/app/1/"
        assert result.added == [("Fable", date(2027, 2, 24))]

    def test_moves_a_synced_game_when_steam_moves_it(self):
        records = [steam_link.game_record("Fable", date(2027, 2, 24), "https://store.steampowered.com/app/1/")]
        result = steam_link.apply_sync(records, [game(1, "Fable", when=date(2027, 3, 10))], TODAY)
        assert records[0]["Start date"] == "10/03/2027" and records[0]["Day"] == "Wednesday"
        assert result.moved and not result.added

    def test_unchanged_means_no_write(self):
        records = [steam_link.game_record("Fable", date(2027, 2, 24), "https://store.steampowered.com/app/1/")]
        assert not steam_link.apply_sync(records, [game(1, "Fable")], TODAY).changed

    def test_adopts_your_own_unlinked_game_row(self):
        mine = steam_link.game_record("fable", date(2027, 1, 1), "")
        records = [mine]
        steam_link.apply_sync(records, [game(1, "Fable")], TODAY)
        assert len(records) == 1 and mine["Link"].endswith("/app/1/")
        assert mine["Start date"] == "24/02/2027"

    def test_never_touches_a_tv_show_of_the_same_name(self):
        show = {"Name": "Fable", "Type": "tv", "Link": "", "Start date": "01/01/2027"}
        records = [show]
        result = steam_link.apply_sync(records, [game(1, "Fable")], TODAY)
        assert records == [show] and not result.changed

    def test_never_deletes(self):
        records = [steam_link.game_record("Gone", date(2027, 5, 5), "https://store.steampowered.com/app/9/")]
        steam_link.apply_sync(records, [], TODAY)
        assert len(records) == 1


class FakeRepo:
    def __init__(self, records):
        self.records, self.writes = records, 0

    def update_shows(self, change):
        if change(self.records) is not False:
            self.writes += 1


class TestLinkFile:
    def test_round_trip_and_unlink(self, tmp_path):
        data = tmp_path / "tv_shows.yaml"
        assert steam_link.load_link(data) == {}
        steam_link.save_link(data, {"steamid": "765", "name": "me", "sync": True})
        assert steam_link.link_path_for(data).name == "tv_shows.steam.json"
        assert steam_link.load_link(data)["name"] == "me"
        steam_link.unlink(data)
        assert steam_link.load_link(data) == {}

    def test_corrupt_file_reads_as_unlinked(self, tmp_path):
        data = tmp_path / "tv_shows.yaml"
        steam_link.link_path_for(data).write_text("{nope", encoding="utf-8")
        assert steam_link.load_link(data) == {}

    def test_sync_now_respects_the_switch(self, tmp_path):
        data = tmp_path / "tv_shows.yaml"
        repo = FakeRepo([])
        assert not steam_link.sync_now(data, repo, TODAY, games=[game(1, "Fable")]).changed  # unlinked
        steam_link.save_link(data, {"steamid": "765", "sync": False})
        assert not steam_link.sync_now(data, repo, TODAY, games=[game(1, "Fable")]).changed
        steam_link.save_link(data, {"steamid": "765", "sync": True})
        assert steam_link.sync_now(data, repo, TODAY, games=[game(1, "Fable")]).added
        assert repo.writes == 1
        steam_link.sync_now(data, repo, TODAY, games=[game(1, "Fable")])
        assert repo.writes == 1                          # nothing changed -> no write


# ------------------------------------------------------------------ ➕ and UI
def test_plus_entry_for_a_steam_card(monkeypatch):
    import pandas as pd
    from tv_calendar.callbacks import search

    monkeypatch.setattr(search, "load_current_data", lambda: pd.DataFrame([
        {"Name": "Hollow Knight: Silksong", "Link": "https://store.steampowered.com/app/1030300/"}]))
    msg, _, entry = search._entry_from_plus("steam|1|Fable".replace("|1|", "|1@2027-02-24|"))
    assert msg == "" and entry["media_type"] == "game" and entry["raw_release_date"] == "2027-02-24"
    assert entry["url"] == "https://store.steampowered.com/app/1/"
    msg, _, entry = search._entry_from_plus("steam|1030300@2027-02-24|Silksong renamed")
    assert entry is None and "already" in msg


def test_cards_sort_and_badges():
    from tv_calendar.ui import steam_wishlist as view

    games = [game(3, "TBA", "tba", None), game(2, "Later", when=date(2027, 6, 1)),
             game(1, "Sooner", when=date(2027, 1, 5)), game(4, "Old", "released", date(2020, 1, 1))]
    assert [g.name for g in view.select_games(games, False)] == ["Sooner", "Later", "TBA"]
    assert view.select_games(games, True)[-1].name == "Old"
    text = str(view.build_wishlist_cards(games, "765", False, {1}, set(), today=TODAY))
    assert "1 on your calendar" in text and "steam|2@2027-06-01|Later" in text
    assert "steam|1@" not in text                       # already on the calendar: no ➕


def test_callbacks_registered():
    import dash
    from tv_calendar.callbacks import calendar_cb, steam_wishlist

    app = dash.Dash(__name__)
    steam_wishlist.register(app)
    calendar_cb.register(app)
    keys = " ".join(app.callback_map)
    assert "steam-wishlist-container.children" in keys and "steam-sync-trigger.data" in keys
    cal = next(v for k, v in app.callback_map.items() if "calendar-grid" in k or "month-title" in k)
    assert {"id": "steam-sync-trigger", "property": "data"} in cal["inputs"]



# ------------------------------------------------------------------ past-month cleanup
class TestPastGames:
    def test_steam_games_before_this_month_are_cleared(self):
        old = steam_link.game_record("Old Steam", date(2026, 11, 30), "https://store.steampowered.com/app/7/")
        this_month = steam_link.game_record("Dec Steam", date(2026, 12, 1), "https://store.steampowered.com/app/8/")
        igdb_game = steam_link.game_record("IGDB game", date(2026, 1, 1), "")
        show = {"Name": "Show", "Type": "tv", "Link": "", "Start date": "01/01/2020"}
        records = [old, this_month, igdb_game, show]
        assert steam_link.prune_past_games(records, TODAY) == ["Old Steam"]
        assert records == [this_month, igdb_game, show]

    def test_a_cleared_game_is_never_added_back(self):
        records = []
        steam_link.apply_sync(records, [game(7, "Old Steam", when=date(2026, 11, 30))], TODAY)
        assert records == []
        steam_link.apply_sync(records, [game(8, "This month", when=date(2026, 12, 2))], TODAY)
        assert [r["Name"] for r in records] == ["This month"]       # earlier this month: kept

    def test_sync_reports_the_clear(self):
        records = [steam_link.game_record("Old", date(2026, 10, 1), "https://store.steampowered.com/app/7/")]
        result = steam_link.apply_sync(records, [], TODAY)
        assert result.removed == ["Old"] and result.changed and "cleared 1 past game" in result.summary()

    def test_cleanup_at_boot_needs_no_link(self):
        repo = FakeRepo([steam_link.game_record("Old", date(2026, 10, 1), "https://store.steampowered.com/app/7/")])
        assert steam_link.cleanup_past_games(repo, TODAY) == ["Old"] and repo.records == []
        assert steam_link.cleanup_past_games(repo, TODAY) == [] and repo.writes == 1

    def test_plus_refuses_a_past_month_game(self, monkeypatch):
        import pandas as pd
        from tv_calendar.callbacks import search

        monkeypatch.setattr(search, "load_current_data", lambda: pd.DataFrame())
        msg, _, entry = search._entry_from_plus("steam|7@2020-01-01|Old")
        assert entry is None and "before this month" in msg


# ------------------------------------------------------------------ release-date watch
class TestReleaseWatch:
    @pytest.fixture
    def store(self, tmp_path):
        from tv_calendar.domain.season_watch import SeasonWatchStore
        return SeasonWatchStore(tmp_path / "w.json")

    def test_first_sighting_is_a_baseline(self, store):
        assert store.observe_steam(game(1, "A", "quarter", date(2027, 7, 1)), TODAY) is None

    def test_quarter_becomes_exact_day(self, store):
        from tv_calendar.domain.season_watch import STEAM_DATED
        store.observe_steam(game(1, "Hollow Tides", "quarter", date(2027, 7, 1)), TODAY)
        ev = store.observe_steam(game(1, "Hollow Tides", "full", date(2027, 9, 14)), TODAY)
        assert ev.kind == STEAM_DATED and ev.is_steam and ev.premiere == "2027-09-14"
        assert ev.headline() == "Release date announced"
        assert ev.when_text() == "Comes out Tue, Sep 14, 2027 (was Q3 2027)"
        assert ev.url == "https://store.steampowered.com/app/1/"
        assert store.observe_steam(game(1, "Hollow Tides", "full", date(2027, 9, 14)), TODAY) is None

    def test_moved_and_delayed(self, store):
        from tv_calendar.domain.season_watch import STEAM_DELAYED, STEAM_MOVED
        store.observe_steam(game(2, "Ember", when=date(2027, 2, 24)), TODAY)
        ev = store.observe_steam(game(2, "Ember", when=date(2027, 3, 10)), TODAY)
        assert ev.kind == STEAM_MOVED and ev.when_text().endswith("(was Feb 24, 2027)")
        ev = store.observe_steam(game(2, "Ember", "year", date(2028, 1, 1)), TODAY)
        assert ev.kind == STEAM_DELAYED and ev.when_text() == "Now 2028 (was Mar 10, 2027)"

    def test_released_games_are_not_watched(self, store):
        store.observe_steam(game(3, "Out", "quarter", date(2026, 10, 1)), TODAY)
        assert store.observe_steam(game(3, "Out", "released", date(2026, 12, 18)), TODAY) is None
        assert "steam-3" not in store.known
        assert store.observe_steam(game(4, "Old", "released", date(2020, 1, 1)), TODAY) is None
        assert "steam-4" not in store.known

    def test_rough_to_rough_is_quiet(self, store):
        store.observe_steam(game(5, "R", "quarter", date(2027, 7, 1)), TODAY)
        assert store.observe_steam(game(5, "R", "quarter", date(2027, 10, 1)), TODAY) is None

    def test_sync_now_feeds_the_watch_and_toast(self, tmp_path):
        from tv_calendar.domain.season_watch import load_store
        from tv_calendar.ui import season_toast

        data = tmp_path / "tv_shows.yaml"
        steam_link.save_link(data, {"steamid": "765", "sync": True})
        repo = FakeRepo([])
        steam_link.sync_now(data, repo, TODAY, games=[game(1, "Hollow Tides", "quarter", date(2027, 7, 1))])
        assert repo.records == []                                   # rough date: not on the calendar
        result = steam_link.sync_now(data, repo, TODAY,
                                     games=[game(1, "Hollow Tides", "full", date(2027, 9, 14))])
        assert [r["Name"] for r in repo.records] == ["Hollow Tides"] and len(result.events) == 1
        events = load_store(data).recent(TODAY)
        assert season_toast.header_text(events) == "🎮  Hollow Tides: Release date announced"
        body = str(season_toast.build_body(events))
        assert "store.steampowered.com/app/1/" in body and "was Q3 2027" in body

    def test_sync_off_means_no_watch(self, tmp_path):
        from tv_calendar.domain.season_watch import load_store
        data = tmp_path / "tv_shows.yaml"
        steam_link.save_link(data, {"steamid": "765", "sync": False})
        steam_link.sync_now(data, FakeRepo([]), TODAY, games=[game(1, "A", "quarter", date(2027, 7, 1))])
        assert load_store(data).known == {}


def test_toast_listens_to_steam_and_the_poll():
    import dash
    from tv_calendar.callbacks import notifications, steam_wishlist

    app = dash.Dash(__name__)
    notifications.register(app)
    steam_wishlist.register(app)
    toast = next(v for k, v in app.callback_map.items() if "season-toast.is_open" in k)
    ids = {i["id"] for i in toast["inputs"]}
    assert {"steam-sync-trigger", "watch-poll"} <= ids
    assert any("watch-poll" in str(v["inputs"]) and "steam-sync-trigger" in k
               for k, v in app.callback_map.items())


def test_layout_shows_the_saved_profile(tmp_path, monkeypatch):
    from tv_calendar import config
    from tv_calendar.ui import layout

    data = tmp_path / "tv_shows.yaml"
    monkeypatch.setattr(config, "DATA_FILE", str(data))
    steam_link.save_link(data, {"input": "https://steamcommunity.com/id/me/", "steamid": "765", "sync": False})
    assert layout._steam_saved_profile() == "https://steamcommunity.com/id/me/"
    assert layout._steam_option_defaults() == []
