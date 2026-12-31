"""Guards for the second GUI-responsiveness pass.

Fully offline: network calls are stubbed and nothing touches the live data
file.
"""
from __future__ import annotations

import collections
import copy
import datetime as dt
import json
import re

import dash
import pandas as pd
import pytest
from dash import html

from tv_calendar.infra import cache


# -- cache: fast copy is a faithful deepcopy -------------------------------

def test_fast_copy_equals_deepcopy_and_shares_nothing():
    Point = collections.namedtuple("Point", "x y")
    value = [{"a": 1, "b": [1, 2, {"c": "x"}], "d": (1, [2]), "e": dt.date(2026, 1, 2),
              "f": None, "g": 1.5, "h": True, "p": Point(1, [2])}]
    out = cache._fast_copy(value)
    assert out == copy.deepcopy(value)
    assert type(out[0]["p"]) is Point                      # subclass kept
    out[0]["b"][2]["c"] = "mutated"
    out[0]["d"][1].append(99)
    out[0]["p"].y.append(3)
    assert value[0]["b"][2]["c"] == "x"
    assert value[0]["d"][1] == [2]
    assert value[0]["p"].y == [2]


def test_fast_copy_deep_copies_unknown_types():
    frame = pd.DataFrame({"a": [1]})
    out = cache._fast_copy({"df": frame})
    out["df"].loc[0, "a"] = 5
    assert frame.loc[0, "a"] == 1


def test_cached_lists_of_dicts_are_still_isolated():
    @cache.ttl_cache(ttl=60)
    def episodes():
        return [{"Season": 1, "Episode": 1}]

    episodes()[0]["Season"] = 99
    episodes().sort(key=lambda e: 0)
    assert episodes() == [{"Season": 1, "Episode": 1}]


# -- calendar: one episode lookup per show per render ----------------------

def test_calendar_fetches_each_shows_episodes_once(monkeypatch):
    from tv_calendar.ui import calendar_view

    calls = collections.Counter()

    def fake_details(tmdb_id):
        calls[tmdb_id] += 1
        return [{"Season": 1, "Episode": e, "Inferred Season": 1, "Inferred Episode": e}
                for e in range(1, 6)]

    monkeypatch.setattr(calendar_view, "get_show_episode_details", fake_details)
    eps = pd.DataFrame([
        {"Air Date": f"{d:02d}/03/2026", "Season": 1, "Episode": i + 1, "Title": f"E{i + 1}",
         "TMDB ID": 7, "Show ID": "tv-7"}
        for i, d in enumerate((2, 9, 16, 23, 30))
    ])
    tv = {"Monday": {"Show": eps}}
    schedule, _ = calendar_view.generate_calendar_from_dicts(2026, 3, tv, {}, pd.DataFrame())
    labels = [s["episode_label"] for day in schedule.get("Monday", {}).values() for s in day]
    assert len(labels) == 5           # every Monday still shows its episode
    assert calls[7] == 1              # ...but the list was fetched once, not per cell


# -- Rotten Tomatoes: cached on success, never on failure ------------------

class _Resp:
    def __init__(self, status, payload=None, text=""):
        self.status_code, self._payload, self.text = status, payload or {}, text
        self.ok = status == 200

    def json(self):
        return self._payload


def _rt_stub(monkeypatch, page_status):
    from tv_calendar.api import rottentomatoes as rt

    calls = []
    page = ('<script id="media-scorecard-json" type="application/json">'
            '{"criticsScore": {"score": "91"}, "audienceScore": {"score": "88"}}</script>')

    def fake_get(url, **_):
        calls.append(url)
        if "search/multi" in url:
            return _Resp(200, {"results": [{"media_type": "movie", "title": "Dune"}]})
        return _Resp(page_status, text=page)

    monkeypatch.setattr(rt.http, "get", fake_get)
    rt._rt_scores_cached.cache_clear()
    return rt, calls


def test_rt_scores_are_cached_after_a_good_answer(monkeypatch):
    rt, calls = _rt_stub(monkeypatch, 200)
    first = rt.get_rotten_tomato_scores("Dune")
    assert first == ("91", "88", "https://www.rottentomatoes.com/m/dune")
    assert rt.get_rotten_tomato_scores("Dune") == first
    assert len(calls) == 2            # one search + one page, then cache


def test_rt_transient_failure_is_returned_but_not_cached(monkeypatch):
    rt, calls = _rt_stub(monkeypatch, 503)
    assert rt.get_rotten_tomato_scores("Dune") == (None, None, "https://www.rottentomatoes.com/m/dune")
    rt.get_rotten_tomato_scores("Dune")
    assert len(calls) == 4            # retried, exactly like the uncached original


@pytest.mark.parametrize("page", ["<html>Are you a robot?</html>",
                                  '<script id="media-scorecard-json" type="application/json">{oops</script>'])
