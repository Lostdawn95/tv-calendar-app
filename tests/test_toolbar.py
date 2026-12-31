"""🧭 The toolbar: every button keeps its id, has a label and a tip, groups
don't overlap, and the phone layout lists the same buttons in the same order."""
from __future__ import annotations

from tv_calendar.ui import mobile, page_flip, toolbar
from tv_calendar.ui.assets_css import INDEX_CSS


def test_every_button_has_an_id_label_and_tip():
    ids = [t.id for t in toolbar.TOOLS]
    assert len(ids) == len(set(ids)) == 10
    assert all(t.label and t.tip and t.group in toolbar.GROUP_COLOURS for t in toolbar.TOOLS)
    # the windows the page flip opens are all still reachable
    assert set(page_flip.STAGE_WINDOWS) <= set(ids)


def test_phone_order_matches_the_toolbar():
    assert mobile.TOOLBAR_ORDER[1:] == tuple(t.id for t in toolbar.TOOLS)


def test_buttons_never_overlap_and_leave_room_for_find():
    for layout, width in ((toolbar.WIDE, 58), (toolbar.COMPACT, 34)):
        lefts, seps, end = layout
        xs = list(lefts.values())
        assert all(b - a >= width for a, b in zip(xs, xs[1:]))
        assert len(seps) == len({t.group for t in toolbar.TOOLS}) - 1
    # labels only where Today + Filter + Find (422 px measured) still fit in the
    # right panel (78 % of the window) with a scrollbar's worth to spare
    assert toolbar.WIDE[2] + 16 + 422 + 17 <= toolbar.WIDE_MIN_PX * 0.78


def test_layout_and_css_carry_the_toolbar():
    from tv_calendar.ui.layout import build_layout
    page = str(build_layout(calendar_grid=[]))
    for t in toolbar.TOOLS:
        assert f"'{t.id}'" in page and t.label in page
    assert toolbar.TOOLBAR_CSS in INDEX_CSS
    assert "#open-screen-radar-btn { left:" in toolbar.TOOLBAR_CSS
