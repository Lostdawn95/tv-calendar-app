"""Anime studio tracker: the filter row, the studio search, and the icons."""
from __future__ import annotations

import pytest

import tv_calendar.api.anime_seasons as anime_seasons
from tv_calendar import branding, config
from tv_calendar.infra.cache import invalidate_all


class TestStudioRoster:
    def test_five_studios(self, monkeypatch):
        assert len(config.anime_studios) == 5

    def test_mappa_included(self, monkeypatch):
        """Explicitly requested — the one non-negotiable pick."""
        assert "MAPPA" in config.anime_studios

    def test_every_studio_has_an_icon_and_style(self, monkeypatch):
        for name in config.anime_studios:
            assert getattr(config, f"{name}Image").startswith("data:")
            assert "height" in getattr(config, f"{name}StyleIcon")

    def test_no_collision_with_the_network_row(self, monkeypatch):
        """The two checklists share one value space (a search merges them),
        so a studio name accidentally matching a network id would silently
        misroute a click."""
        studio_values = {name.lower() for name in config.anime_studios}
        network_values = set(config.NETWORK_IDS.keys())
        assert not (studio_values & network_values)

    def test_studio_columns_matches_roster_size(self, monkeypatch):
        assert config.studio_columns == len(config.anime_studios)


class TestStudioIcons:
    @pytest.mark.parametrize("name", ["MAPPA", "TOEI", "BONES", "MADHOUSE", "UFOTABLE"])
    def test_icon_is_local_data_uri(self, name):
        icon = getattr(branding, name)
        assert icon.startswith("data:image/svg+xml;utf8,")

    @pytest.mark.parametrize("name", ["MAPPA", "TOEI", "BONES", "MADHOUSE", "UFOTABLE"])
    def test_icon_is_well_formed_svg(self, name):
        import xml.etree.ElementTree as ET
        from urllib.parse import unquote
        svg = unquote(getattr(branding, name).split(",", 1)[1])
        ET.fromstring(svg)


def _tmdb_down(monkeypatch, anime_seasons):
    """TMDB is the first source for studio browsing now; make it fail so a
    test reaches the AniList fallback (and never touches the real network)."""
    def boom(name):
        raise RuntimeError("TMDB down (test)")
    monkeypatch.setattr(anime_seasons, "_fetch_tmdb_by_studio", boom)