def test_rt_200_without_a_readable_scorecard_is_not_cached(monkeypatch, page):
    from tv_calendar.api import rottentomatoes as rt

    calls = []

    def fake_get(url, **_):
        calls.append(url)
        if "search/multi" in url:
            return _Resp(200, {"results": [{"media_type": "movie", "title": "Dune"}]})
        return _Resp(200, text=page)

    monkeypatch.setattr(rt.http, "get", fake_get)
    rt._rt_scores_cached.cache_clear()
    assert rt.get_rotten_tomato_scores("Dune") == (None, None, "https://www.rottentomatoes.com/m/dune")
    rt.get_rotten_tomato_scores("Dune")
    assert len(calls) == 4            # bot-check / garbled page: retried next time


def test_rt_404_is_cached(monkeypatch):
    rt, calls = _rt_stub(monkeypatch, 404)
    assert rt.get_rotten_tomato_scores("Dune") == (None, None, "https://www.rottentomatoes.com/m/dune")
    rt.get_rotten_tomato_scores("Dune")
    assert len(calls) == 2


def test_rt_network_error_still_propagates(monkeypatch):
    from tv_calendar.api import rottentomatoes as rt

    def boom(url, **_):
        raise ConnectionError("down")

    monkeypatch.setattr(rt.http, "get", boom)
    rt._rt_scores_cached.cache_clear()
    with pytest.raises(ConnectionError):
        rt.get_rotten_tomato_scores("Dune")


# -- callback wiring ------------------------------------------------------

def _registered(*modules):
    app = dash.Dash(__name__, suppress_callback_exceptions=True)
    for module in modules:
        module.register(app)
    return app


def _spec(app, name):
    for key, spec in app.callback_map.items():
        if spec["callback"].__name__ == name:
            return key, {f'{i["id"]}.{i["property"]}' for i in spec["inputs"]}, \
                {f'{s["id"]}.{s["property"]}' for s in spec.get("state", [])}
    raise AssertionError(name)


def test_result_click_no_longer_reruns_the_search_directly():
    from tv_calendar.callbacks import search

    app = _registered(search)
    _, inputs, search_states = _spec(app, "update_search_results")
    assert inputs == {"search-input.value", "media-type-filter.value"}
    # The theme is read, not listened to: results use CSS-variable colours,
    # so flipping dark mode must not re-run the (network-bound) search.
    assert "theme-toggle.value" in search_states
    outputs, _, _ = _spec(app, "unified_search_input_handler")
    assert "selected-search-entry.data" in outputs
    _, _, states = _spec(app, "handle_notifications")
    assert "selected-search-entry.data" in states and "selected-search-index.data" in states


def test_day_range_change_no_longer_bumps_refresh_trigger():
    from tv_calendar.callbacks import calendar_cb, countdown, tvshows, upcoming

    app = _registered(calendar_cb, upcoming, tvshows, countdown)
    outputs, _, _ = _spec(app, "update_day_ranges")
    assert "day-range-trigger.data" in outputs and "refresh-trigger" not in outputs
    _, tv_inputs, _ = _spec(app, "update_tvshow_results")
    assert {"day-range-trigger.data", "edit-action.data", "refresh-trigger.data"} <= tv_inputs
    _, up_inputs, _ = _spec(app, "update_upcoming_releases")
    # day-range-trigger orders Upcoming after update_day_ranges has written
    # config.UpcomingAheadDaysFromToday (cleared / zero ahead-days field).
    assert {"previous-days-input.value", "ahead-days-input.value", "edit-action.data",
            "day-range-trigger.data"} <= up_inputs
    _, cd_inputs, _ = _spec(app, "render_countdowns")
    assert "edit-action.data" in cd_inputs


def test_new_stores_are_in_the_static_layout():
    from tv_calendar.ui.layout import build_layout

    found = set()

    def walk(c):
        if isinstance(getattr(c, "id", None), str):
            found.add(c.id)
        kids = getattr(c, "children", None)
        for k in (kids if isinstance(kids, (list, tuple)) else [kids]):
            if hasattr(k, "to_plotly_json"):
                walk(k)

    walk(build_layout(calendar_grid=[], today=dt.date.today()))
    assert {"selected-search-entry", "day-range-trigger"} <= found


# -- Add uses the clicked entry even after the re-search reorders results ---

