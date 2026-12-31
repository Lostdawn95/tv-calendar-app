"""Steam most-wishlisted parsing.

Scraped source: the tests pin the parsing and, more importantly, that every
failure mode returns an empty list instead of raising. If Steam changes their
markup the tab must go quiet, not take the modal down.
"""
from __future__ import annotations

import pytest

from tv_calendar.api import steam
from tv_calendar.infra.cache import invalidate_all

ROW = """
<a href="https://store.steampowered.com/app/{appid}/x/" class="search_result_row"
   data-ds-appid="{appid}">
  <div class="col search_capsule"><img src="https://cdn/{appid}/capsule_sm_120.jpg"></div>
  <div class="col search_name"><span class="title">{title}</span>
    <p>{platforms}</p></div>
  <div class="col search_released">{released}</div>
</a>
"""

WIN = '<span class="platform_img win"></span>'
MAC = '<span class="platform_img mac"></span>'
LINUX = '<span class="platform_img linux"></span>'


def page(*rows: str) -> str:
    return f'<div id="search_resultsRows">{"".join(rows)}</div>'


def stub_response(text: str, status: int = 200, raise_on_status: bool = False):
    class Response:
        status_code = status

        def __init__(self):
            self.text = text

        def raise_for_status(self):
            if raise_on_status:
                raise RuntimeError(f"{status}")

    return Response()


@pytest.fixture
def fetch(monkeypatch):
    """Return a callable that runs the fetch against a given page body."""

    def run(text: str, limit: int = 50, art: str = "portrait", **kwargs):
        """``art`` picks which store image the fake CDN claims to have:
        "portrait", "header", or "none"."""
        invalidate_all()

        def fake_head(url, **k):
            ok = (art == "portrait" and "library_600x900" in url) or \
                 (art == "header" and "header.jpg" in url)
            return stub_response("", status=200 if ok else 404)

        monkeypatch.setattr(
            steam, "http",
            type("H", (), {
                "get": staticmethod(lambda *a, **k: stub_response(text, **kwargs)),
                "head": staticmethod(fake_head),
            }),
        )
        return steam.fetch_top_wishlisted(limit)

    return run


class TestDateParsing:
    @pytest.mark.parametrize("raw,human,has_timestamp", [
        ("25 Aug, 2026", "25 Aug 2026", True),
        ("Aug 25, 2026", "25 Aug 2026", True),
        ("25 August, 2026", "25 Aug 2026", True),
        ("Q1 2027", "Q1 2027", False),          # quarters keep their wording
        ("Coming soon", "Coming soon", False),
        ("To be announced", "To be announced", False),
        ("2027", "2027", False),
    ])
    def test_formats(self, raw, human, has_timestamp):
        parsed_human, timestamp = steam._parse_release(raw)
        assert parsed_human == human
        assert (timestamp > 0) is has_timestamp

    def test_blank_becomes_tba(self):
        assert steam._parse_release("") == ("TBA", 0)

    def test_unknown_dates_are_zero_not_epoch(self):
        """A timestamp of 0 means 'unknown', never 1 Jan 1970."""
        assert steam._parse_release("Coming soon")[1] == 0


