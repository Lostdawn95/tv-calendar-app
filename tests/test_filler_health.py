"""🍥 Filler Guide and 🩺 List health."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest

from tv_calendar.api import animefillerlist as afl
from tv_calendar.domain import filler as fg
from tv_calendar.domain import health as hc

TODAY = date(2026, 12, 22)

INDEX_HTML = """<ul>
<li><a href="/shows/one-pace">One Pace (One Piece)</a></li>
<li><a href="/shows/one-piece">One Piece</a></li>
<li><a href="/shows/hell%E2%80%99s-paradise">Hell’s Paradise (Jigokuraku)</a></li>
<li><a href="/shows/blue-exorcist">Blue Exorcist (Ao no Exorcist)</a></li>
<li><a href="/shows/heavens">Heaven&#039;s Lost Property</a></li>
</ul>"""

SHOW_HTML = """<table class="EpisodeList"><tbody>
 <tr class="manga_canon odd" id="eps-1"><td class="Number">1</td><td class="Title"><a href="/x">Asta &amp; Yuno</a></td><td class="Type"><span>Manga Canon</span></td><td class="Date">2017-10-03</td> </tr>
 <tr class="mixed_canon/filler even" id="eps-2"><td class="Number">2</td><td class="Title"><a href="/y">Vow</a></td><td class="Type"><span>Mixed</span></td><td class="Date">2017-10-10</td> </tr>
 <tr class="filler odd" id="eps-3"><td class="Number">3</td><td class="Title"><a href="/z">Beach day</a></td><td class="Type"><span>Filler</span></td><td class="Date">2017-10-17</td> </tr>
 <tr class="anime_canon even" id="eps-4"><td class="Number">4</td><td class="Title">Exam</td><td class="Type"><span>Anime Canon</span></td><td class="Date"></td> </tr>
 <tr class="weird odd" id="eps-5"><td class="Number">5</td></tr>
