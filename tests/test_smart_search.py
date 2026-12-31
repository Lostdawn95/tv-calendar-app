"""Smart search: the 🍿 Watch Planner and 🍥 Filler Guide boxes."""
from __future__ import annotations

from datetime import date

import pytest

from tv_calendar.api import animefillerlist as afl
from tv_calendar.api import tmdb_search
from tv_calendar.api.tmdb_search import Title
from tv_calendar.domain import smart_search as ss

NAMES = ["Naruto", "Naruto Shippūden", "Naruto Films", "Boruto: Naruto Next Generations", "One Piece",
         "Spider-Man: Homecoming", "Frieren: Beyond Journey's End", "Hunter × Hunter (2011)", "Bleach OVAs"]


def _rank(q):
    return ss.rank(q, NAMES, lambda n: [n])


@pytest.mark.parametrize("query, first", [
    ("naruto", "Naruto"),
    ("shippuden", "Naruto Shippūden"),        # accents don't matter
    ("shuppiden", "Naruto Shippūden"),        # a typo
    ("naruto shuppiden", "Naruto Shippūden"),
    ("nar", "Naruto"),                        # partial word
    ("piece one", "One Piece"),               # any order
    ("one pice", "One Piece"),
    ("spiderman", "Spider-Man: Homecoming"),  # joined words
    ("frieran", "Frieren: Beyond Journey's End"),
    ("hunter x hunter", "Hunter × Hunter (2011)"),
    ("naruto movie", "Naruto Films"),         # movie = film
    ("bleach ova", "Bleach OVAs"),
])
def test_finds_the_right_title(query, first):
    assert _rank(query)[0] == first


def test_naruto_finds_the_series_and_shippuden_but_nothing_else():
    found = _rank("naruto")
    assert found[:2] == ["Naruto", "Naruto Shippūden"]          # films after the series
    assert "One Piece" not in found and set(found) == {"Naruto", "Naruto Shippūden", "Naruto Films",
                                                        "Boruto: Naruto Next Generations"}
    assert _rank("zzzz") == [] and _rank("") == []


def test_names_in_another_script_are_skipped():
    assert ss.mostly_latin("Naruto Shippūden") and not ss.mostly_latin("劇場版 NARUTO-ナルト-")
    assert ss.score("naruto", ["劇場版 NARUTO-ナルト-"]) == 0


def test_fallback_queries():
    assert ss.fallback_queries("naruto shuppiden") == ["shuppiden", "naruto"]
    assert ss.fallback_queries("naruto") == []


# ---------------------------------------------------------------- TMDB
def _t(kind, tid, name, pop=1.0, year="2020", anime=False):
    return Title(kind, tid, name, name, year, pop, anime)


def test_tmdb_search_merges_kinds_ranks_and_falls_back(monkeypatch):
    calls = []
    data = {
        ("tv", "naruto"): (_t("tv", 1, "Naruto", 100), _t("tv", 2, "Naruto Shippūden", 90)),
        ("movie", "naruto"): (_t("movie", 3, "Naruto Shippuden the Movie", 5),),
        ("tv", "shuppiden"): (), ("movie", "shuppiden"): (),
        ("tv", "naruto shuppiden"): (), ("movie", "naruto shuppiden"): (),
    }

    def fake(kind, query):
        calls.append((kind, query))
        return data.get((kind, query), ())
    monkeypatch.setattr(tmdb_search, "_search_kind", fake)
    assert [t.name for t in tmdb_search.search("naruto")] == [
        "Naruto", "Naruto Shippūden", "Naruto Shippuden the Movie"]
    assert [t.name for t in tmdb_search.search("naruto shuppiden")][0] == "Naruto Shippūden"
    assert ("tv", "naruto") in calls and ("movie", "shuppiden") in calls
    assert tmdb_search.search("n") == []
    assert _t("movie", 687163, "Project Hail Mary", year="2026").show_id == "movie-687163"


def test_tmdb_one_word_typo_tries_its_first_letters(monkeypatch):
    monkeypatch.setattr(tmdb_search, "_search_kind", lambda kind, q: (
        (_t("tv", 9, "Frieren: Beyond Journey's End"), _t("tv", 8, "Friends")) if (kind, q) == ("tv", "frie") else ()))
    assert [t.name for t in tmdb_search.search("frieran")] == ["Frieren: Beyond Journey's End"]


def test_tmdb_failure_is_not_fatal(monkeypatch):
    def boom(kind, q):
        raise RuntimeError("down")
    monkeypatch.setattr(tmdb_search, "_search_kind", boom)
    assert tmdb_search.search("dune") == []


# ---------------------------------------------------------------- 🍿 planner
def test_planner_search_lists_yours_first_then_tmdb(monkeypatch):
    from tv_calendar.callbacks import watch_panels as wp
    monkeypatch.setattr(tmdb_search, "search", lambda q: [
        _t("movie", 687163, "Project Hail Mary", 50, "2026"), _t("tv", 5, "Blue Box", 9)])
    rows = {"tv-5": {"Name": "Blue Box", "Type": "tv"}, "tv-6": {"Name": "Project Blue", "Type": "tv"}}
    opts = wp.search_options("project", rows, set())
    assert [o["label"] for o in opts] == ["📺 Project Blue · stack to binge · 📅 on your calendar",
                                          "🎬 Project Hail Mary (2026) · need to watch"]
    assert all(o["search"].startswith("project ") for o in opts)       # survives the dropdown's filter
    assert wp.parse_tmdb_value(opts[1]["value"]) == ("movie", 687163, "2026", "Project Hail Mary")
    assert wp.parse_tmdb_value("tv-5") is None


