"""📊 Ratings window (Series Graph style) and the ➕ on Search Media results."""
from __future__ import annotations

import shutil
import subprocess

import dash_bootstrap_components as dbc
import pytest

from tv_calendar.api.imdb_ratings import EpisodeRating
from tv_calendar.callbacks import ratings as ratings_cb
from tv_calendar.callbacks import search as search_cb
from tv_calendar.domain import series_graph as sg
from tv_calendar.ui import page_flip
from tv_calendar.ui import series_graph as view
from tv_calendar.ui.assets_css import INDEX_CSS


def _walk(node):
    yield node
    kids = getattr(node, "children", None)
    for k in kids if isinstance(kids, (list, tuple)) else [kids]:
        if hasattr(k, "to_plotly_json"):
            yield from _walk(k)


def _props(node):
    return node.to_plotly_json()["props"]


# --- colour bands ---------------------------------------------------------------
@pytest.mark.parametrize("rating,label", [
    (9.9, "Absolute Cinema"), (9.7, "Absolute Cinema"), (9.66, "Absolute Cinema"),
    (9.64, "Awesome"), (9.0, "Awesome"), (8.96, "Awesome"),
    (8.94, "Great"), (8.0, "Great"), (7.5, "Good"), (7.0, "Good"),
    (6.9, "Average"), (6.0, "Average"), (5.4, "Bad"), (5.0, "Bad"),
    (4.94, "Garbage"), (1.0, "Garbage"),
])
def test_bands_match_series_graph(rating, label):
    assert sg.category(rating)[0] == label


def test_unrated_has_no_band():
    assert sg.category(None) is None
    assert sg.category("n/a") is None


def test_seven_bands_best_first():
    labels = [c[0] for c in sg.CATEGORIES]
    assert labels == ["Absolute Cinema", "Awesome", "Great", "Good", "Average", "Bad", "Garbage"]


@pytest.mark.parametrize("minutes,text", [
    (4232, "2d 22h 32m"), (310, "5h 10m"), (45, "45m"), (1440, "1d 0h 0m"), (0, ""), (None, ""),
])
def test_runtime_label(minutes, text):
    assert sg.runtime_label(minutes) == text


# --- data ---------------------------------------------------------------------------
@pytest.fixture
def fake_show(monkeypatch):
    sg.show_graph.cache_clear()
    calls = []

    def tmdb(path, **params):
        calls.append(path)
        if path == "/tv/7":
            return {"id": 7, "name": "Fake Show", "first_air_date": "2020-01-01",
                    "last_air_date": "2022-05-01", "status": "Ended",
                    "genres": [{"name": "Drama"}], "poster_path": "/p.jpg", "backdrop_path": "/b.jpg",
                    "vote_average": 8.46, "vote_count": 1200, "episode_run_time": [50],
                    "external_ids": {"imdb_id": "tt7"},
                    "seasons": [{"season_number": 0, "episode_count": 2},
                                {"season_number": 1, "episode_count": 2},
                                {"season_number": 2, "episode_count": 2}]}
        if path == "/tv/7/season/1":
            return {"episodes": [
                {"episode_number": 1, "name": "Pilot", "overview": "It begins.", "still_path": "/s.jpg",
                 "air_date": "2020-01-01", "runtime": 60, "vote_average": 8.0, "vote_count": 10},
                {"episode_number": 2, "name": "Two", "air_date": "2020-01-08", "runtime": None,
                 "vote_average": 0, "vote_count": 0},
            ]}
        if path == "/tv/7/season/2":
            return {"episodes": [
                {"episode_number": 1, "name": "Back", "air_date": "2022-04-01", "runtime": 40,
                 "vote_average": 9.1, "vote_count": 30},
                {"episode_number": 2, "name": "Future", "air_date": "2999-01-01"},
            ]}
        return None

    monkeypatch.setattr(sg, "_tmdb", tmdb)
    monkeypatch.setattr(sg, "omdb_title", lambda imdb_id: {"imdbRating": "8.9", "imdbVotes": "1,234,567"})
    monkeypatch.setattr(sg, "_imdb_lookup", lambda imdb_id, seasons: ({
        (1, 1): EpisodeRating(1, 1, 8.7, 5000, "tt71", "dataset"),
        (2, 1): EpisodeRating(2, 1, 9.75, 9000, "tt72", "dataset"),
    }, "dataset"))
    yield calls
    sg.show_graph.cache_clear()


