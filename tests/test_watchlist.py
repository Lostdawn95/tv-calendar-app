"""Watchlist membership: the "already on your list" marker."""
from __future__ import annotations

import pandas as pd
import pytest

from tv_calendar.domain.watchlist import TrackedEntry, WatchlistIndex, normalise
from tv_calendar.ui import badges


@pytest.fixture
def frame():
    return pd.DataFrame([
        {"Name": "Rick and Morty", "TMDB ID": 60625, "Type": "tv",
         "Show ID": "tv-60625", "Watched": "01/01/2026,08/01/2026"},
        {"Name": "The Bear", "TMDB ID": 136315, "Type": "tv",
         "Show ID": "tv-136315", "Watched": ""},
        {"Name": "Marvel's Wolverine", "TMDB ID": None, "Type": "game",
         "Show ID": "game-marvel-s-wolverine", "Watched": ""},
    ])


class TestNormalise:
    @pytest.mark.parametrize("raw,expected", [
        ("Rick and Morty", "rick and morty"),
        ("RICK AND MORTY", "rick and morty"),
        ("Marvel's Daredevil: Born Again", "marvel s daredevil born again"),
        ("The Bear", "bear"),                    # leading article dropped
        ("Dune (2021)", "dune"),                 # trailing year dropped
        ("Attack on Titan NEW!", "attack on titan"),   # scraper suffix dropped
        ("  spaced   out  ", "spaced out"),
        ("", ""),
    ])
    def test_folding(self, raw, expected):
        assert normalise(raw) == expected

    def test_accents_are_folded(self):
        assert normalise("Pokémon") == normalise("Pokemon")


class TestMatching:
    def test_exact_name(self, frame):
        assert WatchlistIndex(frame).contains("Rick and Morty")

    def test_case_and_punctuation_insensitive(self, frame):
        index = WatchlistIndex(frame)
        assert index.contains("RICK AND MORTY")
        assert index.contains("rick & morty".replace("&", "and"))

    def test_scraper_suffix_still_matches(self, frame):
        """The Upcoming TV Shows scrape appends 'NEW!' to titles."""
        assert WatchlistIndex(frame).contains("Rick and Morty NEW!")

    def test_year_suffix_still_matches(self, frame):
        assert WatchlistIndex(frame).contains("Rick and Morty (2026)")

    def test_by_tmdb_id_even_when_the_name_differs(self, frame):
        """Sources disagree on titles; the id is authoritative."""
        assert WatchlistIndex(frame).contains("Completely Different", 60625)

    def test_id_wins_over_name(self, frame):
        found = WatchlistIndex(frame).find("The Bear", 60625)
        assert found.name == "Rick and Morty"

    def test_absent_title_is_not_matched(self, frame):
        assert not WatchlistIndex(frame).contains("Some Show That Isn't There")

    def test_rows_without_an_id_still_match_by_name(self, frame):
        """Games carry no TMDB id at all."""
        assert WatchlistIndex(frame).contains("Marvel's Wolverine")

    def test_watched_count_is_counted(self, frame):
        assert WatchlistIndex(frame).find("Rick and Morty").watched_count == 2
        assert WatchlistIndex(frame).find("The Bear").watched_count == 0


class TestRobustness:
    def test_no_frame(self):
        assert len(WatchlistIndex(None)) == 0
        assert not WatchlistIndex(None).contains("Anything")

    def test_empty_frame(self):
        assert len(WatchlistIndex(pd.DataFrame())) == 0

    def test_rows_with_blank_names_are_skipped(self):
        frame = pd.DataFrame([{"Name": "", "TMDB ID": 1, "Type": "tv",
                               "Show ID": "x", "Watched": ""}])
        assert len(WatchlistIndex(frame)) == 0

    def test_unparseable_id_does_not_raise(self):
        frame = pd.DataFrame([{"Name": "Odd", "TMDB ID": "not-a-number",
                               "Type": "tv", "Show ID": "x", "Watched": ""}])
        index = WatchlistIndex(frame)
        assert index.contains("Odd")            # name still works

    def test_lookup_with_garbage_id_falls_back_to_name(self, frame):
        assert WatchlistIndex(frame).contains("The Bear", "nonsense")


class TestBadge:
    def test_renders_nothing_when_not_tracked(self):
        """Absence is the signal; a grey 'not added' pill on every row is noise."""
        assert badges.tracked_badge(None).children is None

    def test_shows_watched_count_when_present(self):
        entry = TrackedEntry(name="X", media_type="tv", show_id="tv-1", watched_count=7)
        assert "7 watched" in badges.tracked_badge(entry).children

    def test_plain_label_when_nothing_watched(self):
        entry = TrackedEntry(name="X", media_type="tv", show_id="tv-1")
        assert badges.tracked_badge(entry).children == "✓ On your list"

    def test_compact_variant_is_just_a_tick(self):
        entry = TrackedEntry(name="X", media_type="tv", show_id="tv-1")
        assert badges.tracked_badge(entry, compact=True).children == "✓"


class TestShowIdNaNHandling:
    """A row added but not yet through identity assignment has a blank Show ID.

    pandas renders that as float NaN, and ``str()`` turns it into the literal
    "nan". Stored as a countdown reference it silently matches nothing, so the
    countdown never renders.
    """

    @pytest.mark.parametrize("blank", [float("nan"), None, "", "nan", "NaN", "None", "<NA>"])
    def test_blank_show_ids_become_empty_string(self, blank):
        frame = pd.DataFrame([{"Name": "Fresh Row", "TMDB ID": None, "Type": "game",
                               "Show ID": blank, "Watched": ""}])
        assert WatchlistIndex(frame).find("Fresh Row").show_id == ""

    def test_a_real_show_id_survives(self):
        frame = pd.DataFrame([{"Name": "Wolverine", "TMDB ID": None, "Type": "game",
                               "Show ID": "game-marvel-s-wolverine", "Watched": ""}])
        assert WatchlistIndex(frame).find("Wolverine").show_id == "game-marvel-s-wolverine"
