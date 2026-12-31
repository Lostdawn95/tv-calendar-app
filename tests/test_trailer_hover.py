"""Trailer on hover: calendar entries carry a trailer ref, the server picks the
video, the popup script is in the page, and the widgets keep their ▶ buttons."""
from __future__ import annotations

import shutil
import subprocess
from datetime import date

import pytest

from tv_calendar.api import trailers, youtube
from tv_calendar.ui import calendar_view, trailer_hover
from tv_calendar.ui.assets_css import INDEX_CSS


# --- the ref each calendar entry carries --------------------------------------
def test_ref_for_a_movie_comes_from_its_tmdb_link():
    show = {"name": "Dune: Part Three", "link": "https://www.themoviedb.org/movie/1170608-dune"}
    assert calendar_view.trailer_ref(show, "movie") == "movie|1170608||Dune: Part Three"


def test_ref_for_a_tv_season_uses_the_episode_tmdb_id_and_season():
    show = {"name": "Daredevil: Born Again", "link": "https://www.imdb.com/title/tt1",
            "tmdb_id": "202555", "episode_label": "S02E01 ~ E02"}
    assert calendar_view.trailer_ref(show, "tv") == "tv|202555|2|Daredevil: Born Again"


def test_ref_for_anime_without_an_id_keeps_its_kind():
    show = {"name": "Black Clover", "link": "https://myanimelist.net/anime/1", "episode_label": "S02E13"}
    assert calendar_view.trailer_ref(show, "anime") == "anime||2|Black Clover"


def test_ref_for_a_game_drops_the_icon_and_never_uses_tmdb():
    show = {"name": "🎮 Ember Road", "link": "https://www.themoviedb.org/movie/5"}
    assert calendar_view.trailer_ref(show, "game") == "game|||Ember Road"


def test_ref_keeps_the_separator_out_of_titles():
    assert calendar_view.trailer_ref({"name": "A|B"}, "movie").endswith("|A B")


def test_calendar_entries_carry_the_ref():
    d = date(2026, 12, 7)
    schedule = {"Monday": {d: [
        {"name": "Show", "show_id": "s1", "link": "https://www.themoviedb.org/tv/42", 
         "checked": False, "episode_label": "S03E01", "media_type": "tv", "isAnime": "",
         "tooltip": "", "is_new_episode": False},
        {"name": "🎮 Game", "link": "https://store.steampowered.com/app/1", "is_game": True,
         "media_type": "game", "tooltip": "Game Release"},
    ]}}
    grid = calendar_view.create_calendar_grid(schedule, 31, 2026, 12)
    refs = []

    def walk(n):
        if hasattr(n, "to_plotly_json"):
            props = n.to_plotly_json().get("props", {})
            if "data-trailer" in props:
                refs.append(props["data-trailer"])
            kids = props.get("children")
            for k in kids if isinstance(kids, (list, tuple)) else [kids]:
                walk(k)
        elif isinstance(n, (list, tuple)):
            for k in n:
                walk(k)
    walk(grid)
    assert refs == ["tv|42|3|Show", "game|||Game"]


# --- picking the video ---------------------------------------------------------
def test_pick_trailer_prefers_a_trailer_that_names_the_title():
    results = [("a", "Some other show trailer"), ("b", "Ember Road - Gameplay"),
               ("c", "Ember Road Official Trailer")]
    assert youtube.pick_trailer(results, "Ember Road") == "c"


def test_pick_trailer_takes_a_named_video_when_no_trailer_is():
    assert youtube.pick_trailer([("x", "Unrelated"), ("b", "Ember Road reveal")], "Ember Road") == "b"


def test_pick_trailer_refuses_videos_that_dont_name_the_title():
    assert youtube.pick_trailer([("x", "Totally unrelated trailer")], "Ember Road") is None


@pytest.fixture
def fake_sources(monkeypatch):
    calls = {"tmdb": [], "search": []}
    tmdb = {}
    found = {}

    def tmdb_videos(path):
        calls["tmdb"].append(path)
        return [{"key": k, "type": "Trailer", "official": True, "iso_639_1": "en"}] if (k := tmdb.get(path)) else []

    def search(query, title):
        calls["search"].append(query)
        return found.get(query)

    monkeypatch.setattr(trailers, "_tmdb_videos", tmdb_videos)
    monkeypatch.setattr(trailers.youtube, "search_trailer_video", search)
    monkeypatch.setattr(trailers, "_on_youtube", lambda key: ("Studio", f"{key} | Official Trailer"))
    trailers.trailer_video.cache_clear()
    yield calls, tmdb, found
    trailers.trailer_video.cache_clear()


