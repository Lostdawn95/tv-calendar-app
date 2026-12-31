"""🔍 Search as you type: the local IMDb title index, merging its prefix hits
with TMDB's word search, 🍅 scores filled in after the results, and the RT
scorecard parser."""
from __future__ import annotations

import pytest

from tv_calendar.api import title_index as ti

RATINGS = [
    ["tt1", "8.4", "1500000"],   # Naruto: Shippuden
    ["tt2", "8.4", "130000"],    # Naruto
    ["tt3", "6.0", "10"],        # too few votes
    ["tt4", "9.5", "2200000"],   # Breaking Bad
    ["tt5", "7.0", "5000"],      # a movie
    ["tt6", "7.0", "9000"],      # adult: left out
    ["tt7", "7.0", "9000"],      # a video game: left out
    ["tt8", "7.0", "900"],       # Naruto movie
]
BASICS = [
    ["tt1", "tvSeries", "Naruto: Shippuden", "Naruto: Shippûden", "0", "2007"],
    ["tt2", "tvSeries", "Naruto", "Naruto", "0", "2002"],
    ["tt3", "tvSeries", "Naruto Obscure", "Naruto Obscure", "0", "2020"],
    ["tt4", "tvSeries", "Breaking Bad", "Breaking Bad", "0", "2008"],
    ["tt5", "movie", "Dune", "Dune", "0", "2021"],
    ["tt6", "movie", "Naruto X", "Naruto X", "1", "2001"],
    ["tt7", "videoGame", "Naruto Game", "Naruto Game", "0", "2003"],
    ["tt8", "movie", "Naruto the Movie", "Naruto the Movie", "0", "2004"],
]


@pytest.fixture
def index(tmp_path, monkeypatch):
    path = str(tmp_path / "titles.sqlite")
    monkeypatch.setattr(ti.config, "SEARCH_TITLE_INDEX", True, raising=False)
    monkeypatch.setattr(ti.config, "TITLE_INDEX_FILE", path, raising=False)
    ti.build(path, ratings=RATINGS, basics=BASICS)
    return path


def test_rows_keep_known_movies_and_series_only():
    rows = list(ti.rows_from(RATINGS, BASICS, min_votes=300))
    ids = {r[0] for r in rows}
    assert ids == {"tt1", "tt2", "tt4", "tt5", "tt8"}
    shippuden = next(r for r in rows if r[0] == "tt1")
    assert shippuden == ("tt1", "tv", "Naruto: Shippuden", "Naruto: Shippûden", 2007, 1500000)
    assert next(r for r in rows if r[0] == "tt2")[3] == ""        # same original name: not stored twice


def test_fts_query_matches_every_word_by_its_start():
    assert ti.fts_query("naru shipp") == '"naru"* "shipp"*'
    assert ti.fts_query("  Pokémon: XY ") == '"pokemon"* "xy"*'
    assert ti.fts_query("!!") == ""


def test_half_typed_words_find_titles(index):
    hits = ti.search("naru", kind="tv")
    assert [h["title"] for h in hits] == ["Naruto: Shippuden", "Naruto"]     # both start so: most votes first
    assert hits[1]["imdb_id"] == "tt2" and hits[1]["kind"] == "tv" and hits[1]["year"] == 2002
    assert [h["title"] for h in ti.search("naru shipp")] == ["Naruto: Shippuden"]
    assert [h["title"] for h in ti.search("naru", kind="movie")] == ["Naruto the Movie"]
    assert [h["title"] for h in ti.search("shippu")] == ["Naruto: Shippuden"]  # any word, not just the first
    assert ti.search("naruto")[0]["title"] == "Naruto"                         # exact title first
    assert ti.search("zzz") == []


def test_search_is_off_without_index_or_when_switched_off(index, monkeypatch, tmp_path):
    assert ti.search("naru", path=str(tmp_path / "missing.sqlite")) == []
    monkeypatch.setattr(ti.config, "SEARCH_TITLE_INDEX", False)
    assert ti.search("naru") == []
    assert ti.ensure_built() == "off"


def test_ensure_built_reports_a_fresh_index_ready(index):
    assert ti.ensure_built() == "ready"


# ---------------------------------------------------------------------------
# Merging with TMDB
# ---------------------------------------------------------------------------
from tv_calendar.callbacks import search as s  # noqa: E402


