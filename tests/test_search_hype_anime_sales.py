"""🔎 calendar search + season jump, 🔥 hype meter, 🌸 anime season chart, 🏷️ Steam sales."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pandas as pd
import pytest

from tv_calendar.domain import calendar_search as cs
from tv_calendar.ui import hype

TODAY = date(2026, 12, 20)


# ================================================================== hype
class TestHype:
    @pytest.mark.parametrize("value,source,expected", [
        (2, "tmdb", 0), (200, "tmdb", 100), (5000, "tmdb", 100), (20, "tmdb", 50),
        (2000, "anilist", 0), (80000, "anilist", 100),
    ])
    def test_scale_ends(self, value, source, expected):
        assert hype.hype_score(value, source) == expected

    def test_real_titles_land_in_sensible_tiers(self):
        assert hype.tier(hype.hype_score(104.3, "tmdb"))[0] == "Huge hype"        # Avengers: Secret Wars
        assert hype.tier(hype.hype_score(24.9, "tmdb"))[0] == "Buzzing"           # LOTR: Hunt for Gollum
        assert hype.tier(hype.hype_score(50506, "anilist"))[0] == "Huge hype"     # season's top sequel
        assert hype.tier(hype.hype_score(3435, "anilist"))[0] == "Quiet"

    @pytest.mark.parametrize("value", [None, 0, "", "x", float("nan")])
    def test_no_figure_no_meter(self, value):
        assert hype.hype_score(value) is None and hype.hype_meter(value) is None

    def test_meter_says_why(self):
        meter = hype.hype_meter(104.3)
        assert "Hype 86/100" in meter.title and "TMDB popularity: 104.3" in meter.title


# ================================================================== anime chart
ANILIST_REC = {
    "title": "Mashle", "title_english": "MASHLE: MAGIC AND MUSCLES", "episodes": 12, "score": 8.1,
    "images": {"jpg": {"image_url": "https://a/s.jpg"}}, "poster_large": "https://a/l.jpg",
    "studios": [{"name": "A-1 Pictures"}], "synopsis": "Muscles.", "url": "https://anilist.co/anime/1",
    "broadcast": {"string": "10 Jan 2027"}, "popularity": 50506, "format": "TV", "mal_id": 58934,
    "genres": ["Action", "Comedy", "Fantasy", "Extra"], "start_date": "2027-01-10",
    "airing_at": 1799506800, "next_episode": 2,
}


class TestAnimeChart:
    def test_entry_from_anilist_record(self):
        from tv_calendar.ui.anime_chart import entry_from_record
        e = entry_from_record(ANILIST_REC)
        assert e.title == "MASHLE: MAGIC AND MUSCLES" and e.alt_title == "Mashle"
        assert e.poster == "https://a/l.jpg" and e.mal_id == 58934 and e.is_tv
        assert e.start == date(2027, 1, 10) and e.genres == ["Action", "Comedy", "Fantasy"]
        assert e.hype > 80 and e.airing is not None

    def test_premiere_day_is_the_local_one(self):
        from tv_calendar.ui.anime_chart import entry_from_record
        e = entry_from_record(dict(ANILIST_REC, next_episode=1))      # JST Jan 10 00:00
        assert e.start == datetime.fromtimestamp(1799506800).date()
        assert e.start.strftime("%A") == e.airing.strftime("%A")       # "Starts Sat … · Saturdays"

    def test_fallback_records_still_render(self):
        from tv_calendar.ui.anime_chart import entry_from_record
        e = entry_from_record({"title": "Jikan Show", "images": {"jpg": {"image_url": "x"}},
                               "studios": [{"name": "MAPPA"}], "broadcast": {"string": "Sundays"}})
        assert e.title == "Jikan Show" and e.popularity is None and e.hype == 0

    def test_sort_and_filter(self):
        from tv_calendar.ui.anime_chart import entry_from_record, select
        recs = [dict(ANILIST_REC, title_english="Big", popularity=50000, start_date="2027-01-20", score=7.0),
                dict(ANILIST_REC, title_english="Early", popularity=4000, start_date="2027-01-03", score=8.9),
                dict(ANILIST_REC, title_english="Film", popularity=9000, format="MOVIE")]
        entries = [entry_from_record(r) for r in recs]
        assert [e.title for e in select(entries, "hype", "all")] == ["Big", "Film", "Early"]
        assert [e.title for e in select(entries, "date", "tv")] == ["Early", "Big"]
        assert [e.title for e in select(entries, "score", "tv")] == ["Early", "Big"]
        assert [e.title for e in select(entries, "hype", "other")] == ["Film"]

    def test_card_has_plus_or_tick(self):
        from tv_calendar.domain.watchlist import WatchlistIndex
        from tv_calendar.ui.anime_chart import build_chart
        empty = json.dumps(build_chart([ANILIST_REC], "hype", "all", WatchlistIndex(None)).to_plotly_json(),
                           default=str)
        assert "anime|58934|MASHLE: MAGIC AND MUSCLES" in empty and "Huge hype" in empty
        frame = pd.DataFrame([{"Name": "MASHLE: MAGIC AND MUSCLES", "Type": "tv", "TMDB ID": 1}])
        tracked = json.dumps(build_chart([ANILIST_REC], "hype", "all", WatchlistIndex(frame)).to_plotly_json(),
                             default=str)
        assert "add-show-button" not in tracked and "tvc-anime-card--tracked" in tracked


# ================================================================== calendar search
FRAME = pd.DataFrame([
    {"Name": "Daredevil: Born Again", "Type": "tv", "TMDB ID": 202555, "Start date": "25/03/2026",
     "Anime": "not anime", "ShiftOffset": 0},
    {"Name": "Born to Fly", "Type": "movie", "TMDB ID": 9, "Start date": "01/02/2027"},
    {"Name": "Frieren", "Type": "tv", "TMDB ID": 209867, "Start date": "16/01/2026", "Anime": "anime",
     "ShiftOffset": -1},
    {"Name": "Ember Road", "Type": "game", "Start date": "24/02/2027"},
])
SEASONS = (cs.Season(1, date(2025, 3, 4), 9), cs.Season(2, date(2026, 3, 24), 8))


class TestCalendarSearch:
    def test_matches_and_ranks(self):
        names = [m.name for m in cs.search(FRAME, "born", TODAY)]
        assert names == ["Born to Fly", "Daredevil: Born Again"]          # starts-with first
        assert cs.search(FRAME, "", TODAY) == [] and cs.search(FRAME, "zzz", TODAY) == []

    def test_shift_follows_the_calendar(self):
        by = {m.name: m for m in cs.search(FRAME, "r", TODAY, limit=10)}
        assert by["Daredevil: Born Again"].shift == 1          # live action: +1 day
        assert by["Frieren"].shift == -1 and by["Frieren"].kind == "anime"
        assert by["Ember Road"].kind == "game" and by["Ember Road"].shift == 0

    def test_current_season_is_the_one_on_the_calendar(self):
        assert cs.current_season(SEASONS, date(2026, 3, 25), 1) == 2
        assert cs.current_season(SEASONS, date(2025, 3, 5), 1) == 1

    def test_focus_jumps_to_the_season_month(self):
        m = cs.search(FRAME, "daredevil", TODAY)[0]
        m.seasons, m.current_season = list(SEASONS), 2
        f1 = cs.make_focus(m, 1)
        assert f1["month"] == "2025-03" and f1["season"] == 1 and not f1["is_current"]
        title = cs.make_focus(m, None)
        assert title["month"] == "2026-03" and title["is_current"]
        assert f1["seasons"] == [[1, "2025-03-04"], [2, "2026-03-24"]]

    def test_past_season_replaces_the_current_one(self):
        m = cs.search(FRAME, "daredevil", TODAY)[0]
        m.seasons, m.current_season = list(SEASONS), 2
        days = {"Tuesday": {"Daredevil: Born Again": pd.DataFrame([{"Air Date": "25/03/2026"}])},
                "Wednesday": {"Other": pd.DataFrame()}}
        fake = lambda tid, s: [{"Episode": 1, "Title": "Heaven's Half Hour", "Air Date": "2025-03-04",
                                "Season": s}, {"Episode": 2, "Title": "Optics", "Air Date": "2025-03-11",
                                               "Season": s}]
        assert cs.inject_focus_season(days, cs.make_focus(m, 1), fetch=fake)
        df = days["Wednesday"]["Daredevil: Born Again"]               # +1 day shift: Tue -> Wed
        assert list(df["Air Date"]) == ["05/03/2025", "12/03/2025"]
        assert "Daredevil: Born Again" not in days["Tuesday"] and "Other" in days["Wednesday"]
        assert not cs.inject_focus_season(days, cs.make_focus(m, 2), fetch=fake)   # current: no swap

    def test_grid_glows_the_focus_and_dims_the_rest(self):
        from tv_calendar.ui.calendar_view import create_calendar_grid
        day = date(2026, 12, 21)
        schedule = {"Monday": {day: [
            {"name": "Frieren", "show_id": "a", "link": "#", "media_type": "tv", "episode_label": "S02E01"},
            {"name": "🎮 Ember Road", "show_id": "b", "link": "#", "media_type": "game", "is_game": True}]}}
        blob = json.dumps([r.to_plotly_json() for r in create_calendar_grid(schedule, 31, 2026, 12,
                                                                            focus_name="Ember Road")], default=str)
        assert "tvc-ev--game tvc-ev--focus" in blob and "tvc-ev--dim" in blob
        plain = json.dumps([r.to_plotly_json() for r in create_calendar_grid(schedule, 31, 2026, 12)], default=str)
        assert "tvc-ev--dim" not in plain and "tvc-ev--focus" not in plain

    def test_banner_steps_between_seasons(self):
        from tv_calendar.callbacks.calendar_search import banner
        focus = {"name": "Daredevil: Born Again", "season": 1, "current_season": 2,
                 "seasons": [[1, "2025-03-04"], [2, "2026-03-24"], [3, None]]}
        blob = json.dumps(banner(focus).to_plotly_json(), default=str)
        assert "season|2|Daredevil: Born Again" in blob and "S1" in blob
        assert banner(None) is None

    def test_wiring(self):
        import dash
        from tv_calendar.callbacks import calendar_cb, calendar_search
        app = dash.Dash(__name__)
        calendar_search.register(app)
        calendar_cb.register(app)
        keys = " ".join(app.callback_map)
        assert "calendar-focus.data" in keys and "calendar-search-results.children" in keys
        cal = next(v for k, v in app.callback_map.items() if "month-title" in k)
        assert {"id": "calendar-focus", "property": "data"} in cal["inputs"]
        assert {"id": "today-btn", "property": "n_clicks"} in cal["inputs"]
        pick = next(v for k, v in app.callback_map.items() if k.startswith("..calendar-focus.data"))
        assert {"id": "today-btn", "property": "n_clicks"} in pick["inputs"]


# ================================================================== Steam sales
def _ts(d):
    return int(datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc).timestamp())


def priced(appid=1, pct=70, price=7470, original=24900, end=date(2027, 1, 5), name="Cyberpunk 2077"):
    from tv_calendar.api.steam_wishlist import WishlistGame
    return WishlistGame(appid, name, "released", _ts(date(2020, 12, 10)), price_cents=price,
                        original_cents=original, discount_pct=pct, price_text=f"₪{price / 100:.2f}",
                        original_text=f"₪{original / 100:.2f}", sale_end_ts=_ts(end) if end else None)


class TestSteamSales:
    def test_parse_price(self):
        from tv_calendar.api.steam_wishlist import parse_store_item
        g = parse_store_item({"appid": 1091500, "name": "Cyberpunk 2077", "release": {
            "steam_release_date": _ts(date(2020, 12, 10))}, "best_purchase_option": {
            "final_price_in_cents": "7470", "original_price_in_cents": "24900", "discount_pct": 70,
            "formatted_final_price": "₪74.70", "formatted_original_price": "₪249.00",
            "active_discounts": [{"discount_end_date": _ts(date(2027, 1, 5))}]}})
        assert g.on_sale and g.price_cents == 7470 and g.discount_pct == 70
        assert g.price_text == "₪74.70" and g.sale_end == date(2027, 1, 5)
        unpriced = parse_store_item({"appid": 2, "name": "Soon", "release": {"is_coming_soon": True}})
        assert unpriced.price_cents is None and not unpriced.on_sale

    def test_sale_watch(self, tmp_path):
        from tv_calendar.domain.season_watch import STEAM_SALE, SeasonWatchStore
        store = SeasonWatchStore(tmp_path / "w.json")
        assert store.observe_price(priced(pct=0, price=24900), TODAY) is None        # baseline
        ev = store.observe_price(priced(), TODAY)
        assert ev.kind == STEAM_SALE and ev.headline() == "On sale"
        assert ev.when_text() == "−70% · ₪74.70 (was ₪249.00) · lowest price seen · until Jan 5"
        assert store.observe_price(priced(), TODAY) is None                          # same sale
        store.observe_price(priced(pct=0, price=24900), TODAY)
        ev = store.observe_price(priced(pct=50, price=12450), TODAY)                  # not the lowest
        assert "lowest" not in ev.when_text()
        assert store.lowest_prices() == {1: 7470}
        assert len(store.recent(TODAY)) == 1                                          # newest sale wins

    def test_unpriced_games_are_ignored(self, tmp_path):
        from tv_calendar.api.steam_wishlist import WishlistGame
        from tv_calendar.domain.season_watch import SeasonWatchStore
        store = SeasonWatchStore(tmp_path / "w.json")
        assert store.observe_price(WishlistGame(5, "TBA game", "tba"), TODAY) is None
        assert store.known == {}

    def test_toast_and_key(self, tmp_path):
        from tv_calendar.domain.season_watch import SeasonWatchStore
        from tv_calendar.ui import season_toast
        store = SeasonWatchStore(tmp_path / "w.json")
        store.observe_price(priced(pct=0, price=24900), TODAY)
        ev = store.observe_price(priced(), TODAY)
        assert season_toast.header_text([ev]) == "🏷️  Cyberpunk 2077: On sale"
        assert "Prices from the Steam store." in json.dumps(season_toast.build_body([ev]).to_plotly_json(),
                                                           default=str)
        assert "₪74.70" in season_toast.event_key(ev)

    def test_prices_watched_even_with_auto_add_off(self, tmp_path):
        from tv_calendar.domain import steam_link
        from tv_calendar.domain.season_watch import load_store
        data = tmp_path / "tv_shows.yaml"
        steam_link.save_link(data, {"steamid": "765", "sync": False})

        class Repo:
            def update_shows(self, change):
                raise AssertionError("auto-add is off: the calendar must not be touched")

        steam_link.sync_now(data, Repo(), TODAY, games=[priced(pct=0, price=24900)])
        result = steam_link.sync_now(data, Repo(), TODAY, games=[priced()])
        assert [e.kind for e in result.events] == ["steam_sale"]
        assert "steam-1" not in load_store(data).known              # no release-date watch

    def test_cards_show_price_and_filter(self):
        from tv_calendar.ui import steam_wishlist as view
        sale, full = priced(), priced(appid=2, pct=0, price=5595, original=5595, name="Stardew Valley")
        assert [g.name for g in view.select_games([sale, full], False, sale_only=True)] == ["Cyberpunk 2077"]
        blob = json.dumps(view.build_wishlist_cards([sale, full], "765", True, set(), set(), today=TODAY,
                                                    lows={1: 7470}).to_plotly_json(), default=str,
                          ensure_ascii=False)
        assert "−70% " in blob and "₪249.00" in blob and "Lowest seen" in blob and "₪55.95" in blob
        assert "1 on sale" in blob