class _Resp:
    def __init__(self, status=200, data=None, text=""):
        self.status_code, self._data, self.text = status, data, text

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def test_a_later_season_plays_its_own_trailer(fake_sources):
    calls, tmdb, _ = fake_sources
    tmdb.update({"tv/7/season/2": "S2KEY", "tv/7": "SHOWKEY"})
    out = trailers.trailer_video("tv", 7, "Daredevil", 2)
    assert out == {"video": "S2KEY", "url": "https://www.youtube.com/watch?v=S2KEY"}


def test_a_later_season_without_its_own_trailer_falls_back_to_the_shows_official_one(fake_sources):
    calls, tmdb, found = fake_sources
    tmdb.update({"tv/7": "SHOWKEY"})
    found["Severance season 2 trailer"] = "SEARCHKEY"
    assert trailers.trailer_video("tv", 7, "Severance", 2)["video"] == "SHOWKEY"
    assert calls["search"] == []          # never a video from some other channel


def test_a_show_with_no_official_trailer_plays_nothing_and_offers_no_search(fake_sources):
    calls, _, found = fake_sources
    found["Severance season 2 trailer"] = "FANKEY"
    out = trailers.trailer_video("tv", 7, "Severance", 2)
    assert out["video"] is None and out["url"] == "" and calls["search"] == []
    assert out["note"] == "No official trailer yet"


def test_official_only_drops_fan_uploads(monkeypatch):
    from tv_calendar.infra import http
    monkeypatch.setattr(http, "get", lambda *a, **kw: _Resp(data={"results": [
        {"site": "YouTube", "key": "fan", "type": "Trailer", "official": False},
        {"site": "YouTube", "key": "concept", "type": "Trailer", "official": True,
         "name": "Secret Wars Trailer (Concept)"},
        {"site": "YouTube", "key": "studio", "type": "Teaser", "official": True},
    ]}))
    assert [v["key"] for v in trailers._tmdb_videos("movie/1")] == ["studio"]
    assert len(trailers._all_videos("movie/1")) == 3


def test_tmdb_not_answering_is_not_remembered_as_no_trailer(monkeypatch):
    from tv_calendar.infra import http

    def down(*a, **kw):
        raise OSError("offline")
    monkeypatch.setattr(http, "get", down)
    trailers.official_trailer.cache_clear()
    with pytest.raises(trailers.LookupFailed):
        trailers.official_trailer("movie", 1)
    assert trailers.official_trailers([("movie", 1, 0)]) == {}       # left out → ▶ checks on click
    assert trailers.find_official("movie", 1) is None
    trailers.official_trailer.cache_clear()


@pytest.mark.parametrize("text", [
    "AVENGERS 6: SECRET WARS – Teaser Trailer (2027) Concept", "Secret Wars Trailer (AI)",
    "Fan Made Trailer", "Doomsday Trailer Breakdown", "Screen Culture", "KH Studio", "AI generated trailer"])
def test_fan_made_videos_are_spotted(text):
    assert trailers.looks_fake(text)


@pytest.mark.parametrize("text", [
    "Avengers: Secret Wars | Official Trailer | Marvel Studios", "Dune: Part Three | Official Teaser",
    "Marvel Entertainment", "Netflix", "The Pitt Season 2 Trailer | Max"])
def test_real_trailers_pass(text):
    assert not trailers.looks_fake(text)


def test_videos_gone_from_youtube_or_from_a_fake_channel_are_skipped(monkeypatch):
    seen = {"gone": None, "fake": ("Screen Culture", "Secret Wars Official Trailer"),
            "real": ("Marvel Entertainment", "Official Trailer")}
    monkeypatch.setattr(trailers, "_on_youtube", lambda key: seen[key])
    vids = [{"key": k, "type": "Trailer", "official": True, "published_at": d}
            for k, d in (("gone", "2026-03"), ("fake", "2026-02"), ("real", "2026-01"))]
    assert trailers._best(vids) == "real"
    assert trailers._best(vids[:2]) is None


def test_youtube_not_answering_trusts_tmdb(monkeypatch):
    def down(key):
        raise trailers.LookupFailed(key)
    monkeypatch.setattr(trailers, "_on_youtube", down)
    assert trailers._best([{"key": "k", "type": "Trailer", "official": True}]) == "k"


