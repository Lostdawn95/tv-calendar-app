"""📱 Phone layout (ui/mobile.py) wiring."""
from __future__ import annotations

import re
from datetime import date

from tv_calendar.ui import mobile, page_flip
from tv_calendar.ui.assets_css import INDEX_CSS


def test_placeholders_all_filled():
    assert not re.findall(r"__[A-Z]+__", mobile.MOBILE_CSS)
    assert not re.findall(r"__[A-Z]+__", mobile.MOBILE_SCRIPT)


def test_everything_phone_only_sits_in_the_media_query():
    css = mobile.MOBILE_CSS
    before, _, rest = css.partition(f"@media (max-width: {mobile.PHONE_MAX_WIDTH}px)")
    assert rest, "media query missing"
    # Outside the query: only the rule that hides the drawer button on desktop.
    before = re.sub(r"/\*.*?\*/", "", before, flags=re.S)
    rules = [r for r in re.findall(r"([^{}]+)\{", before) if r.strip()]
    assert [r.strip() for r in rules] == [f"#right-panel > button#{mobile.DRAWER_BUTTON_ID}"]


def test_uses_the_real_stage_names():
    assert f".modal.{page_flip.STAGE_CLASS}" in mobile.MOBILE_CSS
    assert f"#{page_flip.CALENDAR_PAGE_ID}" in mobile.MOBILE_CSS


def test_every_toolbar_button_gets_a_slot():
    for bid in mobile.TOOLBAR_ORDER:
        assert f"#{bid} {{ left: calc(" in mobile.MOBILE_CSS


def test_css_is_in_the_page():
    assert mobile.MOBILE_CSS.strip()[:60] in INDEX_CSS


def test_layout_has_drawer_button_and_toolbar_ids_exist():
    from tv_calendar.ui.layout import build_layout

    ids = set()

    def walk(node):
        i = getattr(node, "id", None)
        if isinstance(i, str):
            ids.add(i)
        kids = getattr(node, "children", None)
        for k in kids if isinstance(kids, (list, tuple)) else [kids]:
            if k is not None and not isinstance(k, (str, int, float)):
                walk(k)

    walk(build_layout(calendar_grid=[], today=date(2026, 12, 21)))
    for bid in mobile.TOOLBAR_ORDER:
        assert bid in ids, bid


def test_day_cells_carry_weekday_and_empty_flag():
    import pandas as pd
    from tv_calendar.ui.calendar_view import create_calendar_grid, generate_calendar_from_dicts

    sched, n = generate_calendar_from_dicts(2026, 12, {}, {}, pd.DataFrame())
    rows = create_calendar_grid(sched, n, 2026, 12)
    cells = [td for tr in rows[1:] for td in tr.children if "tvc-day--blank" not in td.className]
    assert len(cells) == 31
    first = cells[0]
    assert "tvc-day--empty" in first.className
    num = first.children.children[0]
    assert getattr(num, "data-wd") == "Tue"   # Dec 1, 2026 is a Tuesday
