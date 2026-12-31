"""🍿 Binge-ready, ⏰ anime drop times, 🏆 lowest prices, ⭐ ratings, 📦 backup — offline."""
from __future__ import annotations

import json
import sys
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from tv_calendar.domain import planner as plan

TODAY = date(2026, 12, 23)


def _eps(season, first: date, n, raw_season=None, start_ep=1, anime=True):
    return [{"Season": raw_season or season, "Episode": start_ep + i - 1, "Inferred Season": season,
             "Inferred Episode": i, "Air Date": (first + timedelta(days=7 * (i - 1))).isoformat(),
             "Runtime": 24} for i in range(1, n + 1)]


# ---------------------------------------------------------------------------
# 🍿 New seasons and "ready for binge"
# ---------------------------------------------------------------------------
def test_new_season_window():
    old = _eps(1, date(2025, 1, 4), 12)
    new = _eps(2, date(2026, 12, 6), 12)
    n = plan.new_season("tv-1", "Show", 1, old + new, True, TODAY)
    assert (n.season, n.started, n.aired, n.total, n.key) == (2, date(2026, 12, 6), 3, 12, "tv-1|2")
    # Still airing two months in: still asked about.
    assert plan.new_season("tv-1", "Show", 1, old + new, True, date(2027, 2, 1)).season == 2
    # Finished and older than 4 weeks: gone.
    assert plan.new_season("tv-1", "Show", 1, old + new, True, date(2027, 4, 1)) is None
    assert plan.new_season("tv-1", "Show", 1, old, True, TODAY) is None
    # Finished lately (within 4 weeks of its start): still there.
    short = _eps(2, date(2026, 12, 1), 2)
    assert plan.new_season("tv-1", "Show", 1, old + short, True, TODAY).aired == 2
    # Starting within 30 days: asked ahead; further out: not yet (the old season is over).
    soon = _eps(2, date(2027, 1, 18), 12)
    n = plan.new_season("tv-1", "Show", 1, old + soon, True, TODAY)
    assert (n.season, n.started, n.aired) == (2, date(2027, 1, 18), 0)
    assert plan.new_season("tv-1", "Show", 1, old + _eps(2, date(2027, 3, 1), 12), True, TODAY) is None
    # Non-anime shows its first day one day later (calendar = air + 1).
    assert plan.new_season("tv-1", "S", 1, new, False, TODAY).started == date(2026, 12, 7)


def test_on_disk_and_binge_ready():
    eps = _eps(2, date(2026, 10, 4), 12, raw_season=1, start_ep=26)   # split season: S2E1 = S1E26
    have = {(1, 26 + i) for i in range(12)}
    assert plan.on_disk(eps, 2, lambda s, e: (int(s), int(e)) in have) == 12
    assert plan.on_disk(eps, 2, lambda s, e: (int(s), int(e)) in set(list(have)[:5])) == 5
    b = plan.binge_status("tv-1", "Blue Box", 1, eps, "", True, TODAY)
    assert b.ready and b.binge_ready                         # tracker off: aired is enough
    assert not replace(b, on_disk=11).binge_ready            # one missing on disk
    assert replace(b, on_disk=12).binge_ready
    early = plan.binge_status("tv-1", "Blue Box", 1, eps, "", True, date(2026, 11, 1))
    assert not early.ready and not early.binge_ready


@pytest.fixture
def binge(tmp_path, monkeypatch):
    from tv_calendar.sync import binge_watch as b
    monkeypatch.setattr(b.config, "DATA_FILE", str(tmp_path / "shows.yaml"))
    b.reset_for_tests()
    yield b
    b.reset_for_tests()


def _status(name="Black Clover", ready=True, on_disk=None, left=12):
    eps = _eps(2, date(2026, 10, 3) if ready else date(2026, 12, 12), 12)
    s = plan.binge_status(f"tv-{name}", name, 73223, eps, "", True, TODAY)
    return replace(s, on_disk=on_disk)


def test_binge_announced_once_with_retry(binge):
    ready, waiting = _status(), _status("Later", ready=False)
    assert binge.check([ready, waiting], TODAY, send=lambda t: False) == []     # retried later
    sent = []
    out = binge.check([ready, waiting], TODAY, send=lambda t: sent.append(t) or True)
    assert [b.name for b in out] == ["Black Clover"]
    assert "<b>Black Clover</b> season 2 is ready for binge!" in sent[0]
    assert binge.check([ready], TODAY, send=lambda t: sent.append(t) or True) == []
    assert len(sent) == 1
    # Not yet downloaded: no announcement.
    assert binge.find_ready([_status("Disk", on_disk=10)], {}) == []
    assert [b.name for b in binge.find_ready([_status("Disk", on_disk=12)], {})] == ["Disk"]


