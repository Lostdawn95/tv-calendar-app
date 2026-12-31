"""Upcoming Movies widget: TV-style cards, and the button ids the panel needs.

Regression: panels.GENRE_ICONS listed tiles that were never rendered
(jurassic/avp/avatar). Dash aborts every update of an input whose callback
targets a missing id, so clicking Marvel or DC loaded nothing at all.
"""
from __future__ import annotations

from datetime import date

from tv_calendar.api.franchises import UpcomingMovie
from tv_calendar.callbacks import panels
from tv_calendar.domain.watchlist import WatchlistIndex
from tv_calendar.ui import options
from tv_calendar.ui.upcoming_movies import build_movie_cards, countdown_text, merge_groups

TODAY = date(2026, 12, 20)


def _ids(component, found=None):
    found = set() if found is None else found
    cid = getattr(component, "id", None)
    if isinstance(cid, str):
        found.add(cid)
    children = getattr(component, "children", None)
    for child in children if isinstance(children, (list, tuple)) else [children]:
        if hasattr(child, "to_plotly_json"):
            _ids(child, found)
    for opt in getattr(component, "options", None) or []:
        if isinstance(opt, dict) and hasattr(opt.get("label"), "to_plotly_json"):
            _ids(opt["label"], found)
    return found


def test_every_icon_the_highlight_callback_targets_is_in_the_layout():
    import tv_calendar.app as app_module

    layout_ids = _ids(app_module.create_app(refresh_air_dates=False).layout)
    missing = [i for i in panels._GENRE_ICON_IDS if i not in layout_ids]
    assert not missing, missing


def test_buttons_and_icon_list_agree():
    assert [o["value"] for o in options.GENRE_FILTER_OPTIONS] == list(panels.GENRE_ICONS)
    assert {"marvel", "dc", "anticipated"} <= set(panels.GENRE_ICONS)


def _movie(i, title, when):
    return UpcomingMovie(tmdb_id=i, title=title, release_date=when, overview="o",
                         poster_path="/p.jpg", genre_ids=(28, 12))


def test_merge_groups_dedupes_and_orders_by_date():
    avengers = _movie(1, "Avengers: Secret Wars", date(2027, 12, 15))
    shrek = _movie(2, "Shrek 5", date(2027, 6, 30))
    rows = merge_groups({"marvel": [avengers], "anticipated": [shrek, avengers]})
    assert [m.title for m, _ in rows] == ["Shrek 5", "Avengers: Secret Wars"]
    assert dict((m.title, keys) for m, keys in rows)["Avengers: Secret Wars"] == ("marvel", "anticipated")


def test_countdown_wording_matches_tv_cards():
    assert countdown_text(date(2027, 1, 1), TODAY) == ("Releases in 12 days", "#4CAF50")
    assert countdown_text(TODAY, TODAY)[0] == "Out today"
    assert countdown_text(None, TODAY)[0] == "Date TBA"


def test_title_comes_first_and_the_tracked_badge_sits_with_the_pills():
    """The ✓ badge used to sit in front of the title, squeezing it into a
    narrow column; now the title has the top line and the badge joins the
    pill row underneath."""
    from tv_calendar.ui.upcoming_movies import _movie_card

    class Tracked:
        def find(self, name, tmdb_id):
            from types import SimpleNamespace
            return SimpleNamespace(label="On your list", name=name)

    movie = _movie(7, "The Lord of the Rings: The Hunt for Gollum", date(2027, 12, 15))
    card = _movie_card(1, movie, ("anticipated",), TODAY, False, Tracked())
    column = card.children[3].children
    assert column[0].children == "The Lord of the Rings: The Hunt for Gollum"
    pill_texts = [getattr(c, "children", None) for c in column[1].children]
    assert pill_texts[0] == "BIG RELEASE" and "✓ On your list" in pill_texts


def test_cards_are_numbered_with_add_buttons_and_genres():
    rows = merge_groups({"dc": [_movie(7, "Man of Tomorrow", date(2027, 7, 7))]})
    html_json = str(build_movie_cards(rows, False, WatchlistIndex(None), today=TODAY).to_plotly_json())
    assert "'index': 'movie|7|Man of Tomorrow'" in html_json and "add-show-button" in html_json
    assert "Action, Adventure" in html_json
    assert "'DC'" in html_json


def test_empty_state_matches_tv_widget():
    assert "No upcoming movies found" in str(build_movie_cards([], True, WatchlistIndex(None)).to_plotly_json())