def _fake_sources(monkeypatch, tmdb, hits, finds):
    monkeypatch.setattr(ti, "search", lambda q, kind=None, limit=10, path=None: hits)
    monkeypatch.setattr(s, "_tmdb_search_results", lambda kind, q: tmdb)
    monkeypatch.setattr(s, "_tmdb_find", lambda imdb_id, kind: finds.get(imdb_id))


def test_prefix_hits_fill_in_what_tmdb_word_search_misses(monkeypatch):
    _fake_sources(
        monkeypatch,
        tmdb=[{"id": 9, "name": "Naru Taru", "vote_count": 30}],
        hits=[{"imdb_id": "tt1"}, {"imdb_id": "tt2"}, {"imdb_id": "tt404"}],
        finds={"tt1": {"id": 31910, "name": "Naruto Shippūden", "vote_count": 7000},
               "tt2": {"id": 46260, "name": "Naruto", "vote_count": 5000}},
    )
    merged = s._search_candidates("tv", "naru", 10)
    assert [m["id"] for m in merged] == [31910, 46260, 9]     # all start with "naru": best-known first


def test_exact_names_beat_prefixes_and_duplicates_collapse(monkeypatch):
    _fake_sources(
        monkeypatch,
        tmdb=[{"id": 1, "name": "Office Girls", "vote_count": 9000},
              {"id": 2, "name": "The Office", "vote_count": 4000},
              {"id": 3, "name": "Something", "vote_count": 99999}],
        hits=[{"imdb_id": "tt2"}],
        finds={"tt2": {"id": 2, "name": "The Office", "vote_count": 4000}},
    )
    merged = s._search_candidates("tv", "office", 10)
    assert [m["id"] for m in merged] == [2, 1, 3]              # "The Office" == "office" (article ignored)


def test_no_tmdb_and_no_hits_is_none_but_hits_alone_still_show(monkeypatch):
    _fake_sources(monkeypatch, tmdb=None, hits=[], finds={})
    assert s._search_candidates("movie", "dun", 8) is None
    _fake_sources(monkeypatch, tmdb=None, hits=[{"imdb_id": "tt5"}],
                  finds={"tt5": {"id": 438631, "title": "Dune"}})
    assert [m["id"] for m in s._search_candidates("movie", "dun", 8)] == [438631]


def test_a_failing_find_is_skipped(monkeypatch):
    _fake_sources(monkeypatch, tmdb=[{"id": 1, "name": "Dune"}], hits=[{"imdb_id": "tt5"}], finds={})

    def boom(imdb_id, kind):
        raise ConnectionError("down")
    monkeypatch.setattr(s, "_tmdb_find", boom)
    assert [m["id"] for m in s._search_candidates("tv", "dune", 10)] == [1]


def test_tv_order_is_match_first_then_anime(monkeypatch):
    shows = [
        {"id": 1, "name": "Now, We Are Breaking Up", "original_language": "ko", "genre_ids": [18]},
        {"id": 2, "name": "Breaking Bad", "original_language": "en", "genre_ids": [18]},
        {"id": 3, "name": "Breaking Blade", "original_language": "ja", "genre_ids": [16]},
    ]
    monkeypatch.setattr(s, "_search_candidates", lambda kind, q, limit: shows)
    monkeypatch.setattr(s, "get_show_seasons", lambda sid: {"seasons": [], "virtual_info": None})
    names = [r["name"] for r in s.fetch_and_format_tv("breaking b", "#000", False)]
    assert names == ["Breaking Blade", "Breaking Bad", "Now, We Are Breaking Up"]
    first = s.fetch_and_format_tv("breaking b", "#000", False)[0]
    assert first["rt_name"] == "Breaking Blade" and first["rt_url"] is None


def test_movies_keep_relevance_order_without_waiting_for_rt(monkeypatch):
    films = [{"id": i, "title": f"Dune {i}", "release_date": "2021-10-22", "genre_ids": []} for i in range(5)]
    monkeypatch.setattr(s, "_search_candidates", lambda kind, q, limit: films)
    monkeypatch.setattr(s.func, "get_rotten_tomato_scores", lambda name: pytest.fail("RT fetched inline"))
    out = s.fetch_and_format_movies("dune", "#000", False)
    assert [r["tmdb_id"] for r in out] == [0, 1, 2, 3, 4]
    assert all(r["rt_name"] for r in out)