def test_binge_news_in_updates_and_dismiss(binge):
    from tv_calendar.domain.updates_feed import collect
    binge.check([_status()], TODAY, send=lambda t: True)
    items = [i for i in collect(binge.config.DATA_FILE, TODAY, 30) if i.key.startswith("b|")]
    assert [(i.icon, i.name, i.headline) for i in items] == [("🍿", "Black Clover", "Ready for binge!")]
    assert "Season 2 · 12 episodes" in items[0].detail
    binge.dismiss("tv-9", 3)
    assert binge.dismissed() == {"tv-9|3"}


def test_planner_cards():
    from tv_calendar.ui import watch_panels as view
    ready = _status(on_disk=12)
    out = str(view.binge_card(ready, TODAY))
    assert "Black Clover season 2 is ready for binge!" in out and "✔ Done" in out
    assert "💾 12/12 on disk" in out and "tvc-wp-card--ready" in out
    partly = str(view.binge_card(_status(on_disk=9), TODAY))
    assert "All aired · 💾 9/12 downloaded" in partly and "✔ Done" not in partly
    n = plan.NewSeason("tv-5", "Dandadan", 5, 3, date(2026, 12, 6), 3, 12)
    card = str(view.new_season_card(n, TODAY))
    assert "binge-pick" in card and "tv-5|3|yes" in card and "tv-5|3|no" in card
    assert "airing since" in card
    body = str(view.planner_body([ready], [], [], [], TODAY, [n]))
    assert body.index("New anime seasons") < body.index("Stacking to binge")
    soon = str(view.new_season_card(plan.NewSeason("tv-6", "Sakamoto", 6, 2, date(2027, 1, 18), 0, 11), TODAY))
    assert "starts Mon, Jan 18, 2027 · in 26 days" in soon
    empty = str(view.planner_body([], [], [], [], TODAY, []))
    assert "New anime seasons" in empty and "🍿 Binge it or ✕ Skip" in empty   # always visible
    assert "🍿 Binge it" in card and "✕ Skip" in card


def test_pick_callback_stacks_or_dismisses(binge, monkeypatch):
    import dash
    from dash._callback_context import context_value
    from dash._utils import AttributeDict

    from tv_calendar.callbacks import watch_panels as cb
    added = []
    monkeypatch.setattr(cb.planner_repo, "add", lambda sid, name, kind, **k: added.append((sid, kind)))
    monkeypatch.setattr(cb, "_library", lambda: (None, {}))
    app = dash.Dash(__name__)
    cb.register(app)
    fn = next(v for v in app.callback_map.values()
              if any("binge-pick" in str(i.get("id")) for i in v["inputs"]))["callback"]

    def click(key, value=1):
        prop = json.dumps({"key": key, "type": "binge-pick"}, separators=(",", ":")) + ".n_clicks"
        context_value.set(AttributeDict(triggered_inputs=[{"prop_id": prop, "value": value}]))
        return fn.__wrapped__([value], 4)

    assert click("tv-5|3|yes", 0) is dash.no_update
    assert click("tv-5|3|yes") == 5 and added == [("tv-5", "binge")]
    assert click("tv-6|2|no") == 5 and "tv-6|2" in binge.dismissed()


# ---------------------------------------------------------------------------
# ⏰ Drop times
# ---------------------------------------------------------------------------
from tv_calendar.sync import drop_times as dt  # noqa: E402

JST = timezone(timedelta(hours=9))


def _node(day: date, hh=1, mm=30, ep=1):
    return {"episode": ep, "airingAt": int(datetime(day.year, day.month, day.day, hh, mm, tzinfo=JST).timestamp())}


def test_title_matches():
    m = {"title": {"romaji": "Ao no Hako Season 2", "english": "Blue Box Season 2"}, "synonyms": []}
    assert dt.title_matches("Blue Box", m)
    assert not dt.title_matches("Blue", {"title": {"english": "Bluebird"}})
    assert dt.title_matches("Black Clover", {"title": {"romaji": "Black Clover"}})
    assert not dt.title_matches("Black Clover", {"title": {"romaji": "Mugyutto! Black Clover"}})
    assert dt.title_matches("Re:Zero", {"title": {"english": "Re:ZERO -Starting Life in Another World- Season 3"}})


