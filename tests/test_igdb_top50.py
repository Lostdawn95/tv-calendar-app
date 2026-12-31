"""IGDB Top 50 must rank by hypes on /games.

It used to sort /release_dates by ``game.follows`` — a field IGDB retired
(always 0) on an endpoint that ignores nested sorts — so the "Top 50" was an
arbitrary slice of obscure releases instead of the big upcoming games.
"""
from __future__ import annotations

import time

import pytest

from tv_calendar.api import igdb


def _game(name, hypes, releases, cover="abc"):
    return {
        "name": name, "hypes": hypes, "first_release_date": releases[0][1] if releases else None,
        "cover": {"image_id": cover},
        "genres": [{"name": "Adventure"}],
        "involved_companies": [{"company": {"name": "Studio"}}],
        "release_dates": [
            {"date": ts, "human": human, "platform": {"id": pid, "name": pname}}
            for pid, ts, human, pname in releases
        ],
    }


@pytest.fixture
def captured(monkeypatch):
    now = int(time.time())
    soon, later = now + 10 * 86400, now + 40 * 86400
    data = [
        _game("Small Game", 5, [(6, soon, "Soon", "PC (Microsoft Windows)")]),
        _game("Big Game", 400, [(167, soon, "PS5 date", "PlayStation 5"),
                                (6, later, "PC date", "PC (Microsoft Windows)")]),
        _game("PS5 Only", 90, [(167, later, "Later", "PlayStation 5"),
                               (48, soon, "PS4", "PlayStation 4")]),
    ]
    calls = {}

    def fake_post(url, headers=None, data=None, **kw):
        calls["url"], calls["body"] = url, data
        class R:
            def raise_for_status(self): pass
            def json(self_inner): return payload
        return R()

    payload = data
    igdb.clear_cache()
    monkeypatch.setattr(igdb, "_headers", lambda: {})
    monkeypatch.setattr(igdb.http, "post", fake_post)
    yield calls
    igdb.clear_cache()


def test_queries_games_sorted_by_hypes(captured):
    igdb.fetch_top50(365, force=True)
    assert captured["url"] == igdb.IGDB_GAMES_URL
    assert "sort hypes desc" in captured["body"]
    assert "follows" not in captured["body"]


def test_ranked_by_hypes_with_pc_release_preferred(captured):
    games = igdb.fetch_top50(365, force=True)
    assert [g.name for g in games] == ["Big Game", "PS5 Only", "Small Game"]
    big = games[0]
    assert big.anticipation == 400
    assert big.platform.startswith("PC")          # PC row wins over earlier PS5 row
    assert big.release_date_human == "PC date"
    assert big.cover_url.endswith("/abc.jpg")


def test_platforms_outside_pc_and_ps5_are_ignored(captured):
    ps5 = next(g for g in igdb.fetch_top50(365, force=True) if g.name == "PS5 Only")
    assert ps5.platform == "PlayStation 5"        # not the earlier PS4 date
    assert ps5.release_date_human == "Later"