def test_add_uses_the_remembered_entry_not_a_stale_index(monkeypatch):
    from tv_calendar.callbacks import search

    added = {}
    monkeypatch.setattr(search, "add_show_to_excel",
                        lambda name, s, e, link, media_type, is_anime=False, tmdb_id=None:
                        added.update(name=name, tmdb_id=tmdb_id, media_type=media_type) or (True, "ok"))
    monkeypatch.setattr(search, "update_excel_with_air_dates", lambda path: pd.DataFrame())
    app = _registered(search)
    app.layout = html.Div()
    client = app.server.test_client()

    # After the re-search on "Dune: Part Two", index 3 now points elsewhere.
    resorted = [{"show_name": "Dune: Part Two", "media_type": "movie", "tmdb_id": 693134,
                 "start_date": "01/03/2024"}]
    entry = {"show_name": "Dune: Part Two", "media_type": "movie", "tmdb_id": 693134,
             "start_date": "01/03/2024"}
    body = {
        "output": "..notification-output.children...notification-output.style...refresh-trigger.data..."
                  "notification-hide-interval.disabled...notification-hide-interval.n_intervals..",
        "outputs": [{"id": "notification-output", "property": "children"},
                    {"id": "notification-output", "property": "style"},
                    {"id": "refresh-trigger", "property": "data"},
                    {"id": "notification-hide-interval", "property": "disabled"},
                    {"id": "notification-hide-interval", "property": "n_intervals"}],
        "inputs": [{"id": "add-button", "property": "n_clicks", "value": 1},
                   {"id": "refresh-updatable-button", "property": "n_clicks", "value": 0},
                   {"id": "notification-hide-interval", "property": "n_intervals", "value": 0},
                   # ➕ buttons on the widget cards (none rendered here).
                   []],
        "state": [{"id": "search-input", "property": "value", "value": "Dune: Part Two"},
                  {"id": "search-data-store", "property": "data", "value": resorted},
                  {"id": "selected-search-index", "property": "data", "value": 3},
                  {"id": "selected-search-entry", "property": "data", "value": entry}],
        "changedPropIds": ["add-button.n_clicks"],
    }
    res = client.post("/_dash-update-component", json=body).get_json()["response"]
    assert "added successfully" in json.dumps(res)
    assert added == {"name": "Dune: Part Two", "tmdb_id": 693134, "media_type": "movie"}

    # Without a matching remembered entry, the original index path (and its
    # message) is unchanged.
    body["state"][3]["value"] = None
    res = client.post("/_dash-update-component", json=body).get_json()["response"]
    assert "Selected index out of bounds" in json.dumps(res)


# -- served icons ----------------------------------------------------------

def test_badges_keep_data_uris_when_the_route_is_not_registered(monkeypatch):
    from tv_calendar import branding, config
    from tv_calendar.ui import badges

    monkeypatch.setattr(branding, "_served_enabled", False)
    assert badges.tmdb_icon("x").children.src == config.TMDB


def test_served_icon_route_returns_the_same_svg(monkeypatch):
    from urllib.parse import unquote

    from tv_calendar import app as app_module, branding, config
    from tv_calendar.ui import badges

    monkeypatch.setattr(branding, "_served_enabled", False)
    app = dash.Dash(__name__)
    app.layout = html.Div()   # Dash refuses any request before a layout exists
    app_module._register_icon_route(app)
    src = badges.tmdb_icon("x").children.src
    assert src.startswith(branding.ICON_ROUTE) and src.endswith(".svg")
    resp = app.server.test_client().get(src)
    assert resp.status_code == 200
    assert resp.mimetype == "image/svg+xml"
    assert "immutable" in resp.headers["Cache-Control"]
    assert resp.get_data(as_text=True) == unquote(config.TMDB.split(",", 1)[1])
    assert app.server.test_client().get(branding.ICON_ROUTE + "nope.svg").status_code == 404


# -- every class the UI emits has a rule -----------------------------------

def test_every_tvc_class_used_has_a_css_rule():
    from tv_calendar.api.watch_providers import Provider
    from tv_calendar.domain.progress import SeasonProgress, progress_bar
    from tv_calendar.ui import badges
    from tv_calendar.ui.assets_css import INDEX_CSS

    with open("tv_calendar/callbacks/upcoming.py", encoding="utf-8") as fh:
        source = fh.read()
    used = set(re.findall(r"tvc-[a-z0-9-]+", source))
    for prog in (SeasonProgress(1, 3, 3, 8), SeasonProgress(1, 1, 3, 8), SeasonProgress(1, 0, 3, 8)):
        for dark in (True, False):
            used |= set(re.findall(r"tvc-[a-z0-9-]+", json.dumps(progress_bar(prog, dark).to_plotly_json(),
                                                              default=lambda o: o.to_plotly_json())))
    try:
        provider = Provider(name="N", logo_url="u", link="l", offer_label="Stream")
    except TypeError:
        provider = None
    parts = [badges.tmdb_icon("x"), badges.network_logo("u", "#555")]
    if provider is not None:
        parts.append(badges.provider_badges([provider]))
    for part in parts:
        used |= set(re.findall(r"tvc-[a-z0-9-]+", json.dumps(part.to_plotly_json(),
                                                          default=lambda o: o.to_plotly_json())))
    used = {u.rstrip("-") for u in used if not u.endswith("-")}
    # f-string families (e.g. tvc-upc-card-{theme}) are expanded by the
    # rendered progress bars above; the upcoming card theme pair:
    used |= {"tvc-upc-card-light", "tvc-upc-card-dark"}
    missing = sorted(c for c in used if f".{c} " not in INDEX_CSS and f".{c}{{" not in INDEX_CSS)
    assert not missing, missing


# -- the Box Office "Marvel" filter has its data source again --------------

def test_box_office_marvel_source_exists():
    from tv_calendar import config, func

    assert callable(func.fetch_marvel_movies_tmdb_only)
    assert len(config.PRE_MCU_MOVIE_IDS) == 22