</tbody></table>"""


# ---------------------------------------------------------------- the site
def test_parse_index_and_episodes():
    index = afl.parse_index(INDEX_HTML)
    assert ("hell%E2%80%99s-paradise", "Hell’s Paradise (Jigokuraku)") in index
    assert ("heavens", "Heaven's Lost Property") in index
    eps = afl.parse_episodes(SHOW_HTML)
    assert [(e.number, e.kind) for e in eps] == [(1, "canon"), (2, "mixed"), (3, "filler"), (4, "anime")]
    assert eps[0].title == "Asta & Yuno" and eps[0].aired == "2017-10-03" and eps[3].aired == ""


def test_matching_prefers_the_real_name():
    index = afl.parse_index(INDEX_HTML)
    assert afl.match_slug(["One Piece"], index) == "one-piece"            # not the One Pace fan edit
    assert afl.match_slug(["Hell's Paradise"], index) == "hell%E2%80%99s-paradise"
    assert afl.match_slug(["", "Ao no Exorcist"], index) == "blue-exorcist"
    assert afl.match_slug(["One Punch Man"], index) is None
    assert afl.normalise("The Rising of the Shield-Hero!") == "rising of the shield hero"


def test_lines_up():
    eps = afl.parse_episodes(SHOW_HTML)
    assert afl.lines_up(eps, "2017-10-04")
    assert not afl.lines_up(eps, "2021-01-01")
    assert afl.lines_up(eps, None) and afl.lines_up((), "2021-01-01")


def test_failures_raise_and_are_not_cached(monkeypatch):
    from tv_calendar.infra import http
    afl.show_index.cache_clear()
    pages = iter(["", INDEX_HTML])
    monkeypatch.setattr(http, "get_text", lambda url, **kw: next(pages))
    with pytest.raises(afl.Unavailable):
        afl.show_index()
    assert afl.show_index()[0][0] == "one-pace"      # the failure wasn't remembered
    afl.show_index.cache_clear()


# ---------------------------------------------------------------- the guide
def _ep(season, n, iso, runtime=24, title=""):
    return {"Season": season, "Episode": n, "Air Date": iso, "Runtime": runtime, "Title": title}


TMDB = [_ep(0, 1, "2017-01-01"),                       # special: left out
        _ep(2, 1, "2026-12-01"), _ep(2, 2, "2026-12-08"), _ep(2, 3, "2027-01-05"),
        _ep(1, 1, "2026-11-01"), _ep(1, 2, "2026-11-08"), _ep(1, 3, "2026-11-15", title="Fight")]
FILLER = (afl.FillerEpisode(1, "canon", "One", "2026-11-01"),
          afl.FillerEpisode(2, "filler", "Two", "2026-11-08"),
          afl.FillerEpisode(3, "canon", "Three", "2026-11-15"),
          afl.FillerEpisode(4, "filler", "Four", "2026-12-01"))


def test_guide_lines_up_episodes_and_your_place():
    guide = fg.build_guide("tv-1", "Show", "show", FILLER, TMDB, {"15/11/2026"}, True, TODAY)
    kinds = [c.kind for c in guide.cells]
    assert kinds == ["canon", "filler", "canon", "filler", fg.UNKNOWN, fg.UPCOMING]
    assert guide.at == 3 and [c.seen for c in guide.cells] == [True, True, True, False, False, False]
    assert guide.cells[3].season == 2 and guide.cells[3].episode == 1
    assert guide.filler_ahead == [4] and guide.minutes_saved == 24
    assert guide.next_story.number == 5
    assert guide.summary() == "50% filler"
    assert "Ep 3 · S1E3 · Canon\nThree" in guide.cells[2].tooltip and "✓ watched" in guide.cells[2].tooltip


def test_guide_not_started_and_rows():
    guide = fg.build_guide("tv-1", "Show", "show", FILLER, TMDB, set(), True, TODAY)
    assert guide.at == 0 and guide.filler_ahead == [2, 4] and guide.next_story.number == 1
    assert len(fg.rows(list(range(60)))) == 3 and len(fg.rows(list(range(60)))[-1]) == 10


def test_ranges():
    assert fg.ranges([29, 66, 68, 123, 124, 125, 66]) == "29, 66, 68, 123-125"
    assert fg.ranges([]) == ""


def test_guide_view_renders():
    from tv_calendar.ui import filler_guide as view
    guide = fg.build_guide("tv-1", "Show", "show", FILLER, TMDB, {"15/11/2026"}, True, TODAY)
    text = str(view.body(guide, TODAY, ["Frieren"]))
    for want in ("You're at episode 3", "next story episode 5", "⏭ Skip ", "saves 24 m",
                 "tvc-fg-c tvc-fg-filler", "tvc-fg-next", "tvc-fg-seen", "All filler: ", "2, 4",
                 "animefillerlist.com/shows/show", "Frieren", "Not listed yet 1"):
        assert want in text, want


def test_catalogue_sorts_by_filler_and_lists_the_rest(monkeypatch):
    from tv_calendar.callbacks import filler as cb
    monkeypatch.setattr(afl, "show_index", lambda: (("a", "Alpha"), ("b", "Beta")))
    pages = {"a": (afl.FillerEpisode(1, "canon", "", ""),),
             "b": (afl.FillerEpisode(1, "filler", "", ""), afl.FillerEpisode(2, "canon", "", ""))}
    monkeypatch.setattr(afl, "episodes", lambda slug: pages[slug])
    monkeypatch.setattr(cb, "_names", lambda row: [row["Name"]])
    rows = {"tv-a": {"Name": "Alpha", "Type": "tv", "Anime": "anime"},
            "tv-b": {"Name": "Beta", "Type": "tv", "Anime": "anime"},
            "tv-c": {"Name": "Gamma", "Type": "tv", "Anime": "anime"},
            "tv-d": {"Name": "Delta", "Type": "tv", "Anime": "not anime"}}
    entries, uncovered = cb.catalogue(rows)
    assert [e["label"] for e in entries] == ["🍥 Beta · 50% filler", "🍥 Alpha · no filler"]
    assert uncovered == ["Gamma"]


# ---------------------------------------------------------------- 🩺 checks
def _frame(*rows):
    base = {"Name": "", "Type": "tv", "TMDB ID": None, "Link": "https://x", "Start date": "01/01/2026",
            "End date": "01/01/2026", "Watched": "", "Updatable": "no", "Show ID": ""}
    return pd.DataFrame([{**base, **r} for r in rows])


def _keys(issues):
    return [i.key for i in issues]


def test_duplicates():
    frame = _frame(
        {"Name": "Edgerunners", "TMDB ID": 9.0, "Show ID": "tv-9"},
        {"Name": "Edgerunners 2", "TMDB ID": 9.0, "Show ID": "tv-9b"},
        {"Name": "Wolverine PS5", "Show ID": "tv-wolverine-ps5"},
        {"Name": "Marvel's Wolverine", "Type": "game", "Show ID": "game-w"},
        {"Name": "Dune", "Type": "movie", "TMDB ID": 1.0, "Show ID": "movie-1"},
        {"Name": "Dune", "Type": "movie", "TMDB ID": 2.0, "Show ID": "movie-2"},   # a remake: fine
    )
    issues = [i for i in hc.check(frame, {}, (), TODAY) if i.section == "duplicate"]
    assert _keys(issues) == ["duplicate|tv|9", "duplicate|game-w|tv-wolverine-ps5"]
    assert [f.label for f in issues[0].fixes] == ["Remove “Edgerunners”", "Remove “Edgerunners 2”"]


def test_status_checks():
    prof = lambda s: SimpleNamespace(status=s)
    frame = _frame(
        {"Name": "Over", "TMDB ID": 1.0, "Show ID": "tv-1", "Updatable": "yes", "End date": "01/05/2026"},
        {"Name": "Just over", "TMDB ID": 2.0, "Show ID": "tv-2", "Updatable": "yes", "End date": "01/12/2026"},
        {"Name": "Back", "TMDB ID": 3.0, "Show ID": "tv-3", "Updatable": "no"},
        {"Name": "Fine", "TMDB ID": 4.0, "Show ID": "tv-4", "Updatable": "yes"},
    )
    profiles = {("tv", 1): prof("Canceled"), ("tv", 2): prof("Ended"), ("tv", 3): prof("Returning Series"),
                ("tv", 4): prof("Returning Series")}
    issues = hc.check(frame, profiles, (), TODAY)
    assert _keys(issues) == ["finished|tv-1", "pinned|tv-3"]
    assert issues[0].detail.startswith("Cancelled on TMDB · last episode May 2026")
    assert issues[0].fixes[0].action == hc.PIN and issues[1].fixes[0].action == hc.UNPIN


def test_movie_tmdb_link_date_checks_and_ignore():
    frame = _frame(
        {"Name": "Old", "Type": "movie", "TMDB ID": 5.0, "Show ID": "movie-5", "Start date": "01/03/2026"},
        {"Name": "Planned", "Type": "movie", "TMDB ID": 6.0, "Show ID": "movie-6", "Start date": "01/03/2026"},
        {"Name": "Seen", "Type": "movie", "TMDB ID": 7.0, "Show ID": "movie-7", "Start date": "01/03/2026",
         "Watched": "01/03/2026"},
        {"Name": "New", "Type": "movie", "TMDB ID": 8.0, "Show ID": "movie-8", "Start date": "01/12/2026"},
        {"Name": "Bare", "Show ID": "tv-bare", "Link": None, "Start date": 46280, "End date": 46280},
        {"Name": "Linkless", "TMDB ID": 3.0, "Show ID": "tv-3", "Link": ""},
        {"Name": "Game", "Type": "game", "Show ID": "game-g", "Link": None},
    )
    issues = hc.check(frame, {}, {"movie-6"}, TODAY)
    assert _keys(issues) == ["baddate|tv-bare", "movie|movie-5", "notmdb|tv-bare",
                             "nolink|tv-bare", "nolink|game-g", "nolink|tv-3"]
    assert issues[0].fixes[0].label == "Change to 15/09/2026"
    assert [f.action for f in issues[1].fixes] == [hc.WATCHED, hc.PLAN]
    assert issues[-1].fixes[0].action == hc.LINK and issues[-2].fixes == ()
    assert "movie|movie-5" not in _keys(hc.check(frame, {}, {"movie-6"}, TODAY, ignored={"movie|movie-5"}))


def test_excel_serial():
    assert hc.excel_serial(46280) == date(2026, 9, 15)
    assert hc.excel_serial("46280.0") == date(2026, 9, 15)
    assert hc.excel_serial("15/09/2026") is None and hc.excel_serial(7) is None


# ---------------------------------------------------------------- 🩺 fixes
@pytest.fixture
def data(tmp_path):
    from tv_calendar.excel import yaml_backend
    path = str(tmp_path / "d.yaml")
    yaml_backend._write_doc({"shows": [
        {"Name": "A", "Show ID": "tv-1", "Type": "tv", "TMDB ID": 1.0, "Updatable": "yes", "Watched": None,
         "Start date": "01/01/2026", "Link": None, "Day": "Thursday"},
        {"Name": "M", "Show ID": "movie-2", "Type": "movie", "TMDB ID": 2.0, "Updatable": "no",
         "Watched": "", "Start date": "05/03/2026", "Link": "x"},
        {"Name": "W", "Show ID": "tv-w", "Type": "tv", "TMDB ID": None, "Start date": 46280,
         "End date": 46280, "Day": "Tuesday"},
    ], "countdowns": [], "planner": [{"Show ID": "tv-w", "Name": "W", "Kind": "binge", "Added": "x"}]}, path)
    return path


def _shows(path):
    from tv_calendar.excel import yaml_backend
    return {r["Show ID"]: r for r in yaml_backend.read_doc(path)["shows"]}


def test_fixes_edit_the_list(data):
    from tv_calendar.excel import health as store
    from tv_calendar.excel.planner import PlannerRepository
    assert store.apply_fix(hc.PIN, "tv-1", path=data) == "“A” won't be looked up on Refresh any more."
    assert _shows(data)["tv-1"]["Updatable"] == "no"
    assert store.apply_fix(hc.PIN, "tv-1", path=data) == ""                     # already done
    assert store.apply_fix(hc.UNPIN, "tv-1", path=data).endswith("new seasons on Refresh.")
    assert store.apply_fix(hc.LINK, "tv-1", path=data) == "Linked “A” to its TMDB page."
    assert _shows(data)["tv-1"]["Link"] == "https://www.themoviedb.org/tv/1"
    assert store.apply_fix(hc.WATCHED, "movie-2", path=data) == "Marked “M” as watched."
    assert _shows(data)["movie-2"]["Watched"] == "05/03/2026"
    assert store.apply_fix(hc.PLAN, "movie-2", path=data) == "Added “M” to 🍿 Need to watch."
    assert store.apply_fix(hc.DATES, "tv-w", path=data) == "Fixed the dates of “W”."
    w = _shows(data)["tv-w"]
    assert (w["Start date"], w["End date"], w["Day"]) == ("15/09/2026", "15/09/2026", "Tuesday")
    assert store.apply_fix(hc.REMOVE, "tv-w", path=data) == "Removed “W”."
    assert "tv-w" not in _shows(data)
    assert [r["Show ID"] for r in PlannerRepository(data).read()] == ["movie-2"]   # its plan went too
    assert store.apply_fix(hc.REMOVE, "nope", path=data) == ""


def test_ignore_is_remembered(data):
    from tv_calendar.excel import health as store
    assert store.apply_fix(hc.IGNORE, "", "nolink|tv-1", path=data) == "Ignored."
    assert store.apply_fix(hc.IGNORE, "", "nolink|tv-1", path=data) == ""
    assert store.read_ignored(data) == ["nolink|tv-1"]
    assert len(_shows(data)) == 3


# ---------------------------------------------------------------- 🩺 view + layout
def test_health_view():
    from tv_calendar.ui import health_panel as view
    issue = hc.Issue("duplicate|tv|9", "duplicate", "A / B", "Same.",
                     (hc.Fix(hc.REMOVE, "Remove “A”", "tv-9"),))
    text = str(view.body([issue], 2))
    assert "health-confirm" in text and "Remove “A” from your list?" in text
    assert "2 ignored issues hidden." in text and "🪞 Listed twice" in text
    assert "Your list looks healthy" in str(view.body([], 0))
    assert view.parse_index(view.fix_index("ignore", "", "duplicate|tv|9")) == ("ignore", "", "duplicate|tv|9")
    assert view.tab_label(3) == "🩺 List health (3)" and view.tab_label(0).endswith("✓")


def test_layout_has_the_new_pieces():
    from tv_calendar.ui.layout import build_layout

    def ids(c, out):
        if isinstance(getattr(c, "id", None), str):
            out.add(c.id)
        kids = getattr(c, "children", None)
        for k in kids if isinstance(kids, (list, tuple)) else [kids]:
            if hasattr(k, "to_plotly_json"):
                ids(k, out)
        return out
    found = ids(build_layout(calendar_grid=[]), set())
    assert {"toggle-filler", "collapse-filler", "filler-show", "filler-body", "filler-meta",
            "health-version", "stats-tabs", "stats-tab-health", "health-content",
            "health-feedback", "stats-modal-content"} <= found
