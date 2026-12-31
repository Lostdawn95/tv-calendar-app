"""Page-flip stage: the bar stays, toolbar windows become pages under it."""
from __future__ import annotations

import json
import re
import shutil
import subprocess

import dash_bootstrap_components as dbc
import pytest

from tv_calendar.ui import page_flip
from tv_calendar.ui.assets_css import INDEX_CSS


def _walk(node):
    yield node
    kids = getattr(node, "children", None)
    if kids is None:
        return
    if not isinstance(kids, (list, tuple)):
        kids = [kids]
    for k in kids:
        if hasattr(k, "_prop_names"):
            yield from _walk(k)


@pytest.fixture(scope="module")
def layout_index():
    from tv_calendar.app import create_app
    app = create_app(refresh_air_dates=False, defer_data=True)
    layout = app.layout() if callable(app.layout) else app.layout
    index = {}
    for n in _walk(layout):
        i = getattr(n, "id", None)
        if isinstance(i, str):
            index[i] = n
    return app, index


def test_every_toolbar_button_and_window_exists(layout_index):
    _, ids = layout_index
    for button, window in page_flip.STAGE_WINDOWS.items():
        assert button in ids, button
        assert window in ids, window
    for b in page_flip.HOME_BUTTONS:
        assert b in ids, b
    assert page_flip.EDIT_CANCEL in ids


def test_dbc_windows_are_stage_pages(layout_index):
    _, ids = layout_index
    for window in set(page_flip.STAGE_WINDOWS.values()) - {page_flip.EDIT_WINDOW}:
        m = ids[window]
        assert isinstance(m, dbc.Modal), window
        assert m.backdrop is False, window          # the bar stays clickable
        assert m.enforceFocus is False, window      # the search box can take focus
        assert page_flip.STAGE_CLASS in m.class_name.split(), window


def test_header_bar_is_always_open(layout_index):
    _, ids = layout_index
    st = ids["right-header-panel"].style
    assert st.get("display") == "block"
    assert "maxHeight" not in st or st["maxHeight"] not in ("0", 0)
    assert ids["right-header-collapsed"].data is False
    assert "#right-header-panel { display: block !important" in INDEX_CSS


def test_calendar_is_the_first_page(layout_index):
    _, ids = layout_index
    page = ids[page_flip.CALENDAR_PAGE_ID]
    assert any(getattr(c, "id", None) == "calendar-grid" for c in _walk(page))


def test_stage_window_is_idempotent_and_keeps_classes():
    m = dbc.Modal([], id="x", class_name="keep")
    page_flip.stage_window(m)
    page_flip.stage_window(m)
    assert m.class_name.split() == ["keep", page_flip.STAGE_CLASS]


def test_css_and_script_are_in_the_page(layout_index):
    app, _ = layout_index
    assert page_flip.PAGE_FLIP_CSS in INDEX_CSS
    assert page_flip.PAGE_FLIP_SCRIPT in app.index_string
    assert app.index_string.index(page_flip.PAGE_FLIP_SCRIPT) < app.index_string.index("</head>")
    assert "prefers-reduced-motion" in page_flip.PAGE_FLIP_CSS


def test_script_carries_the_window_map():
    m = re.search(r"var C = (\{.*?\});\n", page_flip.PAGE_FLIP_SCRIPT, re.S)
    cfg = json.loads(m.group(1))
    assert cfg["windows"] == page_flip.STAGE_WINDOWS
    assert cfg["home"] == list(page_flip.HOME_BUTTONS)
    assert cfg["page"] == page_flip.CALENDAR_PAGE_ID
    assert cfg["flipMs"] == int(page_flip.FLIP_SECONDS * 1000)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_script_parses(tmp_path):
    js = page_flip.PAGE_FLIP_SCRIPT.removeprefix("<script>").removesuffix("</script>")
    f = tmp_path / "flip.js"
    f.write_text(js, encoding="utf-8")
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


# --- card flip --------------------------------------------------------------
def test_card_flip_turns_around_the_centre_line():
    css = page_flip.PAGE_FLIP_CSS
    assert "rotateY(180deg)" in css and "rotateY(-180deg)" in css
    assert "transform-origin: 50% 50%" in css
    assert "backface-visibility: hidden" in css


def test_both_sides_fill_the_whole_stage():
    css = page_flip.PAGE_FLIP_CSS
    # The armed calendar and every window take the stage's height.
    assert "html.tvc-stage-armed #tvc-cal-page" in css
    assert css.count("height: var(--tvc-stage-height") >= 3


def test_closed_windows_leave_the_page():
    """react-bootstrap needs a transitionend from the .modal itself, or closed
    windows stay in the page, invisible, blocking clicks."""
    css = page_flip.PAGE_FLIP_CSS
    assert ".fade:not(.show) { opacity: 0.999; }" in css
    assert ":not(.show) { pointer-events: none; }" in css


def test_content_remeasures_after_a_flip():
    assert "dispatchEvent(new Event('resize'))" in page_flip.PAGE_FLIP_SCRIPT


# --- window skin ------------------------------------------------------------
def test_window_skin_is_in_the_page():
    from tv_calendar.ui.window_skin import WINDOW_SKIN_CSS
    assert WINDOW_SKIN_CSS in INDEX_CSS
    assert INDEX_CSS.index(page_flip.PAGE_FLIP_CSS) < INDEX_CSS.index(WINDOW_SKIN_CSS)
    for part in (".modal-content", ".modal-header", ".modal-footer", ".tab--selected",
                 ".dash-spreadsheet-inner th", ".card"):
        assert part in WINDOW_SKIN_CSS, part


def test_window_builders_follow_the_theme_not_is_dark():
    """The same markup in both themes, so a window open during a theme switch recolours."""
    from datetime import date
    from tv_calendar.ui import upnext_modal
    from tv_calendar.ui import stats_modal, library_modal, igdb_modal, diagnostics_modal, youtube_trailers
    import inspect
    assert upnext_modal._shade(0, True) == upnext_modal._shade(0, False) == "var(--tvc-heat-0)"
    assert upnext_modal._shade(1, True) == "var(--tvc-heat-4)"
    for mod in (stats_modal, library_modal, igdb_modal, diagnostics_modal, youtube_trailers, upnext_modal):
        src = inspect.getsource(mod)
        assert " if is_dark else " not in src, mod.__name__