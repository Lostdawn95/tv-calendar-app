"""MCU Phase-by-Phase widget: domain data and rendering."""
from __future__ import annotations

import pytest

from tv_calendar.domain.mcu_phases import (
    MCU_PHASES,
    PHASE_ACCENTS,
    EntryStatus,
    PhaseEntry,
    Phase,
    compute_all_progress,
    compute_phase_progress,
)
from tv_calendar.ui import mcu_phases as ui


class TestPhaseData:
    def test_six_phases_present(self):
        assert [p.number for p in MCU_PHASES] == [1, 2, 3, 4, 5, 6]

    def test_every_phase_has_entries(self):
        assert all(len(p.entries) > 0 for p in MCU_PHASES)

    def test_every_phase_has_an_accent(self):
        for p in MCU_PHASES:
            primary, secondary = p.accent
            assert primary.startswith("#")
            assert secondary.startswith("#")

    def test_saga_grouping(self):
        assert MCU_PHASES[0].saga == "Infinity Saga"
        assert MCU_PHASES[2].saga == "Infinity Saga"
        assert MCU_PHASES[3].saga == "Multiverse Saga"
        assert MCU_PHASES[5].saga == "Multiverse Saga"

    def test_no_duplicate_tmdb_ids_within_a_single_phase(self):
        """Two different entries in the SAME phase sharing an id would be a
        real data bug; a show appearing across different phases (e.g. Loki
        S1 in Phase 4, S2 in Phase 5) is expected and not checked here."""
        for phase in MCU_PHASES:
            ids = [e.tmdb_id for e in phase.entries if e.tmdb_id]
            assert len(ids) == len(set(ids)), f"Phase {phase.number} has a duplicate id"

    def test_unconfirmed_phase_6_entries_are_marked(self):
        phase_6 = MCU_PHASES[5]
        assert any(not e.confirmed for e in phase_6.entries)

    def test_phase_1_is_fully_confirmed(self):
        """The Infinity Saga is long-settled history; nothing there should
        ever carry the 'not yet locked' marker."""
        assert all(e.confirmed for e in MCU_PHASES[0].entries)

    def test_x_men_97_is_excluded(self):
        """Disney+ lists X-Men '97 alongside Phases 5-6 under the
        Multiverse Saga banner, but Wikipedia's own MCU Phase articles are
        explicit that it is 'not set in the Sacred Timeline of the MCU' —
        left out on purpose."""
        all_names = {e.name for p in MCU_PHASES for e in p.entries}
        assert "X-Men '97" not in all_names

    def test_phase_5_and_6_are_in_release_order(self):
        """Sourced from Wikipedia's Phase Five/Six articles — this is a
        regression guard against the ordering mistakes caught while
        rebuilding this data (Guardians Vol. 3 before Secret Invasion,
        Deadpool & Wolverine before Agatha All Along)."""
        phase_5_names = [e.name for e in MCU_PHASES[4].entries]
        assert phase_5_names.index("Guardians of the Galaxy Vol. 3") < \
            phase_5_names.index("Secret Invasion")
        assert phase_5_names.index("Deadpool & Wolverine") < \
            phase_5_names.index("Agatha All Along")

    def test_title_and_accent_helpers(self):
        phase = Phase(1, (PhaseEntry("X", "movie"),))
        assert phase.title == "Phase 1"
        assert phase.accent == PHASE_ACCENTS[1]

    def test_unknown_phase_number_gets_a_fallback_accent(self):
        phase = Phase(99, (PhaseEntry("X", "movie"),))
        primary, secondary = phase.accent
        assert primary and secondary   # doesn't raise, doesn't return blank


