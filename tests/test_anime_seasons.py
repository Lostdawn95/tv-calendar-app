"""Multi-provider seasonal anime fetching (AniList → Jikan → TMDB)."""
from __future__ import annotations

from datetime import date

import pytest

from tv_calendar.api import anime_seasons as A
from tv_calendar.infra import cache, http

ANILIST_BODY = {"data": {"Page": {"media": [{
    "title": {"romaji": "One Piece", "english": "ONE PIECE"},
    "episodes": 1100, "averageScore": 88,
    "description": "Luffy sails.<br><i>Adventure.</i>",
    "coverImage": {"large": "https://a/op.jpg"},
    "siteUrl": "https://anilist.co/anime/21",
    "studios": {"nodes": [{"name": "Toei Animation"}]},
    "startDate": {"year": 2026, "month": 7, "day": 5},
}]}}}

JIKAN_BODY = {"data": [{
    "title": "Jikan Show", "title_english": "Jikan Show", "episodes": 12,
    "score": 7.5, "images": {"jpg": {"image_url": "https://j/x.jpg"}},
    "studios": [{"name": "MAPPA"}], "synopsis": "S",
    "url": "https://myanimelist.net/anime/1",
    "broadcast": {"string": "Sundays"},
}]}

TMDB_BODY = {"results": [{
    "id": 99, "name": "TMDB Anime", "overview": "O", "poster_path": "/t.jpg",
    "vote_average": 7.8, "first_air_date": "2026-07-10",
}]}


def _wire(monkeypatch, anilist_up=True, jikan_up=True, tmdb_up=True):
    class _Resp:
        def __init__(self, body): self._body = body
        def raise_for_status(self): pass
        def json(self): return self._body

    def fake_post(url, **kwargs):
        if not anilist_up:
            raise RuntimeError("504 Server Error: Gateway Time-out")
        return _Resp(ANILIST_BODY)

    def fake_get(url, **kwargs):
        if "jikan" in url:
            if not jikan_up:
                raise RuntimeError("504 Server Error: Gateway Time-out")
            return _Resp(JIKAN_BODY)
        raise RuntimeError("unexpected GET")

    def fake_get_json(url, default=None, **kwargs):
        return TMDB_BODY if tmdb_up else None

    monkeypatch.setattr(http, "post", fake_post)
    monkeypatch.setattr(http, "get", fake_get)
    monkeypatch.setattr(http, "get_json", fake_get_json)
    cache.invalidate_all()


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.invalidate_all()
    yield
    cache.invalidate_all()


# --- provider chain --------------------------------------------------------
def test_anilist_is_preferred(monkeypatch):
    _wire(monkeypatch)
    records, provider = A.fetch_season(2026, "summer")
    assert provider == "anilist"
    assert records[0]["title"] == "One Piece"


def test_falls_back_to_jikan(monkeypatch):
    """The motivating bug: AniList unavailable, Jikan still answers."""
    _wire(monkeypatch, anilist_up=False)
    records, provider = A.fetch_season(2026, "summer")
    assert provider == "jikan"
    assert records[0]["title"] == "Jikan Show"


def test_falls_back_to_tmdb(monkeypatch):
    """Jikan 504s (the user's actual symptom) AND AniList is down."""
    _wire(monkeypatch, anilist_up=False, jikan_up=False)
    records, provider = A.fetch_season(2026, "summer")
    assert provider == "tmdb"
    assert records[0]["title"] == "TMDB Anime"


def test_jikan_down_still_serves_anilist(monkeypatch):
    """The exact reported failure: Jikan 504 must not break the panel."""
    _wire(monkeypatch, jikan_up=False)
    records, provider = A.fetch_season(2026, "summer")
    assert provider == "anilist"
    assert records


def test_all_providers_failed(monkeypatch):
    _wire(monkeypatch, anilist_up=False, jikan_up=False, tmdb_up=False)
    with pytest.raises(A.AllProvidersFailed) as excinfo:
        A.fetch_season(2026, "summer")
    assert set(excinfo.value.failures) == {"anilist", "jikan", "tmdb"}


# --- normalisation ---------------------------------------------------------
def test_all_providers_share_one_shape(monkeypatch):
    """build_anime_cards reads these keys; every provider must supply them."""
    required = {"title", "title_english", "episodes", "score", "images",
                "studios", "synopsis", "url", "broadcast"}
    for flags in ({}, {"anilist_up": False}, {"anilist_up": False, "jikan_up": False}):
        _wire(monkeypatch, **flags)
        records, _ = A.fetch_season(2026, "summer")
        assert required <= set(records[0]), flags
        assert isinstance(records[0]["studios"], list)
        assert "jpg" in records[0]["images"]


def test_anilist_score_is_rescaled(monkeypatch):
    """AniList uses 0-100; the panel shows Jikan's 0-10 scale."""
    _wire(monkeypatch)
    records, _ = A.fetch_season(2026, "summer")
    assert records[0]["score"] == 8.8


def test_anilist_html_is_stripped(monkeypatch):
    _wire(monkeypatch)
    records, _ = A.fetch_season(2026, "summer")
    assert "<br>" not in records[0]["synopsis"]
    assert "<i>" not in records[0]["synopsis"]


def test_result_is_cached(monkeypatch):
    calls = {"n": 0}

    class _Resp:
        def raise_for_status(self): pass
        def json(self): return ANILIST_BODY

    def counting_post(url, **kwargs):
        calls["n"] += 1
        return _Resp()

    monkeypatch.setattr(http, "post", counting_post)
    cache.invalidate_all()
    A.fetch_season(2026, "summer")
    A.fetch_season(2026, "summer")
    assert calls["n"] == 1


# --- season maths (no network) --------------------------------------------
@pytest.mark.parametrize("month,expected", [
    (1, "Winter"), (3, "Winter"), (4, "Spring"), (6, "Spring"),
    (7, "Summer"), (9, "Summer"), (10, "Fall"), (12, "Fall"),
])
def test_current_season_from_calendar(month, expected):
    assert A.current_season(date(2026, month, 15))[0] == expected


def test_surrounding_seasons_rolls_year_forward():
    tabs = A.surrounding_seasons("Fall", 2026)
    assert [(t["season"], t["year"]) for t in tabs] == [
        ("Summer", 2026), ("Fall", 2026), ("Winter", 2027), ("Spring", 2027)]


def test_surrounding_seasons_rolls_year_back():
    tabs = A.surrounding_seasons("Winter", 2026)
    assert [(t["season"], t["year"]) for t in tabs] == [
        ("Fall", 2025), ("Winter", 2026), ("Spring", 2026), ("Summer", 2026)]


def test_exactly_one_current_season():
    tabs = A.surrounding_seasons("Summer", 2026)
    assert sum(1 for t in tabs if t["is_current"]) == 1