class TestParsing:
    def test_extracts_the_basics(self, fetch):
        games = fetch(page(ROW.format(appid=1, title="Silksong",
                                      platforms=WIN, released="25 Aug, 2026")))
        assert len(games) == 1
        assert games[0].name == "Silksong"
        assert games[0].release_date_human == "25 Aug 2026"

    def test_prefers_the_portrait_art_when_it_exists(self, fetch):
        """Portrait art matches the modal's cover box, so no cropping."""
        games = fetch(page(ROW.format(appid=1091500, title="X", platforms=WIN, released="2027")),
                      art="portrait")
        assert "1091500" in games[0].cover_url
        assert games[0].cover_url.endswith("library_600x900.jpg")
        assert games[0].art_landscape is False

    def test_falls_back_to_the_wide_header_capsule(self, fetch):
        games = fetch(page(ROW.format(appid=1091500, title="X", platforms=WIN, released="2027")),
                      art="header")
        assert games[0].cover_url.endswith("header.jpg")
        assert games[0].art_landscape is True

    def test_missing_art_never_yields_a_broken_image(self, fetch):
        """Verified server-side, so the row falls back rather than 404ing."""
        games = fetch(page(ROW.format(appid=1091500, title="X", platforms=WIN, released="2027")),
                      art="none")
        assert not games[0].cover_url.endswith(("library_600x900.jpg", "header.jpg"))

    def test_bundle_rows_use_the_app_id_from_the_href(self, fetch):
        """data-ds-appid carries a *bundle* id on bundle rows; the CDN path
        built from one is dead, which is what left some rows with no art."""
        row = ROW.format(appid=4444, title="Bundle", platforms=WIN, released="2027")
        row = row.replace('data-ds-appid="4444"', 'data-ds-bundleid="99999"')
        games = fetch(page(row), art="header")
        assert "4444" in games[0].cover_url
        assert "99999" not in games[0].cover_url

    def test_reads_every_platform(self, fetch):
        games = fetch(page(ROW.format(appid=1, title="X",
                                      platforms=WIN + MAC + LINUX, released="2027")))
        assert games[0].platform == "PC, Mac, Linux"

    def test_defaults_to_pc_when_no_platform_icons(self, fetch):
        games = fetch(page(ROW.format(appid=1, title="X", platforms="", released="2027")))
        assert games[0].platform == "PC"

    def test_duplicates_are_dropped(self, fetch):
        row = ROW.format(appid=1, title="Same Game", platforms=WIN, released="2027")
        assert len(fetch(page(row, row, row))) == 1

    def test_preserves_wishlist_order(self, fetch):
        rows = [ROW.format(appid=i, title=f"Game {i}", platforms=WIN, released="2027")
                for i in range(1, 6)]
        assert [g.name for g in fetch(page(*rows))] == [f"Game {i}" for i in range(1, 6)]

    def test_no_invented_hype_number(self, fetch):
        """Steam gives a rank, not a hype count — don't render a fake one."""
        games = fetch(page(ROW.format(appid=1, title="X", platforms=WIN, released="2027")))
        assert games[0].anticipation == 0

    def test_genres_and_studio_are_empty_not_guessed(self, fetch):
        games = fetch(page(ROW.format(appid=1, title="X", platforms=WIN, released="2027")))
        assert games[0].genres == ()
        assert games[0].studios == ""


class TestLimits:
    def _many(self, count):
        return page(*[ROW.format(appid=i, title=f"G{i}", platforms=WIN, released="2027")
                      for i in range(count)])

    def test_respects_the_limit(self, fetch):
        assert len(fetch(self._many(80), limit=50)) == 50
        assert len(fetch(self._many(80), limit=5)) == 5

    def test_clamps_an_absurd_limit(self, fetch):
        assert len(fetch(self._many(200), limit=9999)) == 100

    def test_clamps_a_zero_limit(self, fetch):
        assert len(fetch(self._many(10), limit=0)) >= 1


class TestFailuresAreQuiet:
    """Every one of these must return [] rather than raise."""

    def test_network_error(self, monkeypatch):
        invalidate_all()

        def boom(*a, **k):
            raise ConnectionError("down")

        monkeypatch.setattr(steam, "http", type("H", (), {"get": staticmethod(boom)}))
        assert steam.fetch_top_wishlisted(50) == []

    def test_http_error_status(self, fetch):
        assert fetch("", status=503, raise_on_status=True) == []

    def test_layout_changed_so_no_rows_match(self, fetch):
        assert fetch("<html><body>redesigned</body></html>") == []

    def test_garbage_body(self, fetch):
        assert fetch("<<<not html>>>") == []

    def test_a_single_malformed_row_does_not_lose_the_others(self, fetch):
        good = ROW.format(appid=1, title="Good", platforms=WIN, released="2027")
        broken = '<a class="search_result_row" data-ds-appid="2"></a>'
        names = [g.name for g in fetch(page(broken, good))]
        assert "Good" in names
