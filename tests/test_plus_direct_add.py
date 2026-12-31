"""➕ on the Upcoming TV Shows / Upcoming Movies cards adds straight to the
calendar. Before, it only copied the title into the search box and Add still
had to be pressed. These tests cover how a ➕ id becomes the entry the Add flow
writes, and the guard against adding a title twice."""
from __future__ import annotations

import pandas as pd
import pytest

from tv_calendar.callbacks import search


@pytest.fixture
def empty_calendar(monkeypatch):
    monkeypatch.setattr(search, "load_current_data", lambda: pd.DataFrame())


def test_movie_plus_builds_a_movie_entry_with_its_release_date(empty_calendar, monkeypatch):
    import tv_calendar.domain.schedule as schedule
    monkeypatch.setattr(schedule, "fetch_movie_release_date", lambda tid: "2027-07-09")

    msg, _, entry = search._entry_from_plus("movie|1234|Man of Tomorrow")

    assert msg == ""
    assert entry == {"show_name": "Man of Tomorrow", "media_type": "movie", "tmdb_id": 1234,
                     "is_anime": False, "raw_release_date": "2027-07-09",
                     "url": "https://www.themoviedb.org/movie/1234"}


def test_tv_plus_builds_a_tv_entry_and_checks_anime(empty_calendar, monkeypatch):
    import tv_calendar.api.tmdb as tmdb
    monkeypatch.setattr(tmdb, "is_anime_show", lambda tid, kind: False)

    _, _, entry = search._entry_from_plus("tv|99|Some Show | With Pipe")

    assert entry == {"show_name": "Some Show | With Pipe", "media_type": "tv",
                     "tmdb_id": 99, "is_anime": False}


def test_anime_plus_resolves_the_tmdb_id_by_title(empty_calendar, monkeypatch):
    monkeypatch.setattr(search.http, "get_json", lambda url, params=None, **kw: {"results": [
        {"id": 1, "genre_ids": [18]}, {"id": 555, "genre_ids": [16]}]})

    _, _, entry = search._entry_from_plus("anime||Frieren")

    assert entry == {"show_name": "Frieren", "media_type": "tv", "tmdb_id": 555, "is_anime": True}


def test_anime_plus_searches_the_show_not_the_mal_season_and_saves_tmdbs_name(empty_calendar, monkeypatch):
    queries = []

    def fake(url, params=None, **kw):
        queries.append(params["query"])
        return {"results": [{"id": 240411, "name": "DAN DA DAN", "genre_ids": [16]}]}

    monkeypatch.setattr(search.http, "get_json", fake)

    _, _, entry = search._entry_from_plus("anime||Dandadan 3rd Season NEW!")

    assert queries == ["Dandadan"]
    assert entry["show_name"] == "DAN DA DAN" and entry["tmdb_id"] == 240411


def test_anime_plus_takes_the_mal_link_from_the_card_not_jikan(empty_calendar, monkeypatch):
    monkeypatch.setattr(search.http, "get_json", lambda *a, **kw: {
        "results": [{"id": 207784, "name": "Delicious in Dungeon", "genre_ids": [16]}]})

    _, _, entry = search._entry_from_plus("anime|52701|Dungeon Meshi Season 2 NEW!")

    assert entry["mal_url"] == "https://myanimelist.net/anime/52701"
    assert entry["tmdb_id"] == 207784


def test_mal_card_id_is_read_from_its_url():
    from tv_calendar.callbacks.tvshows import _mal_id
    assert _mal_id("https://myanimelist.net/anime/52701/Dungeon_Meshi_2nd_Season") == "52701"
    assert _mal_id("https://anilist.co/anime/1") == "" and _mal_id(None) == ""


@pytest.mark.parametrize("mal, query", [
    ("Dandadan 3rd Season NEW!", "Dandadan"),
    ("Jujutsu Kaisen: The Culling Game Part 1", "Jujutsu Kaisen: The Culling Game"),
    ("Sousou no Frieren 2nd Season", "Sousou no Frieren"),
    ("Oshi no Ko Season 3", "Oshi no Ko"),
    ("Re:Zero", "Re:Zero"),
])
def test_anime_search_query_drops_season_markers(mal, query):
    assert search._anime_search_query(mal) == query


def test_anime_plus_explains_when_tmdb_has_no_match(empty_calendar, monkeypatch):
    monkeypatch.setattr(search.http, "get_json", lambda *a, **kw: {"results": []})

    msg, kind, entry = search._entry_from_plus("anime||Nothing Like This")

    assert entry is None and kind == "error" and "Search Media" in msg


def test_title_already_on_the_calendar_is_not_added_again(monkeypatch):
    monkeypatch.setattr(search, "load_current_data", lambda: pd.DataFrame(
        [{"Name": "Man of Tomorrow", "Show ID": 1234, "Watched": ""}]))

    msg, kind, entry = search._entry_from_plus("movie|1234|Man of Tomorrow")

    assert entry is None and kind == "info" and "already on your calendar" in msg


def test_malformed_index_is_an_error_not_a_crash(empty_calendar):
    msg, kind, entry = search._entry_from_plus("1234-Old Format")
    assert entry is None and kind == "error"