def test_planner_keeps_titles_that_are_not_on_the_calendar(tmp_path, monkeypatch):
    from tv_calendar.api import tmdb
    from tv_calendar.callbacks import watch_panels as wp
    from tv_calendar.excel import yaml_backend
    from tv_calendar.excel.planner import MOVIE, PlannerRepository
    path = str(tmp_path / "d.yaml")
    yaml_backend._write_doc({"shows": [], "countdowns": []}, path)
    repo = PlannerRepository(path)
    assert repo.add("movie-687163", "Project Hail Mary", MOVIE, date(2026, 12, 22),
                    tmdb_id=687163, media_type="movie", year="2026")
    rec = repo.read()[0]
    assert (rec["TMDB ID"], rec["Type"], rec["Year"]) == (687163, "movie", "2026")

    monkeypatch.setattr(tmdb, "fetch_movie_release_date", lambda tid: "2026-03-20")
    monkeypatch.setattr(tmdb, "get_media_profile", lambda tid, kind: None)
    row = wp._planner_only_row(rec)
    assert row["Start date"] == "20/03/2026" and row["Watched"] == "" and row["TMDB ID"] == 687163
    assert wp._planner_only_row({"Show ID": "tv-x", "Name": "Gone"}) is None


def test_planner_lists_them(monkeypatch):
    from tv_calendar.callbacks import watch_panels as wp
    from tv_calendar.excel import planner as store
    monkeypatch.setattr(wp, "_library", lambda: (None, {}))
    monkeypatch.setattr(wp.plan, "catch_up_candidates", lambda frame, today: [])
    monkeypatch.setattr(store.repository, "read", lambda: [
        {"Show ID": "movie-687163", "Name": "Project Hail Mary", "Kind": "movie", "TMDB ID": 687163, "Type": "movie"},
        {"Show ID": "tv-1", "Name": "Removed show", "Kind": "binge"}])
    monkeypatch.setattr(wp, "planner_repo", store.repository)
    monkeypatch.setattr(wp, "_planner_only_row", lambda rec: {
        "Name": rec["Name"], "TMDB ID": 687163, "Type": "movie", "Watched": "", "Start date": "20/03/2026"})
    import tv_calendar.api.watch_providers as provs
    import tv_calendar.api.home_releases as home
    monkeypatch.setattr(provs, "get_watch_providers", lambda *a: [])
    monkeypatch.setattr(home, "release_dates", lambda tid: {})
    from tv_calendar.api import tmdb
    monkeypatch.setattr(tmdb, "get_media_profile", lambda tid, kind: None)
    text = str(wp.build_planner(date(2026, 12, 22)))
    assert "Project Hail Mary" in text and "In cinemas since Mar 20" in text
    assert "Removed show (no longer in your list)" in text


# ---------------------------------------------------------------- 🍥 filler
INDEX = (("one-pace", "One Pace (One Piece)"), ("one-piece", "One Piece"), ("naruto", "Naruto"),
         ("naruto-shippuden", "Naruto Shippuden"), ("naruto-films", "Naruto Films"),
         ("blue-exorcist", "Blue Exorcist (Ao no Exorcist)"), ("bleach", "Bleach"))


def test_filler_search_covers_the_whole_site():
    from tv_calendar.callbacks import filler as cb
    mine = [{"label": "🍥 Bleach · 45% filler", "value": "tv-1", "search": "Bleach", "slug": "bleach"}]
    labels = lambda q: [o["label"] for o in cb.search_options(q, mine, INDEX)]
    assert labels("naruto") == ["🔎 Naruto", "🔎 Naruto Shippuden", "🔎 Naruto Films"]
    assert labels("one piece")[0] == "🔎 One Piece"                  # not the fan edit
    assert labels("ao no exorcist") == ["🔎 Blue Exorcist (Ao no Exorcist)"]
    assert labels("bleach") == ["🍥 Bleach · 45% filler"]            # yours, not listed twice
    opts = cb.search_options("shuppiden", mine, INDEX)
    assert opts[0]["value"] == "afl:naruto-shippuden" and opts[0]["search"].startswith("shuppiden ")


def test_filler_guide_for_a_show_not_on_the_calendar(monkeypatch):
    from tv_calendar.callbacks import filler as cb
    from tv_calendar.ui import filler_guide as view
    monkeypatch.setattr(cb, "_library", lambda: (None, {}))
    monkeypatch.setattr(afl, "show_index", lambda: INDEX)
    monkeypatch.setattr(afl, "episodes", lambda slug: (
        afl.FillerEpisode(1, "canon", "A", "2007-02-15"), afl.FillerEpisode(2, "filler", "B", "2007-02-22")))
    monkeypatch.setattr(cb, "_tmdb_for", lambda name, eps: [])
    guide, message = cb.guide_for("afl:naruto-shippuden", date(2026, 12, 22))
    assert message is None and guide.name == "Naruto Shippuden" and guide.at == 0
    assert guide.filler_ahead == [2]
    text = str(view.body(guide, date(2026, 12, 22), []))
    assert "2 episodes aired" in text and "not on your calendar" in text and "⏭ Skip " in text
