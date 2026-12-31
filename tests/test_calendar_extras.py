"""Episode badges, the release-date watch + toast, paste-a-link, calendar
filters and the month/year wheel."""
from __future__ import annotations

import shutil
import subprocess
from datetime import date

import pandas as pd
import pytest

from tv_calendar.callbacks import search as search_cb
from tv_calendar.domain import date_watch as dw
from tv_calendar.domain import media_links
from tv_calendar.ui import calendar_extras as ce
from tv_calendar.ui import calendar_view, date_toast
from tv_calendar.ui.assets_css import INDEX_CSS


def _walk(node):
    yield node
    kids = getattr(node, "children", None)
    for k in kids if isinstance(kids, (list, tuple)) else [kids]:
        if hasattr(k, "to_plotly_json"):
            yield from _walk(k)


# --- 🎬 / 🏁 / ⏸ badges ---------------------------------------------------------------
@pytest.mark.parametrize("eps,season,want", [
    ([{"Episode": 1, "Episode Type": "standard"}], 1, ["series_premiere"]),
    ([{"Episode": 1}], 2, ["premiere"]),
    ([{"Inferred Episode": 1, "Episode": 13}], 2, ["premiere"]),
    ([{"Episode": 10, "Episode Type": "finale"}], 3, ["finale"]),
    ([{"Episode": 6, "Episode Type": "mid_season"}], 1, ["break"]),
    ([{"Episode": 4, "Episode Type": "standard"}], 1, []),
    ([{"Episode": 1}, {"Episode": 8, "Episode Type": "finale"}], 2, ["premiere", "finale"]),
])
def test_episode_marks(eps, season, want):
    assert calendar_view.episode_marks(eps, season) == want


def test_badges_replace_new_for_tv_and_keep_it_for_movies():
    pills = calendar_view._mark_badges({"marks": ["finale"], "is_new_episode": True})
    assert [p.children for p in pills] == ["🏁 Finale"] and "tvc-ev-mark--finale" in pills[0].className
    assert calendar_view._mark_badges({"marks": ["series_premiere"]})[0].className.endswith("--premiere")
    assert [p.children for p in calendar_view._mark_badges({"is_new_episode": True})] == ["NEW"]
    assert calendar_view._mark_badges({}) == []


def test_badges_render_on_the_calendar():
    d = date(2026, 12, 27)
    schedule = {"Sunday": {d: [{"name": "Blue Box", "show_id": "b", "link": "#", 
                                "checked": False, "episode_label": "S02E12", "media_type": "tv",
                                "isAnime": "", "tooltip": "", "marks": ["finale"]}]}}
    grid = calendar_view.create_calendar_grid(schedule, 31, 2026, 12)
    texts = [n.children for row in grid for n in _walk(row) if "tvc-ev-mark" in (getattr(n, "className", "") or "")]
    assert texts == ["🏁 Finale"]


def test_season_fetch_keeps_the_episode_type(monkeypatch):
    from tv_calendar.domain import schedule

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"episodes": [{"episode_number": 10, "name": "End", "air_date": "2026-12-27",
                                  "episode_type": "finale"}]}

    monkeypatch.setattr(schedule.http, "get", lambda *a, **k: R())
    schedule.fetch_tmdb_season_episodes.cache_clear()
    try:
        assert schedule.fetch_tmdb_season_episodes(424242, 2)[0]["Episode Type"] == "finale"
    finally:
        schedule.fetch_tmdb_season_episodes.cache_clear()


# --- 📅 release-date watch -------------------------------------------------------------
def _tv(dates, shift=1, show_id="sid-1", name="Blue Box"):
    rows = []
    for ep, iso in dates.items():
        shown = (pd.Timestamp(iso) + pd.Timedelta(days=shift)).strftime("%d/%m/%Y")
        rows.append({"Season": 2, "Episode": ep, "Air Date": shown, "TMDB Air Date": iso,
                     "TMDB ID": 207347, "Show ID": show_id})
    return {"Sunday": {name: pd.DataFrame(rows)}}


TODAY = date(2026, 12, 21)


def test_first_sighting_is_only_recorded(tmp_path):
    data = tmp_path / "shows.yaml"
    assert dw.observe_schedule(data, _tv({12: "2026-12-26"}), {}, TODAY) == []
    assert dw.store_path_for(data).exists()


