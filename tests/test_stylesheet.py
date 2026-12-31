"""The injected stylesheet must stay structurally valid.

A malformed stylesheet fails *silently* — the browser discards the bad rule
(or everything after it) with no error anywhere in Python, and the app looks
subtly wrong with nothing to debug. These tests catch the failure modes that
are invisible from the server side.
"""
from __future__ import annotations

import re

from tv_calendar.ui.assets_css import INDEX_CSS


def _without_comments() -> str:
    """CSS with /* ... */ comments stripped — comment text mentioning a tag
    name would otherwise be counted as a real tag."""
    return re.sub(r"/\*.*?\*/", "", INDEX_CSS, flags=re.S)


class TestNoPrematureStyleClosure:
    """<style> is an HTML "raw text" element: the browser's parser looks for
    the literal characters `</style` to end it, with zero awareness of CSS
    comment syntax. A `/* ... */` comment mentioning "</style>" as text —
    exactly what happened here — closes the real stylesheet early, and
    every rule after that point renders as plain visible page text instead
    of being applied as CSS. This is the opposite check from
    TestStylesheetStructure above, which deliberately strips comments
    first (right for asking "is this valid CSS", wrong for asking "what
    will the browser's HTML parser actually do") — which is exactly why
    that suite didn't catch this the first time.
    """

    def test_the_raw_css_source_contains_the_closing_sequence_exactly_once(self):
        """Comments included, on purpose — the browser doesn't skip them."""
        matches = re.findall(r"</style", INDEX_CSS, re.I)
        assert len(matches) == 1

    def test_the_full_rendered_page_html_has_exactly_one_closing_style_tag(self):
        import tv_calendar.app as app_module
        app = app_module.create_app(refresh_air_dates=False)
        matches = re.findall(r"</style", app.index_string, re.I)
        assert len(matches) == 1

    def test_the_style_block_is_fully_contained_within_head(self):
        import tv_calendar.app as app_module
        app = app_module.create_app(refresh_air_dates=False)
        idx = app.index_string
        head = idx[idx.find("<head>"):idx.find("</head>") + len("</head>")]
        assert head.count("<style>") == 1
        assert head.count("</style>") == 1

    def test_nothing_trails_after_the_closing_html_tag(self):
        """The other half of the original bug: app.py used to do
        `app.index_string += INDEX_CSS`, which appended the whole stylesheet
        AFTER Dash's default template's closing </html> tag — invalid
        placement that different browsers recovered from inconsistently."""
        import tv_calendar.app as app_module
        app = app_module.create_app(refresh_air_dates=False)
        idx = app.index_string
        tail = idx[idx.rfind("</html>") + len("</html>"):]
        assert tail.strip() == ""


class TestStylesheetStructure:
    def test_exactly_one_style_tag_pair(self):
        stripped = _without_comments()
        assert stripped.count("<style>") == 1
        assert stripped.count("</style>") == 1

    def test_braces_are_balanced(self):
        """An unbalanced brace silently kills every rule after it."""
        stripped = _without_comments()
        assert stripped.count("{") == stripped.count("}")

    def test_opens_and_closes_correctly(self):
        assert INDEX_CSS.strip().startswith("<style>")
        assert INDEX_CSS.strip().endswith("</style>")

    def test_comments_are_all_closed(self):
        assert INDEX_CSS.count("/*") == INDEX_CSS.count("*/")


class TestDarkModePreserved:
    """The design layer was appended after the dark-mode cascade and must
    not have displaced any of it — that work predates this redesign and is
    the user's own."""

    def test_theme_toggle_switch_rules_present(self):
        assert "#theme-toggle label:has(input:checked)" in INDEX_CSS
        assert "#theme-toggle label::after" in INDEX_CSS

    def test_dark_mode_cascade_present(self):
        assert "body:has(#theme-toggle input:checked) .card" in INDEX_CSS
        assert "body:has(#theme-toggle input:checked) .card-header" in INDEX_CSS

    def test_tooltip_rules_present(self):
        assert ".dash-tooltip-wrap" in INDEX_CSS
        assert ".dash-tooltip-content" in INDEX_CSS

    def test_global_top_gap_reset_present(self):
        assert "GLOBAL RESET FOR TOP GAP" in INDEX_CSS


class TestDesignLayer:
    def test_design_layer_present(self):
        assert "DESIGN LAYER" in INDEX_CSS

    def test_sets_a_real_ui_font_stack(self):
        """Bootstrap's default can fall back to a serif in some browsers,
        which is the single biggest 'unpolished' tell."""
        assert "-apple-system" in INDEX_CSS
        assert "Segoe UI" in INDEX_CSS

    def test_dark_mode_gets_its_own_inverted_shadows(self):
        """A light-mode shadow is invisible on a dark surface — depth in
        dark UI needs a deeper shadow and a lighter border."""
        assert "body:has(#theme-toggle input:checked) .card {" in INDEX_CSS

    def test_respects_reduced_motion(self):
        assert "prefers-reduced-motion" in INDEX_CSS

    def test_has_focus_visible_styles_for_keyboard_users(self):
        assert "focus-visible" in INDEX_CSS

    def test_design_layer_is_last_so_it_wins(self):
        """Appended after the theme rules, so its property overrides apply
        without needing to outrank them on specificity."""
        assert INDEX_CSS.index("DESIGN LAYER") > INDEX_CSS.index("DARK MODE")