class TestWatchedProgress:
    """The widget's own checklist — deliberately unrelated to the calendar.
    Watched state comes ENTIRELY from the records passed in, never from
    the Shows sheet."""

    def test_matched_by_id_is_watched(self):
        phase = Phase(1, (PhaseEntry("Iron Man", "movie", 2008, 1726),))
        watched = [{"name": "Iron Man", "tmdb_id": 1726, "media_type": "movie"}]
        progress = compute_phase_progress(phase, watched)
        assert progress.statuses[0].watched is True

    def test_unmatched_entry_is_not_watched(self):
        phase = Phase(1, (PhaseEntry("Thor", "movie", 2011, 10195),))
        progress = compute_phase_progress(phase, [])
        assert progress.statuses[0].watched is False

    def test_matches_by_name_when_no_id_on_either_side(self):
        phase = Phase(6, (PhaseEntry("Eyes of Wakanda", "tv", 2025, None),))
        watched = [{"name": "Eyes of Wakanda", "tmdb_id": None, "media_type": "tv"}]
        progress = compute_phase_progress(phase, watched)
        assert progress.statuses[0].watched is True

    def test_none_records_does_not_crash(self):
        phase = Phase(1, (PhaseEntry("Thor", "movie", 2011, 10195),))
        progress = compute_phase_progress(phase, None)
        assert progress.statuses[0].watched is False

    def test_fraction_and_counts(self):
        phase = Phase(1, MCU_PHASES[0].entries)
        watched = [{"name": "The Avengers", "tmdb_id": 24428, "media_type": "movie"}]
        progress = compute_phase_progress(phase, watched)
        assert progress.watched_count == 1
        assert progress.total_count == 6
        assert progress.fraction == pytest.approx(1 / 6)

    def test_compute_all_progress_covers_every_phase(self):
        watched = [{"name": "Thor", "tmdb_id": 10195, "media_type": "movie"}]
        all_progress = compute_all_progress(watched, MCU_PHASES)
        assert len(all_progress) == len(MCU_PHASES)
        assert [p.phase.number for p in all_progress] == [1, 2, 3, 4, 5, 6]

    def test_no_phases_argument_defaults_to_static_data(self):
        all_progress = compute_all_progress([])
        assert len(all_progress) == len(MCU_PHASES)

    def test_entry_status_defaults_to_unwatched(self):
        entry = PhaseEntry("X", "movie")
        assert EntryStatus(entry).watched is False


class TestRendering:
    def _rendered(self, progress_tuple, is_dark=True):
        import json
        out = ui.build(progress_tuple, is_dark)
        return json.loads(json.dumps(out, default=lambda o: o.to_plotly_json()))

    def _texts(self, node, acc=None):
        acc = [] if acc is None else acc
        if isinstance(node, str):
            acc.append(node)
        elif isinstance(node, (list, tuple)):
            for item in node:
                self._texts(item, acc)
        elif isinstance(node, dict):
            self._texts(node.get('props', {}).get('children'), acc)
        return acc

    def test_empty_progress_renders_nothing(self):
        out = ui.build((), True)
        assert out.children is None

    def test_renders_every_phase_title(self):
        progress = compute_all_progress([], MCU_PHASES)
        texts = self._texts(self._rendered(progress))
        for n in range(1, 7):
            assert f"Phase {n}" in texts

    def test_summary_line_shows_totals(self):
        watched = [{"name": "Iron Man", "tmdb_id": 1726, "media_type": "movie"},
                  {"name": "Thor", "tmdb_id": 10195, "media_type": "movie"}]
        progress = compute_all_progress(watched, MCU_PHASES)
        texts = self._texts(self._rendered(progress))
        summary = [t for t in texts if "watched" in t]
        assert summary
        assert "2" in summary[0]

    def test_watched_chip_shows_watched_label(self):
        watched = [{"name": "Iron Man", "tmdb_id": 1726, "media_type": "movie"}]
        progress = compute_all_progress(watched, MCU_PHASES)
        texts = self._texts(self._rendered(progress))
        assert any("Iron Man" in t and "watched" in t for t in texts)

    def test_unconfirmed_entries_show_tba(self):
        progress = compute_all_progress([], MCU_PHASES)
        texts = self._texts(self._rendered(progress))
        assert any("(TBA)" in t for t in texts)

    def test_progress_arc_is_valid_svg(self):
        import xml.etree.ElementTree as ET
        from urllib.parse import unquote
        uri = ui._progress_arc(0.5, "#ff0000", "#333333")
        svg = unquote(uri.split(",", 1)[1])
        ET.fromstring(svg)   # raises if malformed

    def test_progress_arc_handles_zero_and_full(self):
        import xml.etree.ElementTree as ET
        from urllib.parse import unquote
        for fraction in (0.0, 1.0):
            uri = ui._progress_arc(fraction, "#ff0000", "#333333")
            svg = unquote(uri.split(",", 1)[1])
            ET.fromstring(svg)

    def test_progress_arc_clamps_out_of_range_input(self):
        import xml.etree.ElementTree as ET
        from urllib.parse import unquote
        for fraction in (-0.5, 1.5):
            uri = ui._progress_arc(fraction, "#ff0000", "#333333")
            svg = unquote(uri.split(",", 1)[1])
            ET.fromstring(svg)   # must not produce an invalid dashoffset

    def test_theme_changes_chip_styling(self):
        progress = compute_all_progress([], MCU_PHASES)
        dark = self._rendered(progress, is_dark=True)
        light = self._rendered(progress, is_dark=False)
        assert dark != light