def test_a_moved_episode_is_reported_with_calendar_dates(tmp_path):
    data = tmp_path / "shows.yaml"
    dw.observe_schedule(data, _tv({12: "2026-12-26"}), {}, TODAY)
    changes = dw.observe_schedule(data, _tv({12: "2027-01-02"}), {}, TODAY)
    assert len(changes) == 1
    c = changes[0]
    assert (c.name, c.label, c.old, c.new, c.days) == ("Blue Box", "S02E12", "2026-12-27", "2027-01-03", 7)
    assert c.delayed
    # nothing new the second time
    assert dw.observe_schedule(data, _tv({12: "2027-01-02"}), {}, TODAY) == []


def test_a_shift_offset_edit_is_not_a_move(tmp_path):
    data = tmp_path / "shows.yaml"
    dw.observe_schedule(data, _tv({12: "2026-12-26"}, shift=1), {}, TODAY)
    assert dw.observe_schedule(data, _tv({12: "2026-12-26"}, shift=3), {}, TODAY) == []


def test_old_episodes_are_not_news(tmp_path):
    data = tmp_path / "shows.yaml"
    dw.observe_schedule(data, _tv({1: "2025-01-01"}), {}, TODAY)
    assert dw.observe_schedule(data, _tv({1: "2025-01-08"}), {}, TODAY) == []


def test_a_season_pushed_back_is_one_line(tmp_path):
    data = tmp_path / "shows.yaml"
    dw.observe_schedule(data, _tv({5: "2027-01-03", 6: "2027-01-10", 7: "2027-01-17"}), {}, TODAY)
    dw.observe_schedule(data, _tv({5: "2027-01-10", 6: "2027-01-17", 7: "2027-01-24"}), {}, TODAY)
    groups = dw.group(dw.recent_changes(data, TODAY, 3))
    assert len(groups) == 1
    g = groups[0]
    assert g.label == "S02E05–E07 (3 episodes)" and g.headline == "Delayed 7 days"


def test_recent_window_is_three_days(tmp_path):
    data = tmp_path / "shows.yaml"
    dw.observe_schedule(data, _tv({12: "2026-12-26"}), {}, TODAY)
    dw.observe_schedule(data, _tv({12: "2026-12-24"}), {}, TODAY)
    assert len(dw.recent_changes(data, TODAY, 3)) == 1
    assert len(dw.recent_changes(data, date(2026, 12, 23), 3)) == 1
    assert dw.recent_changes(data, date(2026, 12, 24), 3) == []
    assert dw.group(dw.recent_changes(data, TODAY, 3))[0].headline == "2 days earlier"


def test_hand_dated_movies_watch_tmdbs_date(tmp_path):
    data = tmp_path / "shows.yaml"
    movies = {"Saturday": {"Dune: Part Three": {"release_date": "19/12/2026", "TMDB ID": 1170608.0,
                                                 "Show ID": "m1", "tmdb_release": None}}}
    assert dw.fixed_movie_ids(movies) == [1170608]
    dw.observe_schedule(data, {}, movies, TODAY, movie_dates={1170608: "2026-12-18"})
    changes = dw.observe_schedule(data, {}, movies, TODAY, movie_dates={1170608: "2027-03-05"})
    assert len(changes) == 1 and changes[0].calendar == "2026-12-19"
    assert (changes[0].old, changes[0].new) == ("2026-12-18", "2027-03-05")


def test_games_are_not_watched():
    games = {"Friday": {"ANANTA": {"release_date": "15/01/2027", "is_game": True}}}
    assert dw.snapshot({}, games) == {} and dw.fixed_movie_ids(games) == []


def test_corrupt_memory_file_starts_fresh(tmp_path):
    data = tmp_path / "shows.yaml"
    dw.store_path_for(data).write_text("{not json", encoding="utf-8")
    assert dw.observe_schedule(data, _tv({12: "2026-12-26"}), {}, TODAY) == []


def test_toast_lines(tmp_path):
    data = tmp_path / "shows.yaml"
    dw.observe_schedule(data, _tv({12: "2026-12-26"}), {}, TODAY)
    dw.observe_schedule(data, _tv({12: "2027-01-02"}), {}, TODAY)
    groups = dw.group(dw.recent_changes(data, TODAY, 3))
    body = date_toast.build_body(groups, 3, TODAY)
    text = " ".join(str(getattr(n, "children", "")) for n in _walk(body))
    assert "Delayed 7 days" in text and "Sun, Dec 27" in text and "Sun, Jan 3" in text and "today" in text
    assert date_toast.header_text(groups) == "📅  Blue Box: delayed 7 days"