# ---------------------------------------------------------------------------
# Callbacks: typing triggers the search; 🍅 fill in afterwards
# ---------------------------------------------------------------------------
def test_search_box_searches_while_typing():
    from dash import html

    from tv_calendar.ui import layout as layout_mod

    found = []

    def walk(node):
        if getattr(node, "id", None) == "search-input":
            found.append(node)
        children = getattr(node, "children", None)
        for child in children if isinstance(children, (list, tuple)) else [children]:
            if child is not None and hasattr(child, "to_plotly_json"):
                walk(child)
    walk(layout_mod.build_layout(html.Div()))
    assert found and isinstance(found[0].debounce, (int, float)) and not isinstance(found[0].debounce, bool)
    assert 0 < found[0].debounce <= 0.6


def _callback(app, output_fragment):
    return next(v for k, v in app.callback_map.items() if output_fragment in k)["callback"]


def test_results_render_rt_slots_and_list_titles(monkeypatch):
    import dash
    from dash._callback_context import context_value
    from dash._utils import AttributeDict

    app = dash.Dash(__name__, suppress_callback_exceptions=True)
    s.register(app)
    item = {"name": "Dune", "label": "Dune", "icons": [], "media_type": "movie", "tmdb_id": 7,
            "rt_name": "Dune", "search_index": 0}
    game = {"name": "Elden Ring", "label": "Elden Ring", "icons": [], "media_type": "game", "search_index": 0}
    monkeypatch.setattr(s, "fetch_and_format_movies", lambda *a, **k: [dict(item)])
    monkeypatch.setattr(s, "fetch_and_format_games", lambda *a, **k: [dict(game)])
    monkeypatch.setattr(s, "load_current_data", lambda: None)
    fn = _callback(app, "search-rt-store.data")
    context_value.set(AttributeDict(triggered_inputs=[{"prop_id": "search-input.value", "value": "dun"}]))
    children, data, rt = fn.__wrapped__("dun", ["movie", "game"], [])
    assert rt == {"0": "Dune"}
    assert [d["name"] for d in data] == ["Dune", "Elden Ring"]
    assert "'type': 'result-rt', 'index': 0" in str(children[0]) and "result-rt" not in str(children[1])
    assert fn.__wrapped__("du", ["movie"], []) == ([], [], {})        # too short: nothing yet


def test_rt_scores_fill_each_slot(monkeypatch):
    import dash
    from dash._callback_context import context_value
    from dash._utils import AttributeDict

    app = dash.Dash(__name__, suppress_callback_exceptions=True)
    s.register(app)
    calls = []

    def scores(name):
        calls.append(name)
        return {"Dune": ("92", "95", "https://rt/m/dune"), "Nope": (None, None, None)}[name]
    monkeypatch.setattr(s.func, "get_rotten_tomato_scores", scores)
    fn = next(v for k, v in app.callback_map.items() if "result-rt" in k)["callback"]
    slots = [{"id": {"type": "result-rt", "index": i}, "property": "children"} for i in (0, 1, 2)]
    context_value.set(AttributeDict(outputs_list=slots,
                                    triggered_inputs=[{"prop_id": "search-rt-store.data", "value": {}}]))
    out = fn.__wrapped__({"0": "Dune", "1": "Nope"})
    assert "Tomatometer: 92%" in str(out[0]) and "Audience Score: 95%" in str(out[0])
    assert out[1] is None and out[2] is None
    assert sorted(calls) == ["Dune", "Nope"]


def test_rt_block_survives_a_failed_lookup(monkeypatch):
    def boom(name):
        raise TimeoutError
    monkeypatch.setattr(s.func, "get_rotten_tomato_scores", boom)
    assert s._rt_block("Dune") is None


def test_rt_scorecard_reads_the_current_page_layout():
    from tv_calendar.api import rottentomatoes as rt

    assert rt._scorecard_value({"scorePercent": "97%", "bandedRatingCount": "25,000+"}) == "97"
    assert rt._scorecard_value({"score": "91"}) == "91"
    assert rt._scorecard_value({"score": "", "scorePercent": ""}) is None
    assert rt._scorecard_value(None) is None