def test_pair_episodes_by_japan_date():
    eps = _eps(2, date(2026, 12, 6), 4, raw_season=1, start_ep=34)    # Blue Box style
    nodes = [_node(date(2026, 12, 6), 16, 30), _node(date(2026, 12, 14), 0, 30),   # late night: next day
             _node(date(2026, 12, 20), 16, 30), _node(date(2027, 3, 1))]          # unrelated date
    out = dt.pair_episodes(nodes, eps)
    assert set(out) == {"S1E34", "S1E35", "S1E36"}
    assert out["S1E35"] == nodes[1]["airingAt"]


def test_robust_delay_drops_outliers():
    h = 3600
    xs = [1.5 * h, 1.6 * h, 1.4 * h, 1.55 * h, 30 * h, 5 * 86400, -100]
    mid, used, dropped = dt.robust_delay(xs)
    assert abs(mid - 1.525 * h) < 60 and used == 4 and dropped == 1     # 30 h odd one out; 5 days / negative never count
    assert dt.robust_delay([]) == (None, 0, 0)


class _Lib:
    def __init__(self, episodes):
        self.episodes = episodes


def test_learn_delays_own_then_pooled():
    base = 1_800_000_000
    times = {"tv-a": {f"S1E{i}": base + i * 604800 for i in range(1, 6)},
             "tv-b": {"S1E1": base, "S1E2": base + 604800}}
    files = {"tv-a": {f"S1E{i}": ["x", base + i * 604800 + 5400 + i * 60] for i in range(1, 6)},
             "tv-b": {"S1E1": ["y", base + 7200]}}
    out = dt.learn_delays(times, _Lib(files))
    assert out["tv-a"][3] is False and abs(out["tv-a"][0] - (5400 + 180)) < 1 and out["tv-a"][1] == 5
    assert out["tv-b"][3] is True                     # only one own file: pooled delay
    assert dt.learn_delays(times, None) == {}


def test_drop_badge_and_tooltip():
    airs = datetime(2026, 12, 26, 16, 0).timestamp()
    d = dt.Drop(airs=airs, delay=5400, samples=8, dropped=1)
    assert d.badge(date(2026, 12, 26)) == "⏰ 16:00 · 💾≈17:30"
    assert d.badge(date(2026, 12, 27)).startswith("⏰ Sat 16:00")
    tip = d.tooltip()
    assert "1 h 30 m later ≈ 17:30" in tip and "median of 8" in tip and "1 odd one ignored" in tip
    assert dt.Drop(airs=airs, delay=None).badge(date(2026, 12, 26)) == "⏰ 16:00"


def test_drop_for_reads_saved_times(tmp_path, monkeypatch):
    monkeypatch.setattr(dt.config, "DATA_FILE", str(tmp_path / "shows.yaml"))
    monkeypatch.setattr(dt.config, "ANIME_DROP_TIMES", True)
    dt.reset_for_tests()
    dt.store_path().write_text(json.dumps({"times": {"tv-1": {"S1E34": 1798000000}},
                                           "delays": {"tv-1": [3600, 5, 0, False]}}), encoding="utf-8")
    found = dt.drop_for("tv-1", ["S1E33", "S1E34"])
    assert found.airs == 1798000000 and found.delay == 3600
    assert dt.drop_for("tv-2", ["S1E34"]) is None
    monkeypatch.setattr(dt.config, "ANIME_DROP_TIMES", False)
    assert dt.drop_for("tv-1", ["S1E34"]) is None
    dt.reset_for_tests()


def test_weekly_slot_estimates_unlisted_episodes(tmp_path, monkeypatch):
    sat = [datetime(2026, 12, d, 16, 0).timestamp() for d in (12, 19, 26)]
    assert datetime.fromtimestamp(dt.weekly_slot(sat, date(2027, 1, 2))) == datetime(2027, 1, 2, 16, 0)
    # Japan's date a day ahead of yours: the Sunday chip still gets Saturday 16:00.
    assert datetime.fromtimestamp(dt.weekly_slot(sat, date(2027, 1, 3))) == datetime(2027, 1, 2, 16, 0)
    assert dt.weekly_slot(sat, date(2027, 1, 5)) is None                 # wrong weekday
    assert dt.weekly_slot(sat, date(2026, 12, 19)) is None               # not after the last listed
    assert dt.weekly_slot(sat, date(2027, 6, 5)) is None                 # too far ahead
    assert dt.weekly_slot(sat[:2], date(2027, 1, 2)) is None             # too few airings
    odd = sat[:2] + [datetime(2026, 12, 26, 18, 0).timestamp()]
    assert dt.weekly_slot(odd, date(2027, 1, 2)) is None                 # slot not steady
    monkeypatch.setattr(dt.config, "DATA_FILE", str(tmp_path / "shows.yaml"))
    monkeypatch.setattr(dt.config, "ANIME_DROP_TIMES", True)
    dt.reset_for_tests()
    dt.store_path().write_text(json.dumps({"times": {"tv-1": {f"S2E{i}": int(t) for i, t in enumerate(sat, 11)}},
                                           "delays": {"tv-1": [3600, 5, 0, False]}}), encoding="utf-8")
    found = dt.drop_for("tv-1", ["S2E14"], date(2027, 1, 2))
    assert found.estimated and found.badge(date(2027, 1, 2)) == "⏰ ~16:00 · 💾≈17:00"
    assert "hasn't listed" in found.tooltip()
    assert dt.drop_for("tv-1", ["S2E14"]) is None                        # no day, no guess
    assert not dt.drop_for("tv-1", ["S2E13"], date(2026, 12, 26)).estimated
    dt.reset_for_tests()