def test_show_graph_builds_episodes_and_header(fake_show):
    g = sg.show_graph(7)
    assert "/tv/7/season/0" not in fake_show            # specials are left out
    assert g["title"] == "Fake Show" and g["years"] == "2020 - 2022"
    assert g["genres"] == ["Drama"] and g["poster"].endswith("/w342/p.jpg")
    assert g["imdb"] == {"rating": 8.9, "votes": 1234567}
    assert g["tmdb"] == {"rating": 8.5, "votes": 1200}
    assert g["seasons"] == [1, 2]
    keys = [(e["s"], e["e"]) for e in g["episodes"]]
    assert keys == [(1, 1), (1, 2), (2, 1)]              # the future episode isn't out yet
    pilot = g["episodes"][0]
    assert pilot["imdb"] == 8.7 and pilot["imdb_votes"] == 5000
    assert pilot["tmdb"] == 8.0 and pilot["tmdb_votes"] == 10
    assert pilot["still"].endswith("/w300/s.jpg") and pilot["overview"] == "It begins."
    two = g["episodes"][1]
    assert two["tmdb"] is None and two["imdb"] is None   # no votes = no rating
    assert two["runtime"] == 50                          # falls back to the show's runtime
    assert g["runtime"] == sg.runtime_label(60 + 50 + 40)


def test_season_averages(fake_show):
    g = sg.show_graph(7)
    assert sg.season_averages(g, "imdb") == {1: 8.7, 2: 9.8}
    assert sg.has_source(g, "imdb") and sg.has_source(g, "tmdb")


def test_ongoing_show_has_open_years():
    assert sg._years({"first_air_date": "2024-02-01", "last_air_date": "2026-01-01",
                      "status": "Returning Series"}) == "2024 - "
    assert sg._years({"first_air_date": "2024-02-01", "last_air_date": "2024-03-01",
                      "status": "Ended"}) == "2024"


def test_unknown_show_is_none(monkeypatch):
    sg.show_graph.cache_clear()
    monkeypatch.setattr(sg, "_tmdb", lambda path, **p: None)
    assert sg.show_graph(999999) is None
    sg.show_graph.cache_clear()


def test_index_build_respects_the_setting(monkeypatch):
    monkeypatch.setattr(sg.config, "IMDB_INDEX_AUTO_BUILD", False)
    monkeypatch.setattr(sg.imdb_ratings.dataset_index, "exists", lambda: False)
    started = []
    monkeypatch.setattr(sg.threading, "Thread", lambda *a, **k: started.append(1))
    assert sg.ensure_imdb_index() == "missing"
    assert not started


# --- the grid ---------------------------------------------------------------------
def test_grid_places_cells_and_colours(fake_show):
    g = sg.show_graph(7)
    root = view.show_view(g, "ready")
    nodes = list(_walk(root))
    cells = [n for n in nodes if "tvc-sg-cell" in (getattr(n, "className", "") or "")]
    assert len(cells) == 3
    first = _props(cells[0])
    assert first["style"]["--r"] == "2" and first["style"]["--c"] == "2"
    assert first["style"]["--bi"] == sg.category(8.7)[1]
    assert first["data-ri"] == "8.7" and first["data-vi"] == "5000"
    assert first["data-name"] == "Pilot" and first["data-s"] == "1" and first["data-e"] == "1"
    # row by row: S1E1, S2E1, then S1E2
    unrated = _props(cells[2])
    assert "--bi" not in unrated["style"] and unrated["data-ri"] == ""
    cinema = _props(cells[1])
    assert cinema["style"]["--bi"] == sg.CATEGORIES[0][2]          # 9.75 → Absolute Cinema
    avgs = [n for n in nodes if getattr(n, "className", "") == "tvc-sg-avg"]
    assert len(avgs) == 2 and _props(avgs[0])["style"]["--r"] == "4"
    heads = [n.children for n in nodes if "tvc-sg-head" in (getattr(n, "className", "") or "")]
    assert heads[:2] == ["S1", "S2"] and "E1" in heads and "E2" in heads and "AVG" in heads
    assert "tvc-sg--imdb" in root.className


