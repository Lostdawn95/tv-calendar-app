"""Franchise discovery for the Upcoming Movies panel."""
from __future__ import annotations

from datetime import date

import pytest

from tv_calendar.api import franchises as fr
from tv_calendar.infra import cache, http

MARVEL = [
    {"id": 1, "title": "Avengers: Doomsday", "release_date": "2026-12-18", "popularity": 300},
    {"id": 2, "title": "Spider-Man: Brand New Day", "release_date": "2026-07-31", "popularity": 250},
]
DC = [
    {"id": 10, "title": "Supergirl", "release_date": "2026-06-26", "popularity": 200},
    {"id": 11, "title": "Clayface", "release_date": "2026-09-11", "popularity": 120},
]
POPULAR = [
    {"id": 20, "title": "Dune: Part Three", "release_date": "2026-12-18", "popularity": 400},
    {"id": 21, "title": "Fast X Part 2", "release_date": "2027-04-02", "popularity": 180},
    {"id": 22, "title": "The Brave and the Bold", "release_date": "2027-10-01", "popularity": 90},
]
TODAY = date(2026, 8, 14)


@pytest.fixture(autouse=True)
def _mock_tmdb(monkeypatch):
    def fake_get_json(url, params=None, default=None, **kwargs):
        params = params or {}
        if params.get("sort_by") == "popularity.desc":
            # The 🔥 big-releases query (major studios, ranked by popularity).
            return {"results": POPULAR, "total_pages": 1}
        selector = f"{params.get('with_companies', '')}{params.get('with_keywords', '')}"
        if selector:
            if any(t in selector for t in ("420", "7505", "180547")):
                return {"results": MARVEL, "total_pages": 1}
            if any(t in selector for t in ("429", "9993", "184898", "229266", "312528")):
                return {"results": DC, "total_pages": 1}
            return {"results": [], "total_pages": 1}
        return {"results": POPULAR, "total_pages": 1}

    monkeypatch.setattr(http, "get_json", fake_get_json)
    cache.invalidate_all()
    yield
    cache.invalidate_all()


def test_marvel_group_from_company_metadata():
    grouped = fr.fetch_grouped_upcoming(["marvel"], today=TODAY)
    titles = [m.title for m in grouped["marvel"]]
    assert "Avengers: Doomsday" in titles
    assert "Spider-Man: Brand New Day" in titles


def test_dc_group_from_company_metadata():
    grouped = fr.fetch_grouped_upcoming(["dc"], today=TODAY)
    titles = [m.title for m in grouped["dc"]]
    assert "Supergirl" in titles and "Clayface" in titles


def test_title_token_safety_net_catches_missed_films():
    """'The Brave and the Bold' has no DC token in its studio result, but the
    curated title list must still place it in DC."""
    grouped = fr.fetch_grouped_upcoming(["dc"], today=TODAY)
    assert "The Brave and the Bold" in [m.title for m in grouped["dc"]]


def test_results_sorted_by_release_date():
    grouped = fr.fetch_grouped_upcoming(["marvel"], today=TODAY)
    dates = [m.release_date for m in grouped["marvel"]]
    assert dates == sorted(dates)


def test_anticipated_excludes_already_claimed():
    grouped = fr.fetch_grouped_upcoming(["dc", "anticipated"], today=TODAY)
    anticipated = [m.title for m in grouped.get("anticipated", [])]
    assert "The Brave and the Bold" not in anticipated
    assert "Dune: Part Three" in anticipated


def test_classify_by_title():
    movie = fr.UpcomingMovie(tmdb_id=1, title="Fast X Part 2", release_date=None)
    assert "action" in fr.classify(movie)


def test_display_date_and_tba():
    dated = fr.UpcomingMovie(tmdb_id=1, title="X", release_date=date(2027, 7, 1))
    undated = fr.UpcomingMovie(tmdb_id=2, title="Y", release_date=None)
    assert "2027" in dated.display_date
    assert undated.display_date == "Date TBA"
    assert undated.year == "TBA"


# --- search channel (finds announced sequels /discover misses) ---------------
SEARCH_RESULTS = {
    "Batman": [
        {"id": 50, "title": "The Batman Part II", "release_date": "2027-10-01", "popularity": 7.7},
        {"id": 51, "title": "Batman Begins", "release_date": "2005-06-15", "popularity": 30},   # past
        {"id": 60, "title": "Some Random Movie", "release_date": "2027-01-01", "popularity": 5},  # unrelated
        {"id": 61, "title": "Batman: Gotham Knight (Fan-Film)", "release_date": "2027-02-01",
         "popularity": 3},                                                                   # fan film
        {"id": 62, "title": "Batman Rises Again", "release_date": "2027-03-01",
         "popularity": 0.2},                                                                 # placeholder
    ],
    "Superman": [
        {"id": 52, "title": "Superman: Man of Tomorrow", "release_date": "2027-07-09", "popularity": 6.7},
    ],
}


@pytest.fixture
def _mock_search(monkeypatch):
    def fake_get_json(url, params=None, default=None, **kwargs):
        params = params or {}
        if "/search/movie" in url:
            return {"results": SEARCH_RESULTS.get(params.get("query"), []), "total_pages": 1}
        selector = f"{params.get('with_companies', '')}{params.get('with_keywords', '')}"
        if (selector and params.get("sort_by") != "popularity.desc"
                and any(t in selector for t in ("429", "9993", "184898", "229266", "312528"))):
            return {"results": DC, "total_pages": 1}
        return {"results": [], "total_pages": 1}

    monkeypatch.setattr(http, "get_json", fake_get_json)
    cache.invalidate_all()
    yield
    cache.invalidate_all()


