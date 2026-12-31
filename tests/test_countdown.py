"""Countdown domain logic — pure, so no workbook or network is needed."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from tv_calendar.domain.countdown import (
    CountdownEvent,
    parse_date,
    resolve_countdowns,
    show_options,
)


@pytest.fixture
def frame():
    return pd.DataFrame([
        # Relative to today: a fixed date eventually passes and the countdown
        # (correctly) drops it, which is how these tests used to break.
        {"Name": "Marvel's Wolverine", "Type": "game", "Show ID": "game-wolverine",
         "Start date": _in_days(60)},
        {"Name": "Rick and Morty", "Type": "tv", "Show ID": "tv-60625",
         "Start date": "25/05/2026"},
        {"Name": "Dune: Part Three", "Type": "movie", "Show ID": "movie-1",
         "Start date": "19/12/2026"},
    ])


def _in_days(n: int) -> str:
    return (date.today() + timedelta(days=n)).strftime("%d/%m/%Y")


class TestParseDate:
    def test_workbook_format_is_day_first(self):
        assert parse_date("03/10/2026") == date(2026, 10, 3)

    def test_accepts_iso_for_hand_edited_rows(self):
        assert parse_date("2026-10-03") == date(2026, 10, 3)

    def test_accepts_real_datetimes_from_excel(self):
        assert parse_date(datetime(2026, 10, 3, 12, 0)) == date(2026, 10, 3)

    @pytest.mark.parametrize("bad", [None, "", "tomorrow", "31/31/2026"])
    def test_unparseable_returns_none(self, bad):
        assert parse_date(bad) is None


class TestCountdownText:
    @pytest.mark.parametrize("offset,expected", [
        (0, "Today"),
        (1, "Tomorrow"),          # not "In 1 days"
        (-1, "Yesterday"),
        (9, "In 9 days"),
        (-3, "3 days ago"),
    ])
    def test_phrasing(self, offset, expected):
        event = CountdownEvent(
            label="x", when=date.today() + timedelta(days=offset),
            icon="📅", source="custom",
        )
        assert event.countdown_text == expected


class TestResolve:
    def test_custom_event_uses_its_own_date(self, frame):
        events = resolve_countdowns(
            [{"Label": "Birthday", "Date": _in_days(10), "Source": "custom", "Icon": "🎂"}],
            frame,
        )
        assert len(events) == 1
        assert events[0].label == "Birthday"
        assert events[0].days_until == 10

    def test_pinned_show_reads_date_from_the_sheet(self, frame):
        events = resolve_countdowns(
            [{"Label": "Wolverine", "Source": "show", "Show ID": "game-wolverine"}],
            frame,
        )
        assert events[0].when == date.today() + timedelta(days=60)
        assert events[0].media_type == "game"

    def test_pinned_show_gets_a_type_icon_when_none_given(self, frame):
        events = resolve_countdowns(
            [{"Label": "Wolverine", "Source": "show", "Show ID": "game-wolverine"}],
            frame,
        )
        assert events[0].icon == "🎮"

    def test_explicit_icon_beats_the_default(self, frame):
        events = resolve_countdowns(
            [{"Label": "W", "Source": "show", "Show ID": "game-wolverine", "Icon": "⭐"}],
            frame,
        )
        assert events[0].icon == "⭐"

    def test_sorted_by_date_soonest_first(self, frame):
        events = resolve_countdowns([
            {"Label": "Later", "Date": _in_days(30), "Source": "custom"},
            {"Label": "Sooner", "Date": _in_days(2), "Source": "custom"},
            {"Label": "Middle", "Date": _in_days(10), "Source": "custom"},
        ], frame)
        assert [e.label for e in events] == ["Sooner", "Middle", "Later"]

    def test_past_events_are_hidden_by_default(self, frame):
        records = [{"Label": "Gone", "Date": _in_days(-30), "Source": "custom"}]
        assert resolve_countdowns(records, frame) == []
        assert len(resolve_countdowns(records, frame, include_past=True)) == 1

    def test_yesterday_survives_the_grace_period(self, frame):
        records = [{"Label": "Just missed", "Date": _in_days(-1), "Source": "custom"}]
        assert len(resolve_countdowns(records, frame)) == 1


class TestBadRowsAreSkippedNotRaised:
    """One broken row must never take the whole widget down."""

    def test_missing_date(self, frame):
        assert resolve_countdowns([{"Label": "No date", "Source": "custom"}], frame) == []

    def test_pin_to_a_deleted_show(self, frame):
        records = [{"Label": "Ghost", "Source": "show", "Show ID": "tv-does-not-exist"}]
        assert resolve_countdowns(records, frame) == []

    def test_blank_label(self, frame):
        assert resolve_countdowns([{"Label": "", "Date": _in_days(5)}], frame) == []

    def test_good_rows_survive_alongside_bad_ones(self, frame):
        events = resolve_countdowns([
            {"Label": "Broken", "Source": "show", "Show ID": "nope"},
            {"Label": "Fine", "Date": _in_days(5), "Source": "custom"},
        ], frame)
        assert [e.label for e in events] == ["Fine"]

    def test_no_frame_at_all(self):
        records = [{"Label": "Custom still works", "Date": _in_days(5), "Source": "custom"}]
        assert len(resolve_countdowns(records, None)) == 1


class TestShowOptions:
    def test_one_option_per_row_with_type_icon(self, frame):
        options = show_options(frame)
        assert len(options) == 3
        assert {"label": "🎮 Marvel's Wolverine", "value": "game-wolverine"} in options

    def test_sorted_alphabetically(self, frame):
        labels = [o["label"] for o in show_options(frame)]
        assert labels == sorted(labels, key=str.lower)

    def test_rows_without_a_show_id_are_skipped(self):
        frame = pd.DataFrame([{"Name": "Orphan", "Type": "tv", "Show ID": ""}])
        assert show_options(frame) == []

    def test_none_frame_is_safe(self):
        assert show_options(None) == []