def test_toast_sits_in_the_stack_and_callback_is_wired():
    from tv_calendar.app import create_app
    app = create_app(refresh_air_dates=False, defer_data=True)
    layout = app.layout() if callable(app.layout) else app.layout
    stack = next(n for n in _walk(layout) if getattr(n, "id", None) == "toast-stack")
    assert [c.id for c in stack.children] == ["season-toast", date_toast.TOAST_ID]
    spec = next(v for k, v in app.callback_map.items() if f"{date_toast.TOAST_ID}.is_open" in k)
    assert {"id": "toast-check", "property": "n_intervals"} in spec["inputs"]
    assert "theme-toggle" not in str(spec)


# --- 🔗 paste a link -----------------------------------------------------------------
@pytest.mark.parametrize("text,want", [
    ("https://www.themoviedb.org/tv/1399-game-of-thrones", ("tmdb_tv", "1399")),
    ("https://www.themoviedb.org/movie/438631-dune?language=en", ("tmdb_movie", "438631")),
    ("https://www.imdb.com/title/tt0944947/", ("imdb", "tt0944947")),
    ("imdb.com/title/tt15239678/?ref_=nv", ("imdb", "tt15239678")),
    ("https://store.steampowered.com/app/1091500/Cyberpunk_2077/", ("steam", "1091500")),
    ("https://myanimelist.net/anime/52991/Sousou_no_Frieren", ("mal", "52991")),
    ("Game of Thrones", None), ("dune 2021", None), ("https://example.com/x", None),
])
def test_parse_links(text, want):
    assert media_links.parse(text) == want


def test_plus_index_for_each_site(monkeypatch):
    def tmdb(path, **params):
        return {"/tv/1399": {"name": "Game of Thrones"}, "/movie/438631": {"title": "Dune"},
                "/find/tt0944947": {"tv_results": [{"id": 1399, "name": "Game of Thrones"}]},
                "/find/tt1": {"tv_episode_results": [{"show_id": 1399}]}}.get(path, {})

    monkeypatch.setattr(media_links, "_tmdb", tmdb)
    monkeypatch.setattr(media_links.http, "get_json",
                        lambda url, **k: {"data": {"title": "Sousou no Frieren", "title_english": "Frieren"}})
    assert media_links.plus_index("https://www.themoviedb.org/tv/1399") == ("", "tv|1399|Game of Thrones")
    assert media_links.plus_index("https://themoviedb.org/movie/438631") == ("", "movie|438631|Dune")
    assert media_links.plus_index("https://imdb.com/title/tt0944947/") == ("", "tv|1399|Game of Thrones")
    assert media_links.plus_index("https://imdb.com/title/tt1/") == ("", "tv|1399|Game of Thrones")
    assert media_links.plus_index("https://myanimelist.net/anime/52991") == ("", "anime|52991|Frieren")
    msg, idx = media_links.plus_index("https://www.themoviedb.org/tv/5")
    assert idx is None and "Couldn't find" in msg


def test_steam_link_carries_its_exact_date(monkeypatch):
    from tv_calendar.api import steam_wishlist

    item = {"appid": 1091500, "name": "Cyberpunk 2", "release": {
        "is_coming_soon": True, "coming_soon_display": "date_full", "steam_release_date": 1798761600}}
    monkeypatch.setattr(steam_wishlist, "_store_items", lambda ids: {1091500: item})
    msg, idx = media_links.plus_index("https://store.steampowered.com/app/1091500/x/")
    game = steam_wishlist.parse_store_item(item)
    when = game.exact_date.isoformat() if game.exact_date else ""
    assert idx == f"steam|1091500@{when}|Cyberpunk 2"


def test_link_card_is_added_automatically(monkeypatch):
    monkeypatch.setattr(search_cb.media_links, "plus_index", lambda q: ("", "tv|1399|Game of Thrones"))
    card = search_cb._link_result("https://www.themoviedb.org/tv/1399")[0]
    plus = next(n for n in _walk(card) if isinstance(getattr(n, "id", None), dict)
                and n.id["type"] == "add-show-button")
    assert plus.id["index"] == "tv|1399|Game of Thrones" and "tvc-autoadd" in plus.className
    monkeypatch.setattr(search_cb.media_links, "plus_index", lambda q: ("Couldn't find that show on TMDB.", None))
    note = search_cb._link_result("https://www.themoviedb.org/tv/5")[0]
    assert "tvc-link-note--error" in note.className


