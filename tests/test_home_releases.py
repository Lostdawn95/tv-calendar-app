"""📀 Home Releases (digital + DVD/Blu-ray dates) and ▶ Trailer links."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from tv_calendar.api import home_releases as hr
from tv_calendar.api import trailers
from tv_calendar.infra import cache, http

TODAY = date(2026, 12, 20)


@pytest.fixture(autouse=True)
def _fresh_cache():
    cache.invalidate_all()
    yield
    cache.invalidate_all()


def _film(tid, title, digital=None, physical=None, pop=10.0):
    return hr.HomeRelease(tmdb_id=tid, title=title, popularity=pop, digital=digital, physical=physical)


def test_release_dates_reads_us_digital_and_physical_with_notes(monkeypatch):
    monkeypatch.setattr(http, "get_json", lambda url, params=None, **kw: {"results": [
        {"iso_3166_1": "GB", "release_dates": [{"type": 5, "release_date": "2026-12-01T00:00:00.000Z"}]},
        {"iso_3166_1": "US", "release_dates": [
            {"type": 3, "release_date": "2026-10-23T00:00:00.000Z", "note": ""},
            {"type": 4, "release_date": "2026-12-29T00:00:00.000Z", "note": "Netflix"},
            {"type": 4, "release_date": "2026-12-08T00:00:00.000Z", "note": ""},
            {"type": 5, "release_date": "2027-01-12T00:00:00.000Z", "note": "4K Ultra HD / Blu-ray / DVD"},
        ]},
    ]})
    found = hr.release_dates(1400940)
    assert found["theatrical"] == date(2026, 10, 23)
    assert found["digital"] == (date(2026, 12, 8), "")            # earliest digital wins
    assert found["physical"] == (date(2027, 1, 12), "4K Ultra HD / Blu-ray / DVD")


def test_select_coming_soon_vs_just_out_and_formats():
    films = [
        _film(1, "Out Last Week", digital=date(2026, 12, 13)),
        _film(2, "Disc Next Month", digital=date(2026, 12, 1), physical=date(2027, 1, 12)),
        _film(3, "Digital Next Week", digital=date(2026, 12, 27)),
    ]
    both = ["digital", "physical"]
    coming = hr.select(films, ["upcoming", *both], TODAY)
    assert [(m.title, d) for m, d in coming] == [("Digital Next Week", date(2026, 12, 27)),
                                                 ("Disc Next Month", date(2027, 1, 12))]
    just_out = hr.select(films, ["recent", *both], TODAY)
    assert [m.title for m, _ in just_out] == ["Disc Next Month", "Out Last Week"]   # Dec 1, then Dec 13
    discs = hr.select(films, ["upcoming", "physical"], TODAY)
    assert [m.title for m, _ in discs] == ["Disc Next Month"]
    everything = ["upcoming", "recent", *both]
    assert [m.title for m, _ in hr.select(films, everything, TODAY, query="disc")] == ["Disc Next Month"]


@pytest.mark.parametrize("selected", [[], None, ["digital", "physical"], ["physical"]])
def test_no_period_lit_shows_nothing(selected):
    """Regression: with every button off the widget still listed every release."""
    films = [_film(1, "Any", digital=date(2026, 12, 27), physical=date(2026, 12, 10))]
    assert hr.select(films, selected, TODAY) == []


def test_coming_soon_alone_shows_both_formats():
    """Regression: with formats strict, 📅 alone showed nothing. Format
    buttons only narrow; none lit = both."""
    films = [_film(1, "Digital Soon", digital=date(2026, 12, 27)),
             _film(2, "Disc Soon", physical=date(2027, 1, 5))]
    assert [m.title for m, _ in hr.select(films, ["upcoming"], TODAY)] == ["Digital Soon", "Disc Soon"]
    assert [m.title for m, _ in hr.select(films, ["upcoming", "digital"], TODAY)] == ["Digital Soon"]


def test_hint_only_when_no_period_is_lit():
    from tv_calendar.callbacks.home_releases import _missing_choice
    assert "Coming soon" in _missing_choice([]) and "Coming soon" in _missing_choice(["physical"])
    assert _missing_choice(["upcoming"]) == "" and _missing_choice(["recent", "physical"]) == ""


def test_plus_adds_a_separate_home_release_row_on_the_card_date(monkeypatch):
    from tv_calendar.callbacks import search
    monkeypatch.setattr(search, "load_current_data", lambda: pd.DataFrame(
        [{"Name": "Clayface", "Show ID": "movie-1400940", "TMDB ID": 1400940, "Watched": ""}]))

    msg, _, entry = search._entry_from_plus("home|1400940@2027-01-12|Clayface")

    # The cinema row exists, but the home release is a row of its own.
    assert msg == "" and entry["show_name"] == "Clayface (Home Release)"
    assert entry["raw_release_date"] == "2027-01-12" and entry["media_type"] == "movie"


def test_plus_refuses_a_second_home_release_row(monkeypatch):
    from tv_calendar.callbacks import search
    monkeypatch.setattr(search, "load_current_data", lambda: pd.DataFrame(
        [{"Name": "Clayface (Home Release)", "Show ID": "movie-1400940-2", "Watched": ""}]))
    msg, kind, entry = search._entry_from_plus("home|1400940@2027-01-12|Clayface")
    assert entry is None and kind == "info" and "already on your calendar" in msg


def test_home_card_carries_its_date_in_the_plus_id_and_a_trailer_link():
    from tv_calendar.domain.watchlist import WatchlistIndex
    from tv_calendar.ui.home_releases import build_home_release_cards
    film = _film(1400940, "Clayface", digital=date(2026, 12, 8), physical=date(2027, 1, 12))
    html_json = str(build_home_release_cards([(film, date(2027, 1, 12))], False,
                                             WatchlistIndex(None), today=TODAY).to_plotly_json())
    assert "'index': 'home|1400940@2027-01-12|Clayface'" in html_json
    assert "/trailer/movie/1400940?title=Clayface" in html_json
    assert "DVD / BLU-RAY" in html_json and "DIGITAL" in html_json


# --- trailers -----------------------------------------------------------------

class _Resp:
    def __init__(self, data, status=200):
        self._data, self.status_code = data, status

    def json(self):
        return self._data

    def raise_for_status(self):
        pass


def _fake_get(videos):
    def get(url, params=None, **kw):
        if "oembed" in url:
            return _Resp({"author_name": "Studio", "title": "Official Trailer"})
        return _Resp({"results": videos})
    return get


def test_trailer_prefers_official_english_trailer(monkeypatch):
    monkeypatch.setattr(http, "get", _fake_get([
        {"site": "YouTube", "key": "teaser", "type": "Teaser", "official": True, "iso_639_1": "en"},
        {"site": "YouTube", "key": "fan", "type": "Trailer", "official": False, "iso_639_1": "en"},
        {"site": "YouTube", "key": "best", "type": "Trailer", "official": True, "iso_639_1": "en",
         "published_at": "2026-06-01"},
        {"site": "Vimeo", "key": "vimeo", "type": "Trailer", "official": True, "iso_639_1": "en"},
    ]))
    assert trailers.trailer_url("movie", 1, "X") == "https://www.youtube.com/watch?v=best"


def test_no_official_trailer_means_no_link(monkeypatch):
    monkeypatch.setattr(http, "get", _fake_get([
        {"site": "YouTube", "key": "fan", "type": "Trailer", "official": False, "iso_639_1": "en"}]))
    assert trailers.trailer_url("tv", 2, "Some Show") is None      # the route shows "no trailer yet"
    # MAL cards (no TMDB id) link straight to the search.
    assert trailers.trailer_href("anime", None, "Frieren").startswith("https://www.youtube.com/results")


def test_trailer_route_redirects(monkeypatch):
    import dash
    from tv_calendar.callbacks import trailer_links
    monkeypatch.setattr(trailer_links, "trailer_url", lambda kind, tid, title: f"https://yt/{kind}/{tid}")
    app = dash.Dash(__name__)
    app.layout = dash.html.Div()
    trailer_links.register(app)
    app.server.testing = True
    res = app.server.test_client().get("/trailer/movie/42?title=Dune")
    assert res.status_code == 302 and res.headers["Location"] == "https://yt/movie/42"
