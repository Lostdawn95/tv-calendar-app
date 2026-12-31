"""Watch time calculator and the genre/decade/network breakdown."""
from __future__ import annotations

import pytest

from tv_calendar.api.filler_list import _parse_filler_count, _slugify
from tv_calendar.api.tmdb import MediaProfile
from tv_calendar.domain.media_breakdown import compute_breakdown
from tv_calendar.domain.watchtime import compute_watch_time, format_hm, format_watch_time


class TestFormatHM:
    @pytest.mark.parametrize("minutes,expected", [
        (0, "0h 00m"),
        (5, "0h 05m"),
        (65, "1h 05m"),
        (1440, "24h 00m"),
        (25603, "426h 43m"),      # a genuinely long-running anime
    ])
    def test_formatting(self, minutes, expected):
        assert format_hm(minutes) == expected

    def test_negative_clamps_to_zero(self):
        assert format_hm(-10) == "0h 00m"

    def test_fractional_minutes_round(self):
        assert format_hm(59.6) == "1h 00m"


class TestComputeWatchTime:
    def test_basic_total(self):
        wt = compute_watch_time(73, 57.3)
        assert wt.total_episodes == 73
        assert wt.total_minutes == round(73 * 57.3)
        assert not wt.has_filler_data

    def test_no_filler_argument_means_unknown_not_zero(self):
        wt = compute_watch_time(20, 24)
        assert wt.filler_episodes is None
        assert wt.filler_minutes is None
        assert wt.has_filler_data is False

    def test_explicit_zero_fillers_is_known(self):
        wt = compute_watch_time(20, 24, filler_episodes=0)
        assert wt.has_filler_data is True
        assert wt.filler_episodes == 0

    def test_filler_minutes_use_the_same_rate_as_total(self):
        wt = compute_watch_time(100, 24, filler_episodes=10)
        assert wt.filler_minutes == 240

    def test_filler_count_clamped_to_total(self):
        """A stale or mismatched filler count must never exceed the episode
        count it's supposedly a subset of."""
        wt = compute_watch_time(10, 24, filler_episodes=999)
        assert wt.filler_episodes == 10

    def test_canon_episodes(self):
        wt = compute_watch_time(100, 24, filler_episodes=15)
        assert wt.canon_episodes == 85

    def test_filler_share(self):
        wt = compute_watch_time(100, 24, filler_episodes=25)
        assert wt.filler_share == 0.25

    def test_negative_inputs_clamp(self):
        wt = compute_watch_time(-5, -10)
        assert wt.total_episodes == 0
        assert wt.total_minutes == 0


class TestFormatWatchTime:
    def test_plain_title_no_bracket(self):
        wt = compute_watch_time(73, 57.3)
        text = format_watch_time(wt)
        assert "total" in text
        assert "73 episodes" in text
        assert "fillers" not in text

    def test_singular_episode(self):
        wt = compute_watch_time(1, 90)
        assert "1 episode" in format_watch_time(wt)
        assert "1 episodes" not in format_watch_time(wt)

    def test_anime_with_fillers_shows_bracket(self):
        wt = compute_watch_time(1085, 24, filler_episodes=99)
        text = format_watch_time(wt)
        assert "fillers:" in text
        assert "99 eps" in text
        assert "9%" in text

    def test_anime_confirmed_zero_fillers_shows_no_bracket(self):
        """Zero fillers reads the same as 'unknown' — a bracket saying
        '0 fillers' would just be clutter, not new information."""
        wt = compute_watch_time(12, 24, filler_episodes=0)
        assert "fillers" not in format_watch_time(wt)

    def test_unknown_filler_data_shows_no_bracket(self):
        wt = compute_watch_time(220, 23)
        assert "fillers" not in format_watch_time(wt)


class TestFillerListSlugify:
    @pytest.mark.parametrize("name,expected", [
        ("One Piece", "one-piece"),
        ("Attack on Titan: Final Season", "attack-on-titan-final-season"),
        ("Re:Zero − Starting Life in Another World", "rezero-starting-life-in-another-world"),
    ])
    def test_slugs(self, name, expected):
        assert _slugify(name) == expected


class TestFillerListParsing:
    def test_counts_filler_rows(self):
        html = """<table>
        <tr class="anime-canon"><td>1</td></tr>
        <tr class="filler"><td>2</td></tr>
        <tr class="manga-canon"><td>3</td></tr>
        <tr class="filler"><td>4</td></tr>
        </table>"""
        assert _parse_filler_count(html) == (4, 2)

    def test_no_matching_rows_returns_none(self):
        assert _parse_filler_count("<html><body>nothing here</body></html>") is None

    def test_garbage_html_returns_none(self):
        assert _parse_filler_count("<<<not html>>>") is None


class TestMediaBreakdown:
    def test_genre_shares_relative_to_genre_tag_total(self):
        """Shares are 'proportion of genre tags', not 'proportion of
        titles' — a show with 3 genres contributes 3 tags."""
        profiles = [
            MediaProfile(genres=("Comedy", "Drama")),
            MediaProfile(genres=("Comedy",)),
        ]
        breakdown = compute_breakdown(profiles, titles_total=2)
        comedy = next(e for e in breakdown.genres if e.label == "Comedy")
        assert comedy.count == 2
        assert comedy.share == pytest.approx(2 / 3)

    def test_decade_bucketing(self):
        profiles = [MediaProfile(first_year=2013), MediaProfile(first_year=2019),
                   MediaProfile(first_year=2022)]
        breakdown = compute_breakdown(profiles, titles_total=3)
        labels = {e.label: e.count for e in breakdown.decades}
        assert labels == {"2010s": 2, "2020s": 1}

    def test_network_omitted_when_none_present(self):
        profiles = [MediaProfile(genres=("Drama",), network=None)]
        breakdown = compute_breakdown(profiles, titles_total=1)
        assert breakdown.networks == []

    def test_none_profiles_are_skipped_not_crashing(self):
        breakdown = compute_breakdown([None, None], titles_total=2)
        assert breakdown.genres == []
        assert breakdown.titles_covered == 0

    def test_coverage_note_reports_missing_titles(self):
        profiles = [MediaProfile(genres=("Drama",))]
        breakdown = compute_breakdown(profiles, titles_total=5)
        assert breakdown.titles_covered == 1
        assert "4" in breakdown.coverage_note

    def test_coverage_note_absent_when_everything_covered(self):
        profiles = [MediaProfile(genres=("Drama",))]
        breakdown = compute_breakdown(profiles, titles_total=1)
        assert breakdown.coverage_note is None

    def test_empty_input(self):
        breakdown = compute_breakdown([], titles_total=0)
        assert breakdown.genres == breakdown.decades == breakdown.networks == []
        assert breakdown.coverage_note is None

    def test_limit_caps_results(self):
        profiles = [MediaProfile(genres=(f"Genre{i}",)) for i in range(10)]
        breakdown = compute_breakdown(profiles, titles_total=10, limit=3)
        assert len(breakdown.genres) == 3
