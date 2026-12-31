"""🌸 Anime chart (🔜 Coming up, sequels, trailers) and ⏱ how long to beat — offline."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pytest

from tv_calendar.ui import anime_chart as chart

TODAY = date(2026, 12, 23)          # a Wednesday


class _Watch:
    def __init__(self, *names):
        self.names = {n.lower() for n in names}

    def find(self, name):
        return object() if name and name.lower() in self.names else None


def _rec(title, start: date | None, pop=100, url=None, fmt="TV", prequels=(), trailer="", **extra):
    return {"title": title, "title_english": title, "url": url or f"https://anilist.co/{title}",
            "start_date": start.isoformat() if start else "", "popularity": pop, "format": fmt,
            "prequels": list(prequels), "trailer": trailer, **extra}


# ---------------------------------------------------------------------------
# 🌸 Anime chart
# ---------------------------------------------------------------------------
def test_prequels_from_anilist_relations():
    from tv_calendar.api.anime_seasons import _prequels
    item = {"relations": {"edges": [
        {"relationType": "PREQUEL", "node": {"type": "ANIME", "title": {"romaji": "Sakamoto Days", "english": "SAKAMOTO DAYS"}}},
        {"relationType": "SEQUEL", "node": {"type": "ANIME", "title": {"romaji": "Later"}}},
        {"relationType": "PREQUEL", "node": {"type": "MANGA", "title": {"romaji": "The manga"}}},
        {"relationType": "PARENT", "node": {"type": "ANIME", "title": {"romaji": "Main show"}}},
    ]}}
    assert _prequels(item) == ["SAKAMOTO DAYS", "Sakamoto Days", "Main show"]
    assert _prequels({}) == []


def test_countdown_and_week_labels():
    soon = chart.entry_from_record(_rec("A", TODAY + timedelta(days=12)))
    assert chart.countdown(soon, TODAY) == "🔜 Premieres in 12 days"
    assert chart.countdown(chart.entry_from_record(_rec("B", TODAY + timedelta(days=1))), TODAY) == "🔜 Premieres tomorrow"
    airing = chart.entry_from_record(_rec("C", TODAY - timedelta(days=30), next_episode=5,
                                          airing_at=int(datetime(2026, 12, 25, 16, 0).timestamp())))
    assert chart.countdown(airing, TODAY) == "▶ Ep 5 in 2 days"
    assert chart.countdown(chart.entry_from_record(_rec("D", TODAY - timedelta(days=30))), TODAY) is None
    assert chart.week_label(TODAY - timedelta(days=2), TODAY) == "🆕 Just started"
    assert chart.week_label(TODAY, TODAY) == "📍 Today"
    assert chart.week_label(date(2026, 12, 26), TODAY) == "This week"        # Sat, same Sun-Sat week
    assert chart.week_label(date(2026, 12, 27), TODAY) == "Next week"        # Sun
    assert chart.week_label(date(2027, 1, 5), TODAY) == "Jan 3 – Jan 9"


def test_coming_up_window_dedupe_and_order():
    recs = [
        _rec("Old", TODAY - timedelta(days=20)),
        _rec("Just", TODAY - timedelta(days=3)),
        _rec("Big", TODAY + timedelta(days=10), pop=900),
        _rec("Small", TODAY + timedelta(days=10), pop=10),
        _rec("Soon", TODAY + timedelta(days=2)),
        _rec("Far", TODAY + timedelta(days=90)),
        _rec("Film", TODAY + timedelta(days=4), fmt="MOVIE"),
        _rec("Big", TODAY + timedelta(days=10), pop=900),          # listed in two seasons
        _rec("TBA", None),
    ]
    assert [e.title for e in chart.coming_up(recs, "tv", TODAY)] == ["Just", "Soon", "Big", "Small"]
    assert "Film" in [e.title for e in chart.coming_up(recs, "all", TODAY)]


def test_coming_up_view_groups_and_highlights_your_sequels():
    recs = [_rec("Sakamoto Days Season 2", date(2027, 1, 18), prequels=["SAKAMOTO DAYS"], trailer="abc123"),
            _rec("New Thing", TODAY + timedelta(days=2))]
    out = json.dumps(chart.build_coming_up(recs, "tv", _Watch("sakamoto days"), TODAY, sort="date").to_plotly_json(), default=str, ensure_ascii=False)
    assert "🔜 2 premieres in the next 60 days" in out and "🔗 1 sequel to shows you watch" in out
    assert "This week" in out and "Jan 17 – Jan 23" in out
    assert "🔗 New season of SAKAMOTO DAYS · you watch it" in out and "tvc-anime-card--yours" in out
    assert "youtube.com/watch?v=abc123" in out and "▶ Trailer" in out
    plain = json.dumps(chart.build_coming_up(recs, "tv", _Watch(), TODAY).to_plotly_json(), default=str, ensure_ascii=False)
    assert "you watch it" not in plain and "🔗 Sequel" in plain
    empty = json.dumps(chart.build_coming_up([], "tv", _Watch(), TODAY).to_plotly_json(), default=str, ensure_ascii=False)
    assert "No premieres" in empty


def test_sequels_match_your_shows_by_franchise_name():
    import pandas as pd
    from tv_calendar.domain.watchlist import WatchlistIndex
    w = WatchlistIndex(pd.DataFrame([{"Name": "SAKAMOTO DAYS", "Type": "tv"}, {"Name": "The Fable", "Type": "tv"},
                                     {"Name": "K", "Type": "tv"}]))
    assert w.find_series("Sakamoto Days Season 2").name == "SAKAMOTO DAYS"
    assert w.find_series("SAKAMOTO DAYS Part 2").name == "SAKAMOTO DAYS"
    assert w.find_series("The Fable: The Second Contact").name == "The Fable"
    assert w.find_series("Sakamotoo") is None and w.find_series("K On!") is None      # short names: exact only
    e = chart.entry_from_record(_rec("SAKAMOTO DAYS Season 2", TODAY, prequels=["SAKAMOTO DAYS Part 2"]))
    assert chart.tracked_prequel(e, w) == "SAKAMOTO DAYS"
    alone = chart.entry_from_record(_rec("Sakamoto Days Season 2", TODAY))            # no prequel: not a sequel
    assert chart.tracked_prequel(alone, w) is None


# ---------------------------------------------------------------------------
# ⏱ How long to beat
# ---------------------------------------------------------------------------
@pytest.fixture
def ttb(tmp_path, monkeypatch):
    from tv_calendar.sync import time_to_beat as t
    monkeypatch.setattr(t.config, "DATA_FILE", str(tmp_path / "shows.yaml"))
    monkeypatch.setattr(t.config, "TIME_TO_BEAT", True)
    monkeypatch.setattr(t.time, "sleep", lambda s: None)
    t.reset_for_tests()
    yield t
    t.reset_for_tests()


class FakeIGDB:
    def __init__(self):
        self.calls = []

    def igdb_ids_for_steam(self, appids):
        self.calls.append(("steam", tuple(appids)))
        return {a: {"1245620": 119133, "227300": 3070}[a] for a in appids if a in ("1245620", "227300")}

    def igdb_id_for_name(self, name):
        self.calls.append(("name", name))
        return {"hades": 113112}.get(name)

    def time_to_beat(self, ids):
        self.calls.append(("ttb", tuple(sorted(ids))))
        data = {119133: (156960, 414000, 623880, 29), 113112: (139240, 246840, 542700, 14), 3070: (0, 0, 0, 0)}
        return {i: data[i] for i in ids if i in data}


def test_hours_and_keys(ttb):
    assert ttb.hours(156960) == "44 h" and ttb.hours(16200) == "4.5 h" and ttb.hours(14400) == "4 h"
    assert ttb.hours(1800) == "30 m" and ttb.hours(0) == "?"
    assert ttb.key(steam="123") == "steam:123" and ttb.key(igdb=7) == "igdb:7"
    assert ttb.key(name="🎮 Elden Ring: Nightreign!") == "name:elden ring nightreign"
    assert ttb.key(name="") is None
    assert ttb.TTB.from_list([216, 1152, 1800, 1]) is None                 # one player: too noisy
    assert ttb.TTB.from_list([7200, 0, 0, 2]).main == 7200
    assert ttb.TTB.from_list([0, 0, 0, 9]) is None


def test_resolve_ensure_and_get(ttb):
    api = FakeIGDB()
    assert ttb.get(steam="1245620") is None                     # cache only: queued, nothing fetched
    assert "steam:1245620" in ttb._state.queue and api.calls == []
    ttb.ensure(steam=["1245620", "227300", "999"], names=["Hades", "Nope"], igdb=[119133], api=api)
    t = ttb.get(steam="1245620")
    assert (t.main, t.extras, t.full, t.players) == (156960, 414000, 623880, 29)
    assert ttb.get(name="Hades").main == 139240 and ttb.get(igdb=119133).full == 623880
    assert ttb.get(steam="227300") is None and ttb.get(steam="999") is None     # IGDB has no times / no game
    assert not ttb._state.queue
    saved = json.loads(ttb.store_path().read_text(encoding="utf-8"))["entries"]
    assert saved["steam:999"]["ttb"] is None and saved["steam:1245620"]["igdb"] == 119133
    # Fresh entries aren't asked again; old ones are.
    api.calls.clear()
    ttb.ensure(steam=["1245620", "999"], api=api)
    assert api.calls == []
    old = (datetime.now() - timedelta(days=ttb.MISS_DAYS + 1)).isoformat()
    ttb._state.entries["steam:999"]["at"] = old
    ttb.ensure(steam=["1245620", "999"], api=api)
    assert api.calls[0] == ("steam", ("999",))
    v = ttb.version()
    ttb.reset_for_tests()                                       # reloads from disk
    assert ttb.get(steam="1245620").main == 156960 and ttb.version() == 0 < v


def test_switched_off_does_nothing(ttb, monkeypatch):
    monkeypatch.setattr(ttb.config, "TIME_TO_BEAT", False)
    api = FakeIGDB()
    ttb.ensure(steam=["1245620"], api=api)
    assert api.calls == [] and ttb.get(steam="1245620") is None


def test_badges(ttb):
    from tv_calendar.ui.game_rating import ttb_badge
    t = ttb.TTB(156960, 414000, 623880, 29)
    short = json.dumps(ttb_badge(t).to_plotly_json(), default=str, ensure_ascii=False)
    assert "44 h" in short and "115 h" not in short.split("title")[0]
    assert "Main story ≈ 44 h" in short and "Completionist ≈ 173 h" in short and "29 players" in short
    full = json.dumps(ttb_badge(t, full=True).to_plotly_json(), default=str, ensure_ascii=False)
    assert all(x in full for x in ("Main ", "44 h", "Extras ", "115 h", "100% ", "173 h"))
    assert ttb_badge(None) is None


def test_deals_wishlist_and_calendar_show_it(ttb):
    from dataclasses import replace
    from tv_calendar.api import game_deals as api
    from tv_calendar.ui import deals_panel
    from tv_calendar.ui.calendar_view import _ttb_chip
    ttb.ensure(steam=["1245620"], names=["Hades"], api=FakeIGDB())
    d = api.Deal("App_1245620", "Elden Ring", "u", 80, "$12", "$60", rank=3)
    assert "44 h" in str(deals_panel.deal_row(d))
    assert "⏱" not in str(deals_panel.deal_row(replace(d, key="App_5")))
    epic = api.FreeGame("epic", "e1", "Hades", "https://store.epicgames.com/p/hades")
    steam = api.FreeGame("steam", "s1", "Elden Ring", "https://store.steampowered.com/app/1245620/ELDEN_RING/")
    assert epic.ttb_key == {"name": "Hades"} and steam.ttb_key == {"steam": "1245620"}
    assert "39 h" in str(deals_panel.free_row(epic, False, datetime.now()))
    assert "⏱" not in str(deals_panel.free_row(replace(steam, kind="dlc"), False, datetime.now()))
    assert "44 h" in str(_ttb_chip({"ttb": ttb.get(name="Hades") and ttb.get(steam="1245620")}))
    assert _ttb_chip({"ttb": None}) is None


def test_deals_check_warms_the_cache(ttb, monkeypatch):
    from tv_calendar.api import game_deals as api
    from tv_calendar.sync import game_deals as s
    seen = {}
    monkeypatch.setattr(ttb, "ensure", lambda **kw: seen.update(kw))
    s._warm_time_to_beat([api.FreeGame("epic", "e", "Hades", "u"),
                          api.FreeGame("steam", "s", "X", "https://store.steampowered.com/app/77/x"),
                          api.FreeGame("steam", "d", "DLC", "https://store.steampowered.com/app/78/d", kind="dlc")],
                         [api.Deal("App_1", "A", "u", 80, "", ""), api.Deal("Sub_2", "B", "u", 80, "", "")])
    assert seen["steam"] == ["1", "77"] and seen["names"] == ["Hades"]


def test_wishlist_card_shows_full_times_for_released_games(ttb):
    from dataclasses import fields
    from tv_calendar.api.steam_wishlist import WishlistGame
    from tv_calendar.ui import steam_wishlist as view
    ttb.ensure(steam=["1245620"], api=FakeIGDB())
    names = {f.name for f in fields(WishlistGame)}
    base = dict(appid=1245620, name="Elden Ring")
    extra = {"precision": "released"} if "precision" in names else {}
    game = WishlistGame(**{k: v for k, v in {**base, **extra}.items() if k in names})
    if not (game.is_released or game.early_access):
        pytest.skip("couldn't build a released wishlist game")
    out = str(view._card(game, TODAY, False))
    assert "Extras" in out and "115 h" in out
