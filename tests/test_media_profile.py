"""MediaProfile: one cached TMDB call serving genres, runtime, and is_anime.

Regression guard for the fix that merged ``is_anime_show`` into
``get_media_profile`` — they used to hit the exact same ``/tv/{id}`` endpoint
independently, doubling the request cost of opening a show in Episode
Details. These tests assert the merge actually eliminates the duplicate call,
not just that both functions still return the right answer.
"""
from __future__ import annotations

import pytest

import tv_calendar.api.tmdb as tmdb
from tv_calendar.infra.cache import invalidate_all

ANIME_PAYLOAD = {
    "name": "Attack on Titan", "genres": [{"id": 16, "name": "Animation"}],
    "origin_country": ["JP"], "original_language": "ja",
    "networks": [{"name": "NHK"}], "first_air_date": "2013-04-07",
    "status": "Ended", "number_of_episodes": 87, "number_of_seasons": 4,
    "episode_run_time": [24],
}

WESTERN_PAYLOAD = {
    "name": "Breaking Bad", "genres": [{"id": 18, "name": "Drama"}],
    "origin_country": ["US"], "original_language": "en",
    "networks": [{"name": "AMC"}], "first_air_date": "2008-01-20",
    "status": "Ended", "number_of_episodes": 62, "number_of_seasons": 5,
    "episode_run_time": [47],
}

MOVIE_PAYLOAD = {
    "title": "Dune", "genres": [{"id": 878, "name": "Science Fiction"}],
    "release_date": "2021-10-22", "runtime": 155,
}


@pytest.fixture
def counting_http(monkeypatch):
    """Stub http.get_json to serve a fixed payload while counting calls."""
    calls = {"n": 0}

    def make(payload):
        def fake_get_json(url, **kwargs):
            calls["n"] += 1
            return payload
        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        return calls

    return make


class TestGetMediaProfile:
    def test_tv_fields(self, counting_http):
        counting_http(WESTERN_PAYLOAD)
        profile = tmdb.get_media_profile(1396, "tv")
        assert profile.name == "Breaking Bad"
        assert profile.network == "AMC"
        assert profile.first_year == 2008
        assert profile.number_of_episodes == 62
        assert profile.episode_runtime_minutes == 47
        assert profile.is_anime is False

    def test_anime_detected(self, counting_http):
        counting_http(ANIME_PAYLOAD)
        profile = tmdb.get_media_profile(1429, "tv")
        assert profile.is_anime is True

    def test_movie_fields(self, counting_http):
        counting_http(MOVIE_PAYLOAD)
        profile = tmdb.get_media_profile(438631, "movie")
        assert profile.media_type == "movie"
        assert profile.first_year == 2021
        assert profile.episode_runtime_minutes == 155
        assert profile.genres == ("Science Fiction",)

    def test_failed_lookup_returns_none(self, counting_http):
        calls = counting_http(None)
        assert tmdb.get_media_profile(999, "tv") is None

    def test_is_cached(self, counting_http):
        calls = counting_http(WESTERN_PAYLOAD)
        tmdb.get_media_profile(1396, "tv")
        tmdb.get_media_profile(1396, "tv")
        tmdb.get_media_profile(1396, "tv")
        assert calls["n"] == 1


class TestIsAnimeShowSharesTheProfileCache:
    """The regression this exists to catch: these two functions used to each
    fetch /tv/{id} independently — one HTTP call for get_media_profile, a
    second for is_anime_show, every single time a show was opened."""

    def test_reuses_the_cached_profile_no_extra_call(self, counting_http):
        calls = counting_http(ANIME_PAYLOAD)
        tmdb.get_media_profile(1429, "tv")   # warm the cache
        assert calls["n"] == 1
        assert tmdb.is_anime_show(1429, "tv") is True
        assert calls["n"] == 1   # still one — no second request

    def test_calling_is_anime_show_first_also_only_costs_one_call(self, counting_http):
        """Order shouldn't matter — whichever is called first warms the same
        cache the other reads from."""
        calls = counting_http(WESTERN_PAYLOAD)
        assert tmdb.is_anime_show(1396, "tv") is False
        assert calls["n"] == 1
        tmdb.get_media_profile(1396, "tv")
        assert calls["n"] == 1

    def test_returns_none_on_failed_lookup(self, counting_http):
        counting_http(None)
        assert tmdb.is_anime_show(999, "tv") is None

    def test_movie_anime_detection(self, counting_http):
        counting_http({**ANIME_PAYLOAD, "title": "A Silent Voice",
                       "release_date": "2016-09-17", "runtime": 130})
        assert tmdb.is_anime_show(378064, "movie") is True


class TestStudioLineup:
    """The actual fix for the anime studio row bringing back nothing: TMDB
    is now the primary source (the mechanism already proven working for the
    equivalent MCU-lineup feature), with company ids resolved at runtime
    rather than hardcoded — hardcoding risked exactly the kind of ambiguity
    that made "Toei" alone unsafe (it could resolve to either Toei Animation
    the anime studio, or Toei Company, its live-action/tokusatsu parent —
    two different real TMDB records)."""

    def test_resolve_company_id_finds_the_real_id(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            return {"results": [{"id": 21444, "name": "MAPPA"}]}
        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        assert tmdb.resolve_company_id("MAPPA") == 21444

    def test_resolve_company_id_returns_none_when_not_found(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            return {"results": []}
        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        assert tmdb.resolve_company_id("Nonexistent Studio") is None

    def test_get_studio_lineup_covers_movies_and_tv(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            if "search/company" in url:
                return {"results": [{"id": 21444}]}
            if "discover/movie" in url:
                return {"results": [{"id": 1607845, "title": "Chainsaw Man - Assassins Arc",
                                     "release_date": "2026-11-01", "vote_average": 8.4,
                                     "overview": "", "poster_path": "/x.jpg"}]}
            if "discover/tv" in url:
                return {"results": [{"id": 95479, "name": "Jujutsu Kaisen",
                                     "first_air_date": "2020-10-03", "vote_average": 8.6,
                                     "overview": "", "poster_path": "/y.jpg"}]}
            return {"results": []}
        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()

        lineup = tmdb.get_studio_lineup("MAPPA")
        names = [i["name"] for i in lineup]
        types = {i["name"]: i["media_type"] for i in lineup}
        assert "Chainsaw Man - Assassins Arc" in names
        assert "Jujutsu Kaisen" in names
        assert types["Chainsaw Man - Assassins Arc"] == "movie"
        assert types["Jujutsu Kaisen"] == "tv"

    def test_get_studio_lineup_returns_none_when_studio_unresolvable(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            return {"results": []}
        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        assert tmdb.get_studio_lineup("Nonexistent Studio") is None

    def test_get_studio_lineup_returns_none_on_total_failure(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        def boom(*a, **k):
            raise ConnectionError("down")
        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(boom)}))
        invalidate_all()
        assert tmdb.get_studio_lineup("MAPPA") is None