def test_oembed_answers(monkeypatch):
    from tv_calendar.infra import http
    replies = {"ok": _Resp(data={"author_name": "Marvel Entertainment", "title": "Official Trailer"}),
               "gone": _Resp(404), "noembed": _Resp(401)}
    monkeypatch.setattr(http, "get", lambda url, params=None, **kw: replies[params["url"].rsplit("=", 1)[1]])
    trailers._on_youtube.cache_clear()
    assert trailers._on_youtube("ok") == ("Marvel Entertainment", "Official Trailer")
    assert trailers._on_youtube("gone") is None
    assert trailers._on_youtube("noembed") == ("", "")
    trailers._on_youtube.cache_clear()


def test_a_search_skips_fan_made_results(monkeypatch):
    import json as _json
    from tv_calendar.infra import http
    data = {"contents": [
        {"videoRenderer": {"videoId": "FAKE", "title": {"runs": [{"text": "Ember Road Trailer Concept"}]},
                           "ownerText": {"runs": [{"text": "Some Fan"}]}}},
        {"videoRenderer": {"videoId": "CULT", "title": {"runs": [{"text": "Ember Road Official Trailer"}]},
                           "ownerText": {"runs": [{"text": "Screen Culture"}]}}},
        {"videoRenderer": {"videoId": "REAL", "title": {"runs": [{"text": "Ember Road - Reveal Trailer"}]},
                           "ownerText": {"runs": [{"text": "Ember Games"}]}}},
    ]}
    monkeypatch.setattr(http, "get", lambda *a, **kw: _Resp(text=f"var ytInitialData = {_json.dumps(data)};"))
    youtube.search_trailer_video.cache_clear()
    assert youtube.search_trailer_video("Ember Road game trailer", "Ember Road") == "REAL"
    youtube.search_trailer_video.cache_clear()


def test_the_route_says_when_there_is_no_trailer(monkeypatch):
    import dash
    from tv_calendar.callbacks import trailer_links
    monkeypatch.setattr(trailer_links, "trailer_url", lambda kind, tid, title, season=0: None)
    app = dash.Dash(__name__)
    app.layout = dash.html.Div()
    trailer_links.register(app)
    r = app.server.test_client().get("/trailer/movie/1003598?title=Avengers:%20Secret%20Wars%20%3Cb%3E")
    page = r.get_data(as_text=True)
    assert r.status_code == 200 and "No official trailer for" in page
    assert "Avengers: Secret Wars &lt;b&gt;" in page and "<b>" not in page.split("<body>")[1].split("</h1>")[0]
    assert "official+trailer" in page                  # 'search anyway' is still there, opt-in


def test_radar_cards_without_a_trailer_say_so():
    from tv_calendar.api.screen_radar import ScreenEntry
    from tv_calendar.ui import screen_radar as ui
    e = ScreenEntry(id=1003598, media="movie", title="Avengers: Secret Wars", kind="movie", date="2027-12-15")
    k = ui.trailer_key(e)
    token = ui._TRAILERS.set({k: None})
    try:
        assert "No trailer yet" in str(ui._trailer(e)) and "href" not in str(ui._trailer(e, big=True))
    finally:
        ui._TRAILERS.reset(token)
    token = ui._TRAILERS.set({k: "ABC"})
    try:
        assert "https://www.youtube.com/watch?v=ABC" in str(ui._trailer(e))
    finally:
        ui._TRAILERS.reset(token)
    assert "/trailer/movie/1003598" in str(ui._trailer(e))   # not checked yet → the route checks on click


def test_anime_with_a_tmdb_id_keeps_its_own_lookup(monkeypatch):
    calls = []
    monkeypatch.setattr(trailers, "_all_videos",
                        lambda path: calls.append(path) or ([{"key": "SHOW", "type": "Trailer"}]
                                                            if path == "tv/9" else []))
    monkeypatch.setattr(trailers.youtube, "search_trailer_video",
                        lambda q, t: "S2SEARCH" if q == "Black Clover season 2 trailer" else None)
    trailers.trailer_video.cache_clear()
    assert trailers.trailer_video("anime", 9, "Black Clover", 2)["video"] == "S2SEARCH"
    trailers.trailer_video.cache_clear()
    trailers.trailer_video("anime-movie", 9, "Some Film", 0)
    assert calls[-1] == "movie/9"
    trailers.trailer_video.cache_clear()


def test_ref_for_anime_with_a_tmdb_id_stays_anime():
    show = {"name": "Dandadan", "tmdb_id": "240411", "episode_label": "S03E01", "media_type": "tv"}
    assert calendar_view.trailer_ref(show, "anime") == "anime|240411|3|Dandadan"
    film = {"name": "Dandadan Movie", "link": "https://www.themoviedb.org/movie/77", "media_type": "movie"}
    assert calendar_view.trailer_ref(film, "anime").startswith("anime-movie|77|")