class TestFetchByStudio:
    """Regression suite for the actual reported bug: the studio buttons
    brought back nothing at all, for any studio. Root cause, found by
    reading AniList's own documented filter list plus cross-referencing
    three independent third-party client libraries: ``with_companies``-
    style ``studio: String`` is not a real argument on AniList's ``media``
    query — every call was failing with a GraphQL "unknown argument" error,
    silently swallowed by the try/except, which is exactly why nothing ever
    appeared. The Jikan fallback was separately broken too: it searched
    anime TITLES for the studio's name (`q=MAPPA`) instead of filtering by
    a resolved numeric producer id, so it was never going to match
    anything either. Both are fixed and tested against the real,
    documented shapes below.
    """

    def test_anilist_queries_the_studio_type_not_a_media_filter(self, monkeypatch):
        """The actual fix: Studio(search:...) { media { nodes {...} } },
        not Media(..., studio: $studio)."""
        import tv_calendar.api.anime_seasons as anime_seasons
        from tv_calendar.infra.cache import invalidate_all

        captured = {}
        def fake_post(url, json=None, **k):
            captured["query"] = json["query"]
            captured["variables"] = json["variables"]
            class R:
                status_code = 200
                def raise_for_status(self): pass
                def json(self):
                    return {"data": {"Studio": {"media": {"nodes": []}}}}
            return R()

        monkeypatch.setattr(anime_seasons, "http", type("H", (), {"post": staticmethod(fake_post)}))
        _tmdb_down(monkeypatch, anime_seasons)
        invalidate_all()
        anime_seasons.fetch_by_studio("MAPPA")

        assert "Studio(search:" in captured["query"]
        assert "studio: $studio" not in captured["query"]
        assert captured["variables"] == {"search": "MAPPA", "page": 1}

    def test_maps_toei_to_its_full_anilist_name(self, monkeypatch):
        """AniList's fuzzy search on the short name 'Toei' alone could
        plausibly resolve to an unrelated smaller studio; the roster's
        short name expands to the exact 'Toei Animation'."""
        import tv_calendar.api.anime_seasons as anime_seasons
        from tv_calendar.infra.cache import invalidate_all

        captured = {}
        def fake_post(url, json=None, **k):
            captured["search"] = json["variables"]["search"]
            class R:
                status_code = 200
                def raise_for_status(self): pass
                def json(self):
                    return {"data": {"Studio": {"media": {"nodes": [{
                        "title": {"romaji": "One Piece", "english": "One Piece"},
                        "episodes": 1000, "averageScore": 88,
                        "description": "", "coverImage": {"large": "x"},
                        "siteUrl": "https://anilist.co/anime/1",
                        "startDate": {"year": 1999, "month": 10, "day": 20},
                    }]}}}}
            return R()

        monkeypatch.setattr(anime_seasons, "http", type("H", (), {"post": staticmethod(fake_post)}))
        _tmdb_down(monkeypatch, anime_seasons)
        invalidate_all()
        anime_seasons.fetch_by_studio("Toei")
        assert captured["search"] == "Toei Animation"

    def test_successful_result_shape_matches_the_normal_record_shape(self, monkeypatch):
        import tv_calendar.api.anime_seasons as anime_seasons
        from tv_calendar.infra.cache import invalidate_all

        def fake_post(url, json=None, **k):
            class R:
                status_code = 200
                def raise_for_status(self): pass
                def json(self):
                    return {"data": {"Studio": {"media": {"nodes": [{
                        "title": {"romaji": "Jujutsu Kaisen", "english": "Jujutsu Kaisen"},
                        "episodes": 24, "averageScore": 85,
                        "description": "<i>Cursed</i> energy.", "coverImage": {"large": "img"},
                        "siteUrl": "https://anilist.co/anime/2",
                        "startDate": {"year": 2020, "month": 10, "day": 3},
                    }]}}}}
            return R()
        monkeypatch.setattr(anime_seasons, "http", type("H", (), {"post": staticmethod(fake_post)}))
        _tmdb_down(monkeypatch, anime_seasons)
        invalidate_all()

        records, provider = anime_seasons.fetch_by_studio("MAPPA")
        assert provider == "anilist"
        assert len(records) == 1
        record = records[0]
        assert record["title"] == "Jujutsu Kaisen"
        assert record["episodes"] == 24
        assert record["score"] == 8.5
        assert "<i>" not in record["synopsis"]

    def test_tmdb_is_the_primary_provider(self, monkeypatch):
        """The actual fix, round two: even the corrected AniList query
        wasn't reliably working, so TMDB — the mechanism already proven
        working for the equivalent MCU-lineup feature — is primary now.
        AniList stays as a fallback, not the first thing tried."""
        import tv_calendar.api.tmdb as tmdb
        import tv_calendar.api.anime_seasons as anime_seasons
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            if "search/company" in url:
                return {"results": [{"id": 21444, "name": "MAPPA"}]}
            if "discover/tv" in url:
                return {"results": [{"id": 95479, "name": "Jujutsu Kaisen",
                                     "first_air_date": "2020-10-03", "vote_average": 8.6,
                                     "overview": "", "poster_path": "/y.jpg"}]}
            return {"results": []}

        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        records, provider = anime_seasons.fetch_by_studio("MAPPA")
        assert provider == "tmdb"
        assert records[0]["title"] == "Jujutsu Kaisen"

    def test_tmdb_covers_both_movies_and_tv_in_one_call(self, monkeypatch):
        """The exact reported miss: a MAPPA theatrical anime film
        (Chainsaw Man: Assassins Arc) never showed up. TMDB has no unified
        'anime' media type the way AniList does, so movies and TV need
        their own discover calls, both combined into one result list."""
        import tv_calendar.api.tmdb as tmdb
        import tv_calendar.api.anime_seasons as anime_seasons
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            if "search/company" in url:
                return {"results": [{"id": 21444, "name": "MAPPA"}]}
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
        records, provider = anime_seasons.fetch_by_studio("MAPPA")
        titles = [r["title"] for r in records]
        assert "Chainsaw Man - Assassins Arc" in titles
        assert "Jujutsu Kaisen" in titles

    def test_tmdb_score_is_not_rescaled(self, monkeypatch):
        """TMDB's vote_average is already 0-10 — unlike AniList's 0-100,
        which the AniList path divides by 10. Dividing this one too would
        silently produce a wrong, ten-times-too-small score."""
        import tv_calendar.api.tmdb as tmdb
        import tv_calendar.api.anime_seasons as anime_seasons
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            if "search/company" in url:
                return {"results": [{"id": 21444, "name": "MAPPA"}]}
            if "discover/tv" in url:
                return {"results": [{"id": 1, "name": "X", "first_air_date": "2020-01-01",
                                     "vote_average": 8.6, "overview": "", "poster_path": ""}]}
            return {"results": []}

        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        records, _ = anime_seasons.fetch_by_studio("MAPPA")
        assert records[0]["score"] == 8.6

    def test_falls_back_to_anilist_when_tmdb_fails_entirely(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        import tv_calendar.api.anime_seasons as anime_seasons
        from tv_calendar.infra.cache import invalidate_all

        def boom(*a, **k):
            raise ConnectionError("TMDB down")
        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(boom)}))

        def fake_post(url, json=None, **k):
            class R:
                status_code = 200
                def raise_for_status(self): pass
                def json(self):
                    return {"data": {"Studio": {"media": {"nodes": [{
                        "title": {"romaji": "Jujutsu Kaisen", "english": "Jujutsu Kaisen"},
                        "episodes": 24, "averageScore": 85, "description": "",
                        "coverImage": {"large": "x"}, "siteUrl": "https://anilist.co/anime/1",
                        "startDate": {"year": 2020, "month": 10, "day": 3},
                    }]}}}}
            return R()
        monkeypatch.setattr(anime_seasons, "http", type("H", (), {"post": staticmethod(fake_post)}))
        invalidate_all()

        records, provider = anime_seasons.fetch_by_studio("MAPPA")
        assert provider == "anilist"
        assert records[0]["title"] == "Jujutsu Kaisen"

    def test_studio_that_cannot_be_resolved_returns_empty(self, monkeypatch):
        """Neither provider can find a studio TMDB and AniList have never
        heard of — must degrade to an empty result, not raise."""
        import tv_calendar.api.tmdb as tmdb
        import tv_calendar.api.anime_seasons as anime_seasons
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            return {"results": []}   # TMDB: no company match
        def fake_post(url, json=None, **k):
            class R:
                status_code = 200
                def raise_for_status(self): pass
                def json(self):
                    return {"data": {"Studio": None}}   # AniList: no studio match
            return R()

        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        monkeypatch.setattr(anime_seasons, "http", type("H", (), {"post": staticmethod(fake_post)}))
        invalidate_all()
        records, provider = anime_seasons.fetch_by_studio("Nonexistent Studio")
        assert records == []
        assert provider == "none"

    def test_total_failure_returns_empty_not_raises(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        import tv_calendar.api.anime_seasons as anime_seasons
        from tv_calendar.infra.cache import invalidate_all

        def boom(*a, **k):
            raise ConnectionError("network down")
        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(boom)}))
        monkeypatch.setattr(anime_seasons, "http", type("H", (), {"post": staticmethod(boom)}))
        invalidate_all()
        records, provider = anime_seasons.fetch_by_studio("MAPPA")
        assert records == []
        assert provider == "none"

    def test_anilist_graphql_error_after_tmdb_failure_degrades_gracefully(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        import tv_calendar.api.anime_seasons as anime_seasons
        from tv_calendar.infra.cache import invalidate_all

        def tmdb_boom(*a, **k):
            raise ConnectionError("TMDB down")
        def fake_post(url, json=None, **k):
            class R:
                status_code = 200
                def raise_for_status(self): pass
                def json(self):
                    return {"errors": [{"message": "bad query"}]}
            return R()
        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(tmdb_boom)}))
        monkeypatch.setattr(anime_seasons, "http", type("H", (), {"post": staticmethod(fake_post)}))
        invalidate_all()
        records, provider = anime_seasons.fetch_by_studio("Madhouse")
        assert records == []
        assert provider == "none"