def test_calendar_chip_shows_drop_badge():
    from tv_calendar.ui.calendar_view import _mark_badges
    show = {"marks": [], "drop": ("⏰ 16:00 · 💾≈17:30", "Official release…"), "disk": None}
    out = str(_mark_badges(show))
    assert "tvc-ev-drop" in out and "⏰ 16:00" in out


# ---------------------------------------------------------------------------
# 🏆 Lowest price ever + ⭐ ratings
# ---------------------------------------------------------------------------
from tv_calendar.api import game_deals as api  # noqa: E402


def _cs(low, low_days_ago, steam_price, now):
    return {"cheapestPriceEver": {"price": str(low), "date": int(now - low_days_ago * 86400)},
            "deals": [{"storeID": "23", "price": "13.01"}, {"storeID": "1", "price": str(steam_price)}]}


def test_low_status():
    now = datetime(2026, 12, 23).timestamp()
    assert api.low_status(_cs(14.99, 3, 14.99, now), now)[0] == "new"
    assert api.low_status(_cs(14.99, 90, 14.99, now), now)[0] == "match"
    status, price, when = api.low_status(_cs(11.96, 90, 14.99, now), now)
    assert (status, price) == ("", "$11.96") and when
    assert api.low_status({"cheapestPriceEver": {"price": "x"}}, now) == ("", "", "")
    assert api.low_status({"cheapestPriceEver": {"price": "5", "date": 1}, "deals": []}, now)[0] == ""


def test_price_lows_remembers_ids(monkeypatch):
    calls = []

    class R:
        def __init__(self, body, status=200):
            self.body, self.status_code = body, status

        def raise_for_status(self):
            pass

        def json(self):
            return self.body

    now = datetime.now().timestamp()
    limited = set()

    class FakeSession:
        def get(self, url, params=None, **kw):
            calls.append(params)
            if "steamAppID" in params:
                if params["steamAppID"] in limited:
                    return R(None, 429)
                return R([{"gameID": "g" + params["steamAppID"], "steamAppID": params["steamAppID"]}])
            return R({gid: _cs(5, 1, 5, now) for gid in params["ids"].split(",")})

    monkeypatch.setattr(api, "_cs_session", FakeSession())
    monkeypatch.setattr(api.time, "sleep", lambda s: None)
    known = {}
    out = api.price_lows(["1", "2"], known)
    assert known == {"1": "g1", "2": "g2"} and out["1"][0] == "new"
    calls.clear()
    api.price_lows(["1", "2"], known)
    assert len(calls) == 1                                   # ids remembered: one batch call
    # A 429 stops the id lookups for this check; the ids found are still used.
    limited.update({"4"})
    calls.clear()
    out = api.price_lows(["3", "4", "5"], known)
    assert known.get("3") == "g3" and "4" not in known and "5" not in known
    assert set(out) == {"3"}
    # At most ID_LOOKUPS_PER_CHECK new ids per check.
    monkeypatch.setattr(api, "ID_LOOKUPS_PER_CHECK", 2)
    limited.clear()
    api.price_lows([str(n) for n in range(10, 20)], known)
    assert sum(1 for k in known if k.isdigit() and int(k) >= 10) == 2