def test_the_button_route_passes_a_later_season(monkeypatch):
    import dash
    from tv_calendar.callbacks import trailer_links
    seen = []
    monkeypatch.setattr(trailer_links, "trailer_url",
                        lambda kind, tid, title, season=0: seen.append(season) or "https://yt/x")
    app = dash.Dash(__name__)
    app.layout = dash.html.Div()
    trailer_links.register(app)
    client = app.server.test_client()
    assert trailers.trailer_href("tv", 5, "Show", 3) == "/trailer/tv/5?title=Show&season=3"
    client.get("/trailer/tv/5?title=Show&season=3")
    client.get("/trailer/tv/5?title=Show")
    assert seen == [3, 0]


def test_a_movie_uses_tmdb_and_no_search(fake_sources):
    calls, tmdb, _ = fake_sources
    tmdb["movie/5"] = "MKEY"
    assert trailers.trailer_video("movie", 5, "Film", 0)["video"] == "MKEY"
    assert calls["search"] == []


def test_a_game_searches_for_a_game_trailer(fake_sources):
    calls, _, found = fake_sources
    found["Ember Road game trailer"] = "GKEY"
    assert trailers.trailer_video("game", 0, "Ember Road", 0)["video"] == "GKEY"
    assert calls["tmdb"] == []


def test_nothing_found_links_a_youtube_search(fake_sources):
    out = trailers.trailer_video("anime", 0, "Obscure Show", 0)
    assert out["video"] is None
    assert out["url"].startswith("https://www.youtube.com/results?search_query=")


# --- the route ------------------------------------------------------------------
@pytest.fixture(scope="module")
def client():
    from tv_calendar.app import create_app
    return create_app(refresh_air_dates=False, defer_data=True).server.test_client()


def test_route_returns_the_video(client, monkeypatch):
    from tv_calendar.callbacks import trailer_links
    seen = {}

    def fake(kind, tmdb_id, title, season=0):
        seen.update(kind=kind, tmdb_id=tmdb_id, title=title, season=season)
        return {"video": "K", "url": "u"}
    monkeypatch.setattr(trailer_links, "trailer_video", fake)
    r = client.get("/trailer-video?kind=tv&id=42&season=2&title=Show")
    assert r.status_code == 200 and r.get_json() == {"video": "K", "url": "u"}
    assert seen == {"kind": "tv", "tmdb_id": 42, "title": "Show", "season": 2}


@pytest.mark.parametrize("query", ["kind=bad&title=x", "kind=tv&title=", "kind=tv"])
def test_route_rejects_bad_requests(client, query):
    assert client.get("/trailer-video?" + query).status_code == 400


def test_route_ignores_junk_ids_and_seasons(client, monkeypatch):
    from tv_calendar.callbacks import trailer_links
    seen = {}
    monkeypatch.setattr(trailer_links, "trailer_video",
                        lambda kind, tmdb_id, title, season=0: seen.update(i=tmdb_id, s=season) or {"video": None, "url": ""})
    client.get("/trailer-video?kind=tv&id=1;drop&season=500&title=x")
    assert seen == {"i": 0, "s": 0}


# --- page wiring -----------------------------------------------------------------
def test_popup_css_and_script_are_in_the_page():
    from tv_calendar.app import create_app
    app = create_app(refresh_air_dates=False, defer_data=True)
    assert trailer_hover.TRAILER_HOVER_CSS in INDEX_CSS
    assert trailer_hover.TRAILER_HOVER_SCRIPT in app.index_string


def test_setting_turns_it_off(monkeypatch):
    monkeypatch.setattr(trailer_hover.config, "HOVER_TRAILERS", False)
    assert trailer_hover.head_html() == ""


def test_popup_plays_muted_and_builds_text_safely():
    js = trailer_hover.TRAILER_HOVER_SCRIPT
    assert "autoplay=1&mute=1" in js
    assert "youtube-nocookie.com/embed/" in js
    assert "innerHTML" not in js              # titles go in as text, never markup
    assert "frame.textContent = '';" in js     # closing removes the video (stops it)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_script_parses(tmp_path):
    js = trailer_hover.TRAILER_HOVER_SCRIPT.removeprefix("<script>").removesuffix("</script>")
    f = tmp_path / "hover.js"
    f.write_text(js, encoding="utf-8")
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_widget_trailer_buttons_are_unchanged():
    from tv_calendar.ui.upcoming_movies import trailer_button
    a = trailer_button("movie", 123, "Film")
    assert a.children == "▶ Trailer"
    assert a.href == "/trailer/movie/123?title=Film"
    assert a.target == "_blank"
