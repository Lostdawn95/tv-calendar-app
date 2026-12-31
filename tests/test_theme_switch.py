"""Light/dark switching stays instant.

Colours come from CSS variables that flip with the toggle, so the switch
itself needs no server round-trip. A server callback listening to the toggle
(as the calendar, Upcoming, Upcoming Movies, Home Releases, Countdown and
Search all used to) makes each panel recolour late, one by one, and re-runs
slow work: a full calendar rebuild, network-bound searches.
"""
from __future__ import annotations

from tv_calendar.ui import tokens
from tv_calendar.ui.assets_css import INDEX_CSS, THEME_SWITCH_SCRIPT


def _app():
    import tv_calendar.app as app_module
    return app_module.create_app(refresh_air_dates=False)


def test_no_server_callback_is_triggered_by_the_theme_toggle():
    app = _app()
    # Clientside callbacks (no Python function) run in the browser instantly
    # and are fine; only server round-trips are banned.
    offenders = [
        spec["callback"].__name__
        for spec in app.callback_map.values()
        if spec.get("callback") is not None
        and any(i["id"] == "theme-toggle" for i in spec["inputs"])
    ]
    assert offenders == []


def test_tokens_are_css_variables_defined_in_the_stylesheet():
    for value in (tokens.TEXT, tokens.TEXT_MUTED, tokens.SURFACE, tokens.SURFACE_2,
                  tokens.SURFACE_3, tokens.BORDER, tokens.BORDER_STRONG, tokens.ACCENT_SOLID):
        name = value.removeprefix("var(").removesuffix(")")
        assert f"{name}:" in INDEX_CSS


def test_dark_network_logos_get_a_light_chip_in_dark_mode():
    assert "body:has(#theme-toggle input:checked) .tvc-network-img" in INDEX_CSS


def test_switch_script_is_in_the_page_head():
    app = _app()
    head = app.index_string[:app.index_string.find("</head>")]
    assert THEME_SWITCH_SCRIPT in head
    assert "tvc-theme-switching" in INDEX_CSS