def test_search_finds_announced_sequels(_mock_search):
    """Regression: The Batman Part II / Man of Tomorrow were missing because
    they carry no studio company id and don't rank in the popular list."""
    grouped = fr.fetch_grouped_upcoming(["dc"], today=TODAY)
    titles = [m.title for m in grouped["dc"]]
    assert "The Batman Part II" in titles
    assert "Superman: Man of Tomorrow" in titles


def test_search_excludes_past_releases(_mock_search):
    grouped = fr.fetch_grouped_upcoming(["dc"], today=TODAY)
    assert "Batman Begins" not in [m.title for m in grouped["dc"]]


def test_search_rejects_unrelated_hits(_mock_search):
    """Searching 'Batman' must not drag in films that fail the token check."""
    grouped = fr.fetch_grouped_upcoming(["dc"], today=TODAY)
    assert "Some Random Movie" not in [m.title for m in grouped["dc"]]


def test_search_drops_fan_films_and_near_zero_popularity(_mock_search):
    titles = [m.title for m in fr.fetch_grouped_upcoming(["dc"], today=TODAY)["dc"]]
    assert "Batman: Gotham Knight (Fan-Film)" not in titles
    assert "Batman Rises Again" not in titles


# --- general studios (New Line, Amblin, Lucasfilm) ---------------------------
NEW_LINE_SLATE = [
    {"id": 70, "title": "The Lord of the Rings: The Hunt for Gollum", "release_date": "2027-12-15",
     "popularity": 24.9},
    {"id": 71, "title": "The Conjuring: First Communion", "release_date": "2027-09-09", "popularity": 2.6},
    {"id": 72, "title": "Final Destination 7", "release_date": "2028-05-11", "popularity": 1.0},
]
AMBLIN_SLATE = [{"id": 80, "title": "Gremlins 3", "release_date": "2028-10-05", "popularity": 2.0}]


@pytest.fixture
def _mock_studios(monkeypatch):
    def fake_get_json(url, params=None, default=None, **kwargs):
        params = params or {}
        if "/search/movie" in url or params.get("sort_by") == "popularity.desc":
            return {"results": [], "total_pages": 1}
        if params.get("with_companies") == str(fr.NEW_LINE):
            return {"results": NEW_LINE_SLATE, "total_pages": 1}
        if params.get("with_companies") == str(fr.AMBLIN):
            return {"results": AMBLIN_SLATE, "total_pages": 1}
        return {"results": [], "total_pages": 1}

    monkeypatch.setattr(http, "get_json", fake_get_json)
    cache.invalidate_all()
    yield
    cache.invalidate_all()


def test_general_studio_films_need_a_franchise_title(_mock_studios):
    """Regression: 💍 LOTR listed New Line's whole slate (The Conjuring, Final
    Destination, ...) next to the one Middle-earth film; 🦖 Jurassic listed
    Amblin's Gremlins 3."""
    grouped = fr.fetch_grouped_upcoming(["middleearth", "jurassic"], today=TODAY)
    assert [m.title for m in grouped["middleearth"]] == ["The Lord of the Rings: The Hunt for Gollum"]
    assert "jurassic" not in grouped


def test_exclusive_studios_still_count_without_a_token():
    """Marvel Studios / DC Studios films belong there whatever their title."""
    assert fr.FRANCHISES["marvel"].companies_exclusive and fr.FRANCHISES["dc"].companies_exclusive
    for key in ("starwars", "middleearth", "jurassic"):
        assert not fr.FRANCHISES[key].companies_exclusive, key


@pytest.mark.parametrize("title, key, expected", [
    ("Voltron", "action", False),                  # "tron" inside a word
    ("Hong Kong Nights", "action", False),         # "kong" inside "Hong Kong"
    ("Tron: Ares", "action", True),
    ("Godzilla x Kong: Supernova", "action", True),
    ("Fast Forever", "action", True),
    ("Blade Runner 2099", "marvel", False),        # excluded phrase
    ("Blade", "marvel", True),
    ("The Author", "marvel", False),               # "thor" inside a word
    ("Penguins of Madagascar 2", "dc", False),
])
def test_tokens_match_whole_words(title, key, expected):
    movie = fr.UpcomingMovie(tmdb_id=1, title=title, release_date=None)
    assert (key in fr.classify(movie, [fr.FRANCHISES[key]])) is expected


def test_dc_studios_company_id_is_the_real_one():
    """TMDB files Gunn's DC Studios under 184898. The old 128064 matched
    nothing, so 'Man of Tomorrow' (titled without 'Superman') went missing."""
    assert fr.DC_STUDIOS == 184898
    assert 184898 in fr.FRANCHISES["dc"].companies
    assert fr.KW_DCU in fr.FRANCHISES["dc"].keywords


def test_big_releases_query_is_limited_to_major_studios(monkeypatch):
    seen = {}

    def fake_get_json(url, params=None, default=None, **kwargs):
        seen.update(params or {})
        return {"results": [], "total_pages": 1}

    monkeypatch.setattr(http, "get_json", fake_get_json)
    cache.invalidate_all()
    fr.fetch_top_anticipated(today=TODAY, pages=1)
    studios = set(seen["with_companies"].split("|"))
    assert {"420", "174", "33", "4", "184898"} <= studios     # Marvel, WB, Universal, Paramount, DC
    assert seen["primary_release_date.gte"] == TODAY.isoformat()


def test_dc_tokens_cover_known_titles():
    for title in ("The Batman Part II", "Superman: Man of Tomorrow", "Man of Tomorrow",
                  "Sgt. Rock", "Dynamic Duo", "Clayface"):
        movie = fr.UpcomingMovie(tmdb_id=1, title=title, release_date=None)
        assert "dc" in fr.classify(movie, [fr.FRANCHISES["dc"]]), title
