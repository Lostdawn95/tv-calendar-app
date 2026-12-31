"""🇮🇱 Israeli release dates from Planet cinemas: parsing the feeds, matching
titles (version tags, re-releases, years) and the chip on film cards."""
from __future__ import annotations

from datetime import date

import pytest

from tv_calendar import config
from tv_calendar.api import planet

FILMS = {"films": [
    {"name": "Avengers: Doomsday", "releaseDate": "2026-12-17T00:00:00", "link": "https://planet/doomsday"},
    {"name": "Avengers: Doomsday", "releaseDate": "2027-01-07T00:00:00", "link": "https://planet/doomsday-2"},
    {"name": "Dune: Part Three RU", "releaseDate": "2026-12-20T00:00:00"},
    {"name": "Dune: Part Three", "releaseDate": "2026-12-15T00:00:00", "link": "https://planet/dune"},
    {"name": "The Angry Birds movie 3", "releaseDate": "2026-12-24T00:00:00"},
    {"name": "Hager (Land)", "releaseDate": "2026-11-16T00:00:00"},
    {"name": "גירושים: סיפור אהבה", "releaseDate": "2026-12-24T00:00:00"},
    {"name": "Broken", "releaseDate": "not a date"},
]}
POSTERS = {"posters": [
    {"featureTitle": "Spider-Man: Brand New Day RE", "dateStarted": "2027-01-28T00:00:00"},
    {"featureTitle": "Star Wars (50 annniversary)", "dateStarted": "2027-02-18T00:00:00"},
    {"featureTitle": "Spider-Man: Beyond The Spider-Verse", "dateStarted": "2027-06-17T00:00:00",
     "url": "https://planet/spiderverse"},
]}


@pytest.fixture
def feeds(monkeypatch):
    monkeypatch.setattr(config, "PLANET_DATES", True, raising=False)
    calls = []

    def get(path):
        calls.append(path)
        return FILMS if "films/until" in path else POSTERS if "coming-soon" in path else {"posters": []}
    monkeypatch.setattr(planet, "_get", get)
    planet.fetch_index.cache_clear()
    yield calls
    planet.fetch_index.cache_clear()


def test_earliest_date_of_the_film_itself(feeds):
    assert planet.israel_release("Avengers: Doomsday", 2026).day == date(2026, 12, 17)
    dune = planet.israel_release("Dune: Part Three", 2026)
    assert dune.day == date(2026, 12, 15) and dune.url == "https://planet/dune"   # not the RU copy's
    assert planet.israel_release("The Angry Birds Movie 3", 2026).day == date(2026, 12, 24)
    assert planet.israel_release("Spider-Man: Beyond the Spider-Verse", 2027).day == date(2027, 6, 17)
    assert planet.israel_release("Hager").day == date(2026, 11, 16)               # "(Land)" dropped


def test_re_releases_and_other_years_dont_count(feeds):
    assert planet.israel_release("Spider-Man: Brand New Day", 2026) is None
    assert planet.israel_release("Star Wars", 1977) is None
    assert planet.israel_release("Avengers: Doomsday", 2019) is None     # same name, another film
    assert planet.israel_release("Avengers: Secret Wars", 2027) is None  # not at Planet yet


def test_a_title_can_match_by_its_other_name(feeds):
    assert planet.israel_release("Some Japanese Title", 2026, "Dune: Part Three").day == date(2026, 12, 15)


def test_switch_and_outages(feeds, monkeypatch):
    monkeypatch.setattr(config, "PLANET_DATES", False, raising=False)
    assert planet.israel_release("Avengers: Doomsday", 2026) is None and feeds == []
    monkeypatch.setattr(config, "PLANET_DATES", True, raising=False)

    def down(path):
        raise OSError("offline")
    monkeypatch.setattr(planet, "_get", down)
    planet.fetch_index.cache_clear()
    with pytest.raises(RuntimeError):
        planet.fetch_index()                       # not cached as "no dates"
    assert planet.israel_release("Avengers: Doomsday", 2026) is None


def test_version_tags_and_keys():
    assert planet.keys_for("Dune: Part Three RU") == ["dune part three"]
    assert planet.keys_for("Avatar 3D IMAX") == ["avatar"]
    assert planet.keys_for("The Wedding Entertainer (The Tale of Moishe Badhan)") == [
        "wedding entertainer the tale of moishe badhan", "wedding entertainer", "tale of moishe badhan"]
    assert planet.is_rerelease("Spider-Man: Brand New Day RE")
    assert planet.is_rerelease("Star Wars (50 annniversary)")
    assert not planet.is_rerelease("Return to Silent Hill")


def test_chip_links_to_planet_and_says_when(feeds):
    from tv_calendar.ui import israel
    c = israel.chip_for("Avengers: Doomsday", 2026)
    s = str(c)
    assert "https://planet/doomsday" in s and "Dec 17" in s and "tvc-il" in s and "(Planet)" in s
    assert israel.chip_for("Avengers: Secret Wars", 2027) is None
    assert israel.FLAG.startswith("data:image/svg+xml")


def test_chips_on_film_cards(feeds):
    from tv_calendar.api.franchises import UpcomingMovie
    from tv_calendar.api.screen_radar import ScreenEntry
    from tv_calendar.domain.watchlist import WatchlistIndex
    from tv_calendar.ui import screen_radar, upcoming_movies
    wl = WatchlistIndex(None)
    e = ScreenEntry(id=1, media="movie", title="Avengers: Doomsday", kind="movie", date="2026-12-18")
    assert "tvc-il" in str(screen_radar.poster_card(e, date(2026, 12, 1), wl))
    assert "tvc-il" in str(screen_radar.spotlight(e, "Most awaited", date(2026, 12, 1), wl))
    assert "Dec 17" in str(screen_radar.trending_row(e, 1, date(2026, 12, 1), wl))
    show = ScreenEntry(id=2, media="tv", title="Avengers: Doomsday", kind="season", date="2026-12-18")
    assert "tvc-il" not in str(screen_radar.poster_card(show, date(2026, 12, 1), wl))   # films only
    m = UpcomingMovie(tmdb_id=1, title="Dune: Part Three", release_date=date(2026, 12, 18))
    out = str(upcoming_movies._movie_card(1, m, ["marvel"], date(2026, 12, 1), False, wl))
    assert "tvc-il" in out and "Dec 15" in out


def test_css_is_in_the_page():
    from tv_calendar.ui.assets_css import INDEX_CSS
    from tv_calendar.ui.israel import ISRAEL_CSS
    assert ISRAEL_CSS in INDEX_CSS