def test_link_search_skips_the_normal_search(monkeypatch):
    import dash
    app = dash.Dash(__name__)
    search_cb.register(app)
    fn = next(v for k, v in app.callback_map.items() if k.startswith("..search-results.children"))["callback"]
    monkeypatch.setattr(search_cb, "fetch_and_format_tv", lambda *a, **k: pytest.fail("searched"))
    monkeypatch.setattr(search_cb.media_links, "plus_index", lambda q: ("", "movie|438631|Dune"))
    out = fn.__wrapped__("https://www.themoviedb.org/movie/438631", [], ["dark"])
    assert out[1] == [] and "tvc-result" in out[0][0].className


# --- filters + wheel -----------------------------------------------------------------
def test_filter_css_hides_each_kind_and_watched():
    css = ce.CALENDAR_EXTRAS_CSS
    for kind in ("tv", "movie", "anime", "game"):
        assert f"html.tvc-hide-{kind} #calendar-grid .tvc-ev--{kind} {{ display: none !important; }}" in css
    assert "html.tvc-only-unwatched #calendar-grid .tvc-ev:has(.tvc-ev-check input:checked)" in css
    assert "__KIND_HIDE__" not in css


@pytest.mark.parametrize("data,want", [
    ({"month": "2027-03", "t": 1}, (2027, 3)), ({"month": "2027-13"}, None),
    ({"month": "x"}, None), (None, None), ({}, None),
])
def test_parse_jump(data, want):
    assert ce.parse_jump(data) == want


def test_layout_and_calendar_wiring():
    from tv_calendar.app import create_app
    app = create_app(refresh_air_dates=False, defer_data=True)
    layout = app.layout() if callable(app.layout) else app.layout
    ids = {n.id for n in _walk(layout) if isinstance(getattr(n, "id", None), str)}
    assert {ce.FILTER_BUTTON_ID, ce.FILTER_MENU_ID, ce.MONTH_JUMP_ID} <= ids
    cal = next(v for k, v in app.callback_map.items() if "month-title" in k)
    assert {"id": ce.MONTH_JUMP_ID, "property": "data"} in cal["inputs"]
    assert ce.CALENDAR_EXTRAS_CSS in INDEX_CSS
    assert ce.CALENDAR_EXTRAS_SCRIPT in app.index_string
    assert "innerHTML" not in ce.CALENDAR_EXTRAS_SCRIPT


def test_month_jump_moves_the_calendar(monkeypatch):
    import dash
    from dash._callback_context import context_value
    from dash._utils import AttributeDict
    from tv_calendar.callbacks import calendar_cb
    from tv_calendar.state import state

    app = dash.Dash(__name__)
    calendar_cb.register(app)
    fn = next(v for k, v in app.callback_map.items() if "month-title" in k)["callback"]
    monkeypatch.setattr(calendar_cb, "load_current_data", lambda: pd.DataFrame())
    monkeypatch.setattr(calendar_cb, "build_tv_and_movie_dicts_by_day_show", lambda d: ({}, {}))
    monkeypatch.setattr(calendar_cb, "generate_calendar_from_dicts", lambda *a: ({}, 31))
    monkeypatch.setattr(calendar_cb, "create_calendar_grid", lambda *a, **k: [])
    before = (state.current_year, state.current_month)
    try:
        context_value.set(AttributeDict(triggered_inputs=[{"prop_id": "month-jump.data", "value": 1}]))
        out = fn.__wrapped__(0, 0, 0, 0, 0, 0, None, 0, {"month": "2029-02", "t": 1}, 0, 0, [])
        assert out[1] == "February 2029"
    finally:
        state.current_year, state.current_month = before


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_script_parses(tmp_path):
    f = tmp_path / "x.js"
    f.write_text(ce.CALENDAR_EXTRAS_SCRIPT.removeprefix("<script>").removesuffix("</script>"), encoding="utf-8")
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("value,kind", [("anime", "anime"), ("not anime", "tv"), ("", "tv"), ("yes", "anime")])
def test_anime_entries_get_the_anime_kind(value, kind):
    """The schedule writes isAnime = "anime" / "not anime"; the calendar used to
    look for "yes", so anime never got its colour (or the Anime filter)."""
    assert calendar_view.event_kind({"isAnime": value, "media_type": "tv"}) == kind
    assert calendar_view.event_kind({"isAnime": value, "media_type": "movie"}) == ("anime" if kind == "anime" else "movie")