def test_inverted_and_source_switch_are_css_only():
    css = view.SERIES_GRAPH_CSS
    assert ".tvc-sg--inv .tvc-sg-grid > * { grid-row: var(--c); grid-column: var(--r); }" in css
    assert ".tvc-sg--tmdb .tvc-sg-cell { background: var(--bt" in css


def test_show_without_imdb_starts_on_tmdb(fake_show, monkeypatch):
    g = sg.show_graph(7)
    for ep in g["episodes"]:
        ep["imdb"] = None
    root = view.show_view(g, "missing")
    assert "tvc-sg--tmdb" in root.className
    imdb_btn = next(n for n in _walk(root) if _props(n).get("data-sg-src") == "imdb")
    assert imdb_btn.disabled is True


def test_legend_lists_seven_bands():
    chips = [n for n in _walk(view._legend()) if getattr(n, "className", "") == "tvc-sg-chip"]
    assert len(chips) == 7


def test_movie_view_has_score_tiles():
    card = {"kind": "movie", "title": "Film", "years": "2021", "genres": ["Sci-Fi"], "poster": "",
            "backdrop": "", "runtime": "2h 35m", "overview": "Sand.",
            "imdb": {"rating": 8.0, "votes": 1000}, "tmdb": {"rating": 7.8, "votes": 50},
            "rotten": "83%", "metacritic": "74/100"}
    root = view.movie_view(card)
    labels = [n.children for n in _walk(root) if getattr(n, "className", "") == "tvc-sg-tile-label"]
    assert labels == ["IMDb", "TMDB", "Rotten Tomatoes", "Metacritic"]


# --- opening the window ---------------------------------------------------------
def test_render_messages(monkeypatch):
    assert "is a game" in ratings_cb.render("game", None, "Ember").children
    assert "Couldn't find" in ratings_cb.render("tv", None, "Nope").children


def test_render_tv_starts_the_index_and_shows_the_grid(fake_show, monkeypatch):
    monkeypatch.setattr(ratings_cb.sg, "ensure_imdb_index", lambda: "building")
    out = ratings_cb.render("tv", 7, "Fake Show")
    assert "tvc-sg" in out.className


# --- Search Media ➕ / 📊 -----------------------------------------------------------
def test_result_actions():
    tv = search_cb._result_actions({"search_index": 3, "show_name": "Severance", "media_type": "tv",
                                    "tmdb_id": 95396})
    assert tv[0].id == {"type": "add-show-button", "index": "search|3|Severance"}
    assert tv[0].children == "➕"
    assert tv[1].id == {"type": view.SHOW_BUTTON, "index": "tv|95396|Severance"}
    game = search_cb._result_actions({"search_index": 0, "show_name": "Ember", "media_type": "game"})
    assert len(game) == 1


@pytest.fixture
def no_watchlist(monkeypatch):
    class Empty:
        def __init__(self, *_):
            pass

        def find(self, *_):
            return None

    monkeypatch.setattr(search_cb, "WatchlistIndex", Empty)
    monkeypatch.setattr(search_cb, "load_current_data", lambda: None)


def test_search_plus_finds_its_result(no_watchlist):
    data = [{"show_name": "Other", "media_type": "tv", "tmdb_id": 1, "label": "x"},
            {"show_name": "Dune 2021", "name": "Dune", "media_type": "movie", "tmdb_id": 438631,
             "il_release_date": "2021-10-21", "icons": ["x"]}]
    msg, kind, entry = search_cb._search_entry("search|1|Dune", data)
    assert entry["show_name"] == "Dune" and entry["tmdb_id"] == 438631
    assert "icons" not in entry and entry["il_release_date"] == "2021-10-21"
    # the list changed since the cards were drawn: found by title instead
    msg, kind, entry = search_cb._search_entry("search|0|Dune", data)
    assert entry["tmdb_id"] == 438631
    msg, kind, entry = search_cb._search_entry("search|0|Gone", data)
    assert entry is None and kind == "error"