def test_new_low_announces_again_and_message():
    from tv_calendar.sync import game_deals as s
    d = api.Deal("App_9", "Game", "u", 80, "$5", "$25", lowest="new", low_price="$5", low_date="2026-12-20")
    notified = {"deal|App_9": {"first": "2026-12-22", "last": "2026-12-22", "pct": 80}}
    assert s.find_new([], [d], notified, 75, TODAY)[1] == [d]
    s._remember(notified, [], [d], 75, TODAY)
    assert s.find_new([], [d], notified, 75, TODAY)[1] == []
    assert "🏆 <b>new lowest price!</b>" in s.message([], [d], 75)
    assert "🏆 lowest price ever" in s.message([], [replace(d, lowest="match")], 75)
    assert d.appid == "9" and api.Deal("Sub_1", "x", "u", 80, "", "").appid == ""


def test_with_lows_keeps_going_when_cheapshark_is_down():
    from tv_calendar.sync import game_deals as s
    deals = [api.Deal("App_1", "A", "u", 80, "$1", "$5")]
    errors = {}
    assert s._with_lows(deals, lambda a, k: (_ for _ in ()).throw(RuntimeError("down")), {}, errors) == deals
    assert "lows" in errors
    tagged = s._with_lows(deals, lambda a, k: {"1": ("match", "$1", "2025-01-01")}, {}, {})
    assert tagged[0].lowest == "match" and tagged[0].low_price == "$1"
    # Nothing from CheapShark this time: the last status stays while the price is the same.
    kept = s._with_lows(deals, lambda a, k: {}, {}, {}, before=tagged)
    assert kept[0].lowest == "match"
    moved = s._with_lows([replace(deals[0], price="$2")], lambda a, k: {}, {}, {}, before=tagged)
    assert moved[0].lowest == ""


def test_deal_row_tags_and_ratings():
    from tv_calendar.ui import deals_panel as view
    d = api.Deal("App_1", "Hades", "u", 80, "$5", "$25", review="Overwhelmingly Positive",
                 review_pct=98, reviews=250000, rank=3, lowest="new", low_price="$5", low_date="2026-12-20")
    out = str(view.deal_row(d))
    assert "🏆 New lowest price!" in out and "tvc-rate--pos" in out and "Overwhelmingly Positive" in out
    assert "tvc-deal-row--lowest" in out                                     # red frame
    match = str(view.deal_row(replace(d, lowest="match")))
    assert "🏆 Lowest price ever" in match and "tvc-deal-row--lowest" in match
    plain = str(view.deal_row(replace(d, lowest="")))
    assert "🏆" not in plain and "tvc-deal-row--lowest" not in plain
    mixed = str(view.deal_row(replace(d, review="Mixed", review_pct=55)))
    assert "tvc-rate--mixed" in mixed


def test_wishlist_reviews_and_card():
    from tv_calendar.api.steam_wishlist import parse_reviews, parse_store_item
    from tv_calendar.ui.steam_wishlist import _card
    item = {"appid": 10, "name": "Game", "release": {"steam_release_date": 1700000000},
            "reviews": {"summary_filtered": {"review_count": 5000, "percent_positive": 91,
                                             "review_score_label": "Very Positive"}}}
    assert parse_reviews(item) == ("Very Positive", 91, 5000)
    assert parse_reviews({"reviews": {"summary_filtered": {"review_count": 0}}}) == ("", 0, 0)
    game = parse_store_item(item)
    assert (game.review_label, game.review_pct, game.review_count) == ("Very Positive", 91, 5000)
    out = str(_card(game, TODAY, False))
    assert "91%" in out and "tvc-rate--pos" in out
    upcoming = parse_store_item({**item, "release": {"is_coming_soon": True}})
    assert "tvc-rate" not in str(_card(upcoming, TODAY, False))       # not out yet: no rating


# ---------------------------------------------------------------------------
# 🛠️ EXE data folder + 📦 backup tool
# ---------------------------------------------------------------------------
def test_frozen_exe_finds_pc_app_folder(tmp_path, monkeypatch):
    from tv_calendar import settings
    home = tmp_path / "PC App"
    (home / "data").mkdir(parents=True)
    (home / "data" / "tv_shows.yaml").write_text("x", encoding="utf-8")
    exe = home / "dist" / "TV Calendar" / "TV Calendar.exe"
    exe.parent.mkdir(parents=True)
    monkeypatch.delenv("TVC_HOME", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert settings._project_root() == home.resolve()
    monkeypatch.setenv("TVC_HOME", str(tmp_path))
    assert settings._project_root() == tmp_path.resolve()


def test_backup_tool_checks_setup(monkeypatch, capsys):
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parent.parent / "tools" / "backup_now.py"
    spec = importlib.util.spec_from_file_location("backup_now", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    from tv_calendar import config
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")
    assert mod.main([]) == 2
    assert "TELEGRAM_BOT_TOKEN" in capsys.readouterr().out
