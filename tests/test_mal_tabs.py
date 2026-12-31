"""MAL seasonal modal: tab strip + lazy per-tab rendering."""
from __future__ import annotations

import json
from datetime import date, timedelta
from unittest.mock import patch

import pytest

from tv_calendar.callbacks import mal
from tv_calendar.infra import cache, http


class _FakeApp:
    def __init__(self):
        self.fns = []

    def callback(self, *args, **kwargs):
        def deco(fn):
            self.fns.append(fn)
            return fn
        return deco


@pytest.fixture
def callbacks(monkeypatch):
    """Register the MAL callbacks against a stub app, with AniList mocked."""
    calls = []

    def fake_post(url, json=None, **kwargs):
        variables = (json or {}).get("variables", {})
        season = str(variables.get("season", "")).capitalize()
        year = variables.get("seasonYear")
        calls.append((season, year) if variables else "radar")

        class _Resp:
            def raise_for_status(self): pass
            def json(self):
                soon = date.today() + timedelta(days=5)     # inside 🔜 Coming up
                return {"data": {"Page": {"media": [{
                    "title": {"romaji": f"{season}-{year}-ANIME", "english": None},
                    "episodes": 12, "averageScore": 80, "description": "d",
                    "coverImage": {"large": "https://a/x.jpg"},
                    "siteUrl": f"https://anilist.co/{season}{year}",
                    "studios": {"nodes": [{"name": "Studio X"}]},
                    "startDate": {"year": soon.year, "month": soon.month, "day": soon.day},
                }]}}}
        return _Resp()

    def no_news(*args, **kwargs):
        raise RuntimeError("offline")

    monkeypatch.setattr(http, "post", fake_post)
    monkeypatch.setattr(http, "get", no_news)          # 📰 feeds: tests stay offline
    cache.invalidate_all()
    app = _FakeApp()
    mal.register(app)
    yield app.fns[0], app.fns[1], calls
    cache.invalidate_all()


def _open(toggle):
    with patch.object(mal.ctx.__class__, "triggered_id",
                      property(lambda self: "open-mal-btn")):
        is_open, content, controls = toggle(1, 0, False)
        assert controls == {"display": "none"}          # the radar has no sort / filter row
        return is_open, content


def test_modal_opens_with_radar_coming_up_and_four_seasons(callbacks):
    toggle, _, _ = callbacks
    is_open, content = _open(toggle)
    assert is_open
    tabs = content.children[0]
    assert tabs.id == "mal-season-tabs"
    assert len(tabs.children) == 6
    assert tabs.children[0].tab_id == mal.RADAR_TAB
    assert tabs.children[1].tab_id == mal.COMING_TAB


def _next_seasons():
    """This season and the next: what 🔜 Coming up covers."""
    from tv_calendar.api.anime_seasons import current_season, surrounding_seasons

    return [(t["season"], t["year"]) for t in surrounding_seasons(*current_season())[1:3]]


def test_radar_tab_is_active(callbacks):
    toggle, _, _ = callbacks
    _, content = _open(toggle)
    tabs = content.children[0]
    labels = {t.tab_id: t.label for t in tabs.children}
    assert tabs.active_tab == mal.RADAR_TAB and labels[mal.RADAR_TAB] == "📡 Radar"
    assert labels[mal.COMING_TAB] == "🔜 Coming up"
    assert sum("(Current Season)" in label for label in labels.values()) == 1


def test_late_in_a_season_the_next_one_opens():
    from datetime import date
    from tv_calendar.ui.anime_chart import default_tab_offset

    assert default_tab_offset(date(2026, 12, 20)) == 1      # Winter is next week
    assert default_tab_offset(date(2026, 11, 20)) == 0
    assert default_tab_offset(date(2026, 3, 15)) == 1


def test_body_placeholder_exists(callbacks):
    """The shared body Div is what per-tab content renders into."""
    toggle, _, _ = callbacks
    _, content = _open(toggle)
    assert content.children[1].children.id == "mal-season-body"


def test_radar_renders_on_open(callbacks):
    """Regression: the modal must show something immediately.

    A previous version rendered nothing on open and relied entirely on the tab
    callback firing for a just-created component. When that didn't happen the
    modal opened completely empty.
    """
    toggle, _, _ = callbacks
    _, content = _open(toggle)
    body = content.children[1].children
    assert body.id == "mal-season-body"
    assert body.children is not None, "modal opened with an empty body"


def test_coming_up_renders_the_next_two_seasons(callbacks):
    _, render_tab, calls = callbacks
    body, controls = render_tab(mal.COMING_TAB, quiet=["quiet"])
    assert controls == {}
    blob = json.dumps(body.to_plotly_json(), default=str)
    for season, year in _next_seasons():
        assert f"{season}-{year}-ANIME" in blob
    assert "Premieres in 5 days" in blob
    assert sorted(c for c in calls if c != "radar") == sorted(_next_seasons())


def test_opening_fetches_only_the_radar(callbacks):
    """One request on open (the radar) — not one per tab."""
    toggle, _, calls = callbacks
    _open(toggle)
    assert calls == ["radar"]


def test_every_tab_renders_its_own_season(callbacks):
    """Regression: clicking a tab used to leave 'Select this tab to load…'."""
    toggle, render_tab, _ = callbacks
    _, content = _open(toggle)
    for tab in content.children[0].children[2:]:
        rendered, controls = render_tab(tab.tab_id)
        assert controls == {}
        blob = json.dumps(rendered.to_plotly_json(), default=str)
        season, year = tab.tab_id.replace("tab-", "").split("-")
        assert f"{season.capitalize()}-{year}-ANIME" in blob
        assert "Select this tab" not in blob


def test_repeat_click_is_cached(callbacks):
    toggle, render_tab, calls = callbacks
    _, content = _open(toggle)
    tab_id = content.children[0].children[3].tab_id
    render_tab(tab_id)
    before = len(calls)
    render_tab(tab_id)
    assert len(calls) == before


def test_unknown_tab_id_is_ignored(callbacks):
    from dash.exceptions import PreventUpdate

    _, render_tab, _ = callbacks
    for bad in (None, "", "garbage"):
        with pytest.raises(PreventUpdate):
            render_tab(bad)


def test_modal_opens_even_when_every_provider_is_down(monkeypatch):
    """It must never open blank, and never raise."""
    def dead(*args, **kwargs):
        raise RuntimeError("504 Gateway Time-out")

    monkeypatch.setattr(http, "post", dead)
    monkeypatch.setattr(http, "get", dead)
    monkeypatch.setattr(http, "get_json", lambda *a, **k: None)
    cache.invalidate_all()

    app = _FakeApp()
    mal.register(app)
    toggle, render_tab = app.fns[0], app.fns[1]

    is_open, content = _open(toggle)
    blob = json.dumps(content.to_plotly_json(), default=str)
    assert is_open
    assert "mal-season-tabs" in blob          # tab strip still built
    assert len(content.children[0].children) == 6
    assert "couldn't reach AniList" in blob   # informative, not blank
    # switching tabs is safe too
    assert "Could not load" in json.dumps(
        render_tab("tab-fall-2026")[0].to_plotly_json(), default=str)
    assert "Could not load" in json.dumps(
        render_tab(mal.COMING_TAB)[0].to_plotly_json(), default=str)
    cache.invalidate_all()