def test_search_plus_skips_what_is_already_tracked(monkeypatch):
    class Tracked:
        def __init__(self, *_):
            pass

        def find(self, *_):
            return {"Show": "Dune"}

    monkeypatch.setattr(search_cb, "WatchlistIndex", Tracked)
    monkeypatch.setattr(search_cb, "load_current_data", lambda: None)
    msg, kind, entry = search_cb._search_entry("search|0|Dune", [{"show_name": "Dune", "tmdb_id": 1}])
    assert entry is None and kind == "info" and "already" in msg


# --- page wiring -------------------------------------------------------------------
@pytest.fixture(scope="module")
def app_and_ids():
    from tv_calendar.app import create_app
    app = create_app(refresh_air_dates=False, defer_data=True)
    layout = app.layout() if callable(app.layout) else app.layout
    ids = {n.id: n for n in _walk(layout) if isinstance(getattr(n, "id", None), str)}
    return app, ids


def test_layout_has_the_window_and_no_search_box_buttons(app_and_ids):
    _, ids = app_and_ids
    assert ids["add-button"].style == {"display": "none"}
    assert "rating-button" not in ids          # 📊 on each result opens it
    m = ids[view.MODAL_ID]
    assert isinstance(m, dbc.Modal) and page_flip.STAGE_CLASS in m.class_name.split()
    assert view.CONTENT_ID in ids
    for old in ("ratings-panel", "overlay-div", "close-ratings-btn"):
        assert old not in ids


def test_window_is_a_card_flip_page():
    assert view.MODAL_ID in page_flip.EXTRA_WINDOWS
    assert view.MODAL_ID not in page_flip.STAGE_WINDOWS.values()
    assert '"extra": ["ratings-modal", "recap-modal"]' in page_flip.PAGE_FLIP_SCRIPT
    assert "C.extra" in page_flip.PAGE_FLIP_SCRIPT


def test_callback_opens_the_window(app_and_ids):
    app, _ = app_and_ids
    spec = next(v for k, v in app.callback_map.items() if f"{view.MODAL_ID}.is_open" in k)
    assert [i["id"] for i in spec["inputs"]] == [f'{{"index":["ALL"],"type":"{view.SHOW_BUTTON}"}}']
    assert "theme-toggle" not in str(spec)


def test_callback_ignores_redraws_and_opens_on_a_click(monkeypatch):
    import dash
    from dash._callback_context import context_value
    from dash._utils import AttributeDict

    app = dash.Dash(__name__)
    ratings_cb.register(app)
    fn = next(v for k, v in app.callback_map.items() if view.MODAL_ID in k)["callback"]
    monkeypatch.setattr(ratings_cb, "render", lambda kind, tmdb_id, title: (kind, tmdb_id, title))
    btn = {"type": view.SHOW_BUTTON, "index": "tv|1399|Game of Thrones"}

    def call(triggered):
        context_value.set(AttributeDict(triggered_inputs=triggered))
        return fn.__wrapped__([1])

    with pytest.raises(dash.exceptions.PreventUpdate):     # cards redrawn, nothing clicked
        call([{"prop_id": '{"index":"a","type":"x"}.n_clicks', "value": None},
              {"prop_id": '{"index":"b","type":"x"}.n_clicks', "value": None}])
    pid = '{"index":"tv|1399|Game of Thrones","type":"%s"}.n_clicks' % view.SHOW_BUTTON
    assert call([{"prop_id": pid, "value": 1}]) == (True, ("tv", 1399, "Game of Thrones"))


def test_css_and_script_in_page(app_and_ids):
    app, _ = app_and_ids
    assert view.SERIES_GRAPH_CSS in INDEX_CSS
    assert view.SERIES_GRAPH_SCRIPT in app.index_string
    assert "innerHTML" not in view.SERIES_GRAPH_SCRIPT


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("script", [view.SERIES_GRAPH_SCRIPT, page_flip.PAGE_FLIP_SCRIPT])
def test_scripts_parse(tmp_path, script):
    f = tmp_path / "s.js"
    f.write_text(script.removeprefix("<script>").removesuffix("</script>"), encoding="utf-8")
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
