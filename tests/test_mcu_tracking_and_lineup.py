"""MCU manual tracking (click without a calendar entry) and the dynamic
live-lineup merge — including the exact trap that nearly shipped a bug.
"""
from __future__ import annotations

import pytest

from tv_calendar.domain.mcu_phases import (
    CURRENT_SAGA_CLOSER_NAME,
    Phase,
    PhaseEntry,
    compute_all_progress,
    compute_phase_progress,
    merge_with_live_lineup,
)
from tv_calendar.excel.mcu_tracking import MCUTrackingRepository
from tv_calendar.ui import mcu_phases as ui


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------
class TestMCUTrackingRepository:
    def test_empty_read(self, tmp_path):
        repo = MCUTrackingRepository(str(tmp_path / "w.yaml"))
        assert repo.read() == []

    def test_add_persists(self, tmp_path):
        path = str(tmp_path / "w.yaml")
        repo = MCUTrackingRepository(path)
        repo.add("Iron Man", 1726, "movie")
        assert MCUTrackingRepository(path).read() == [
            {"name": "Iron Man", "tmdb_id": 1726, "media_type": "movie"}
        ]

    def test_remove_by_id(self, tmp_path):
        path = str(tmp_path / "w.yaml")
        repo = MCUTrackingRepository(path)
        repo.add("Iron Man", 1726, "movie")
        assert repo.remove("Iron Man", 1726) is True
        assert repo.read() == []

    def test_remove_by_name_when_no_id(self, tmp_path):
        path = str(tmp_path / "w.yaml")
        repo = MCUTrackingRepository(path)
        repo.add("Some Unannounced Show", None, "tv")
        assert repo.remove("Some Unannounced Show", None) is True
        assert repo.read() == []

    def test_remove_nonexistent_returns_false(self, tmp_path):
        repo = MCUTrackingRepository(str(tmp_path / "w.yaml"))
        assert repo.remove("Nothing", None) is False

    def test_two_paths_are_isolated(self, tmp_path):
        a = MCUTrackingRepository(str(tmp_path / "a.yaml"))
        b = MCUTrackingRepository(str(tmp_path / "b.yaml"))
        a.add("Only In A", 1, "movie")
        assert a.read() != []
        assert b.read() == []

    def test_shares_the_file_with_shows_and_countdowns(self, tmp_path):
        """Regression guard for the bug this feature surfaced: _write_doc
        used to hardcode which top-level keys it serialised, silently
        dropping any section it didn't know the name of. A round trip
        through the real yaml file must show all three sections."""
        import yaml as pyyaml
        path = str(tmp_path / "w.yaml")
        MCUTrackingRepository(path).add("Iron Man", 1726, "movie")
        with open(path) as handle:
            doc = pyyaml.safe_load(handle)
        assert set(doc.keys()) >= {"shows", "countdowns", "mcu_tracked"}
        assert doc["mcu_tracked"] == [{"name": "Iron Man", "tmdb_id": 1726, "media_type": "movie"}]


# ---------------------------------------------------------------------------
# Domain: the widget's own watched checklist, independent of the calendar
# ---------------------------------------------------------------------------
class TestWatchedToggleProgress:
    """The domain-level behaviour the click-to-mark-watched callback relies
    on — entirely independent of the calendar (no WatchlistIndex here at
    all, on purpose)."""

    def test_watched_entry_is_flagged(self):
        phase = Phase(1, (PhaseEntry("Iron Man", "movie", 2008, 1726),))
        watched = [{"name": "Iron Man", "tmdb_id": 1726, "media_type": "movie"}]
        progress = compute_phase_progress(phase, watched)
        assert progress.statuses[0].watched is True

    def test_matches_by_name_when_no_id(self):
        phase = Phase(6, (PhaseEntry("Some TBA Show", "tv", None, None, confirmed=False),))
        watched = [{"name": "Some TBA Show", "tmdb_id": None, "media_type": "tv"}]
        progress = compute_phase_progress(phase, watched)
        assert progress.statuses[0].watched is True

    def test_unwatched_entry_stays_unwatched(self):
        phase = Phase(1, (PhaseEntry("Thor", "movie", 2011, 10195),))
        progress = compute_phase_progress(phase, [])
        assert progress.statuses[0].watched is False

    def test_none_records_does_not_crash(self):
        phase = Phase(1, (PhaseEntry("Thor", "movie", 2011, 10195),))
        progress = compute_phase_progress(phase, None)
        assert progress.statuses[0].watched is False

    def test_compute_all_progress_threads_records_through(self):
        watched = [{"name": "Thor", "tmdb_id": 10195, "media_type": "movie"}]
        from tv_calendar.domain.mcu_phases import MCU_PHASES
        all_progress = compute_all_progress(watched, MCU_PHASES)
        thor = next(s for p in all_progress for s in p.statuses if s.entry.name == "Thor")
        assert thor.watched is True

    def test_the_calendar_is_never_consulted(self):
        """The whole point of the redesign: a title being a real calendar
        row has zero bearing on this widget's watched state."""
        phase = Phase(1, (PhaseEntry("The Avengers", "movie", 2012, 24428),))
        # No watched record at all — even though, in the real app, this
        # title might well be a fully-tracked row on the Shows sheet.
        progress = compute_phase_progress(phase, [])
        assert progress.statuses[0].watched is False


# ---------------------------------------------------------------------------
# UI: every chip is a clickable button now — no more inert "scheduled" state
# ---------------------------------------------------------------------------
class TestChipRendering:
    def _status(self, watched, name="Iron Man", tmdb_id=1726, confirmed=True):
        from tv_calendar.domain.mcu_phases import EntryStatus
        entry = PhaseEntry(name, "movie", 2008, tmdb_id, confirmed)
        return EntryStatus(entry, watched)

    def test_every_chip_is_a_button(self):
        for watched in (True, False):
            chip = ui._entry_chip(self._status(watched), "#3d5afe", True)
            assert chip.__class__.__name__ == "Button"

    def test_button_id_type_is_watched_toggle(self):
        chip = ui._entry_chip(self._status(False), "#3d5afe", True)
        assert chip.id["type"] == "mcu-watched-toggle"

    def test_button_id_carries_enough_to_toggle_again(self):
        chip = ui._entry_chip(self._status(False, name="Thor", tmdb_id=10195), "#3d5afe", True)
        assert chip.id == {"type": "mcu-watched-toggle", "name": "Thor",
                           "tmdb_id": 10195, "media_type": "movie"}

    def test_missing_tmdb_id_still_produces_a_valid_button_id(self):
        """A TBA entry with no tmdb_id yet must not produce a None in the
        pattern-matching id, which Dash's ALL selector cannot match against."""
        chip = ui._entry_chip(self._status(False, tmdb_id=None), "#3d5afe", True)
        assert chip.id["tmdb_id"] == 0   # sentinel, never None

    def test_watched_chip_shows_watched_label(self):
        chip = ui._entry_chip(self._status(True), "#3d5afe", True)
        texts = str(chip.children)
        assert "watched" in texts.lower()

    def test_unwatched_chip_has_no_watched_label(self):
        chip = ui._entry_chip(self._status(False), "#3d5afe", True)
        texts = str(chip.children)
        assert "watched" not in texts.lower()


# ---------------------------------------------------------------------------
# Domain: dynamic live-lineup merge
# ---------------------------------------------------------------------------
class TestMergeWithLiveLineup:
    def test_no_live_data_returns_static_unchanged(self):
        static = (Phase(6, (PhaseEntry("X", "movie", 2025, 1),)),)
        assert merge_with_live_lineup(static, None) == static

    def test_nothing_new_returns_static_unchanged(self):
        static = (Phase(6, (PhaseEntry("X", "movie", 2025, 1),)),)
        live = ({"name": "X", "media_type": "movie", "tmdb_id": 1,
                "year": 2025, "confirmed": True},)
        assert merge_with_live_lineup(static, live) == static

    def test_new_title_extends_the_open_last_phase(self):
        static = (Phase(6, (PhaseEntry("X", "movie", 2025, 1),)),)
        live = ({"name": "X", "media_type": "movie", "tmdb_id": 1, "year": 2025, "confirmed": True},
                {"name": "Y", "media_type": "tv", "tmdb_id": 2, "year": 2026, "confirmed": False})
        merged = merge_with_live_lineup(static, live)
        assert len(merged) == 1
        assert merged[0].number == 6
        assert [e.name for e in merged[0].entries] == ["X", "Y"]
        assert merged[0].entries[1].confirmed is False

    def test_the_infinity_war_trap_a_decoy_title_does_not_close_early(self):
        """The bug nearly shipped: naively treating any 'Avengers'-titled
        release as a phase closer is wrong — Phase 3 has both Infinity War
        and Endgame, and only Endgame closes it. Only the EXACT configured
        closer name may end a phase."""
        static = (Phase(3, (PhaseEntry("Doctor Strange", "movie", 2016, 1),)),)
        decoy = CURRENT_SAGA_CLOSER_NAME.replace("Secret Wars", "Infinity War")
        live = (
            {"name": "Doctor Strange", "media_type": "movie", "tmdb_id": 1, "year": 2016, "confirmed": True},
            {"name": decoy, "media_type": "movie", "tmdb_id": 2, "year": 2018, "confirmed": True},
            {"name": CURRENT_SAGA_CLOSER_NAME, "media_type": "movie", "tmdb_id": 3, "year": 2019, "confirmed": True},
            {"name": "After The Real Closer", "media_type": "movie", "tmdb_id": 4, "year": 2020, "confirmed": True},
        )
        merged = merge_with_live_lineup(static, live)
        assert len(merged) == 2
        assert [e.name for e in merged[0].entries] == \
            ["Doctor Strange", decoy, CURRENT_SAGA_CLOSER_NAME]
        assert merged[0].number == 3
        assert [e.name for e in merged[1].entries] == ["After The Real Closer"]
        assert merged[1].number == 4

    def test_closed_last_phase_starts_a_fresh_number_for_anything_new(self):
        static = (Phase(6, (PhaseEntry(CURRENT_SAGA_CLOSER_NAME, "movie", 2027, 1),)),)
        live = (
            {"name": CURRENT_SAGA_CLOSER_NAME, "media_type": "movie", "tmdb_id": 1, "year": 2027, "confirmed": True},
            {"name": "New Saga Kickoff", "media_type": "movie", "tmdb_id": 2, "year": 2028, "confirmed": False},
        )
        merged = merge_with_live_lineup(static, live)
        assert merged[0].number == 6
        assert merged[1].number == 7
        assert merged[1].entries[0].name == "New Saga Kickoff"

    def test_two_closers_in_one_batch_create_two_new_phases(self):
        static = (Phase(6, (PhaseEntry("X", "movie", 2025, 1),)),)
        live = (
            {"name": "X", "media_type": "movie", "tmdb_id": 1, "year": 2025, "confirmed": True},
            {"name": CURRENT_SAGA_CLOSER_NAME, "media_type": "movie", "tmdb_id": 2, "year": 2027, "confirmed": True},
            {"name": "Mid Saga 7 Title", "media_type": "movie", "tmdb_id": 3, "year": 2028, "confirmed": False},
        )
        merged = merge_with_live_lineup(static, live)
        assert [p.number for p in merged] == [6, 7]
        assert CURRENT_SAGA_CLOSER_NAME in [e.name for e in merged[0].entries]
        assert [e.name for e in merged[1].entries] == ["Mid Saga 7 Title"]

    def test_deduplicates_by_tmdb_id(self):
        static = (Phase(6, (PhaseEntry("X", "movie", 2025, 1),)),)
        live = ({"name": "X (renamed)", "media_type": "movie", "tmdb_id": 1,
                "year": 2025, "confirmed": True},)
        merged = merge_with_live_lineup(static, live)
        assert merged == static   # same tmdb_id -> not treated as new

    def test_deduplicates_by_name_when_no_id_on_either_side(self):
        static = (Phase(6, (PhaseEntry("Untitled Project", "movie", None, None, False),)),)
        live = ({"name": "Untitled Project", "media_type": "movie", "tmdb_id": None,
                "year": None, "confirmed": False},)
        merged = merge_with_live_lineup(static, live)
        assert merged == static

    def test_output_is_still_valid_phase_progress_input(self):
        """The merged result must work through the normal progress pipeline
        exactly like the static data does — no special-casing needed
        downstream."""
        static = (Phase(6, (PhaseEntry("X", "movie", 2025, 1),)),)
        live = ({"name": "X", "media_type": "movie", "tmdb_id": 1, "year": 2025, "confirmed": True},
                {"name": "Y", "media_type": "tv", "tmdb_id": 2, "year": 2026, "confirmed": True})
        merged = merge_with_live_lineup(static, live)
        progress = compute_all_progress([], merged)
        assert len(progress) == 1
        assert progress[0].total_count == 2


# ---------------------------------------------------------------------------
# api.tmdb.get_mcu_lineup — pure parsing/filtering, network stubbed
# ---------------------------------------------------------------------------
class TestGetMCULineup:
    def test_filters_out_documentaries_by_genre(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            if "discover/movie" in url:
                return {"results": [
                    {"id": 1, "title": "Real Movie", "release_date": "2026-01-01", "genre_ids": [28]},
                    {"id": 2, "title": "Behind The Scenes Doc", "release_date": "2026-01-01", "genre_ids": [99]},
                ], "total_pages": 1}
            return {"results": [], "total_pages": 1}

        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        lineup = tmdb.get_mcu_lineup()
        names = [i["name"] for i in lineup]
        assert "Real Movie" in names
        assert "Behind The Scenes Doc" not in names

    def test_filters_out_known_non_canon_title_markers(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            if "discover/tv" in url:
                return {"results": [
                    {"id": 1, "name": "Marvel Studios: Assembled", "first_air_date": "2026-01-01", "genre_ids": []},
                    {"id": 2, "name": "Wonder Man", "first_air_date": "2026-01-01", "genre_ids": []},
                ], "total_pages": 1}
            return {"results": [], "total_pages": 1}

        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        lineup = tmdb.get_mcu_lineup()
        names = [i["name"] for i in lineup]
        assert "Wonder Man" in names
        assert "Marvel Studios: Assembled" not in names

    def test_unconfirmed_when_no_release_date(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            if "discover/tv" in url:
                return {"results": [
                    {"id": 1, "name": "No Date Yet", "first_air_date": "", "genre_ids": []},
                ], "total_pages": 1}
            return {"results": [], "total_pages": 1}

        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        lineup = tmdb.get_mcu_lineup()
        assert lineup[0]["confirmed"] is False

    def test_queries_by_the_curated_mcu_keyword_not_the_company_credit(self, monkeypatch):
        """The actual fix: switching from with_companies=420 (which swept
        in decades of unrelated Marvel-branded content — 90s cartoons,
        preschool spin-offs, LEGO specials, even a podcast, all verified
        against a real screenshot) to TMDB's own community-curated
        "Marvel Cinematic Universe (MCU)" keyword, verified directly
        against TMDB's keyword page before adopting it."""
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        captured = []
        def fake_get_json(url, params=None, **k):
            captured.append(params or {})
            return {"results": [], "total_pages": 1}

        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        tmdb.get_mcu_lineup()

        for params in captured:
            assert params.get("with_keywords") == tmdb.MCU_KEYWORD_ID
            assert "with_companies" not in params

    def test_scoped_to_a_recent_date_window(self, monkeypatch):
        """Not a re-walk of two decades of history — the static data
        already covers that — so the query is scoped to roughly the last
        year onward, both to stay fast and as one more filter against old
        keyword-mistagged stragglers."""
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        captured = []
        def fake_get_json(url, params=None, **k):
            captured.append((url, params or {}))
            return {"results": [], "total_pages": 1}

        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        tmdb.get_mcu_lineup()

        movie_params = next(p for u, p in captured if "discover/movie" in u)
        tv_params = next(p for u, p in captured if "discover/tv" in u)
        assert "release_date.gte" in movie_params
        assert "first_air_date.gte" in tv_params

    def test_real_junk_categories_are_filtered_even_if_the_keyword_query_returns_them(self, monkeypatch):
        """Defense in depth: even assuming the keyword filter itself lets
        something through, these client-side checks are the second line of
        defence. Each of these is a real category spotted in the screenshot
        that prompted this fix."""
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        junk_movies = [
            {"id": 1, "title": "LEGO Marvel Avengers: Code Red", "release_date": "2026-01-01", "genre_ids": [16]},
            {"id": 2, "title": "Marvel One-Shot: Agent Carter", "release_date": "2026-01-01", "genre_ids": [28]},
            {"id": 3, "title": "Untitled X-Men Film", "release_date": "2026-01-01", "genre_ids": [28]},
        ]
        junk_tv = [
            {"id": 10, "name": "Spidey and His Amazing Friends", "first_air_date": "2026-01-01",
             "genre_ids": [tmdb._KIDS_GENRE_ID]},
            {"id": 11, "name": "WHIH Newsfront", "first_air_date": "2026-01-01", "genre_ids": []},
            {"id": 12, "name": "Daredevil: Born Again Official Podcast", "first_air_date": "2026-01-01",
             "genre_ids": []},
        ]

        def fake_get_json(url, params=None, **k):
            if "discover/movie" in url:
                return {"results": junk_movies, "total_pages": 1}
            return {"results": junk_tv, "total_pages": 1}

        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        lineup = tmdb.get_mcu_lineup()
        assert lineup == ()

    def test_kids_genre_is_excluded(self, monkeypatch):
        """Disney Junior preschool spin-offs ('Spidey and His Amazing
        Friends', 'Marvel's Avengers: Mightiest Friends') are Marvel-branded
        but not Sacred-Timeline MCU content — excluded by TV genre id."""
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            if "discover/tv" in url:
                return {"results": [
                    {"id": 1, "name": "Spidey and His Amazing Friends", "first_air_date": "2026-01-01",
                     "genre_ids": [tmdb._KIDS_GENRE_ID]},
                    {"id": 2, "name": "A Real MCU Show", "first_air_date": "2026-01-01", "genre_ids": [18]},
                ], "total_pages": 1}
            return {"results": [], "total_pages": 1}

        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        names = [i["name"] for i in tmdb.get_mcu_lineup()]
        assert "Spidey and His Amazing Friends" not in names
        assert "A Real MCU Show" in names

    def test_total_failure_returns_none_not_raises(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.infra.cache import invalidate_all

        def boom(*a, **k):
            raise ConnectionError("TMDB down")
        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(boom)}))
        invalidate_all()
        assert tmdb.get_mcu_lineup() is None

    def test_get_dynamic_phases_falls_back_to_static_on_failure(self, monkeypatch):
        import tv_calendar.api.tmdb as tmdb
        from tv_calendar.domain.mcu_phases import MCU_PHASES, get_dynamic_phases
        from tv_calendar.infra.cache import invalidate_all

        def boom(*a, **k):
            raise ConnectionError("TMDB down")
        monkeypatch.setattr(tmdb, "http", type("H", (), {"get_json": staticmethod(boom)}))
        invalidate_all()
        assert get_dynamic_phases() == MCU_PHASES


# ---------------------------------------------------------------------------
# "Mark all watched" — one click for a whole phase instead of chip by chip
# ---------------------------------------------------------------------------
class TestSetWatchedBulk:
    def test_marks_every_entry_watched(self, tmp_path):
        repo = MCUTrackingRepository(str(tmp_path / "w.yaml"))
        entries = [
            {"name": "Iron Man", "tmdb_id": 1726, "media_type": "movie"},
            {"name": "Thor", "tmdb_id": 10195, "media_type": "movie"},
        ]
        repo.set_watched_bulk(entries, watched=True)
        stored = repo.read()
        assert len(stored) == 2
        assert {r["name"] for r in stored} == {"Iron Man", "Thor"}

    def test_does_not_duplicate_already_watched_entries(self, tmp_path):
        repo = MCUTrackingRepository(str(tmp_path / "w.yaml"))
        entries = [{"name": "Iron Man", "tmdb_id": 1726, "media_type": "movie"}]
        repo.set_watched_bulk(entries, watched=True)
        repo.set_watched_bulk(entries, watched=True)
        assert len(repo.read()) == 1

    def test_unwatch_removes_all_matching_entries(self, tmp_path):
        repo = MCUTrackingRepository(str(tmp_path / "w.yaml"))
        entries = [
            {"name": "Iron Man", "tmdb_id": 1726, "media_type": "movie"},
            {"name": "Thor", "tmdb_id": 10195, "media_type": "movie"},
        ]
        repo.set_watched_bulk(entries, watched=True)
        repo.set_watched_bulk(entries, watched=False)
        assert repo.read() == []

    def test_partial_state_fills_in_the_rest(self, tmp_path):
        """The realistic case: two of six already watched individually,
        then 'mark all' is clicked — should end with all six, not toggle
        the two already-watched ones off."""
        repo = MCUTrackingRepository(str(tmp_path / "w.yaml"))
        repo.add("Iron Man", 1726, "movie")
        entries = [
            {"name": "Iron Man", "tmdb_id": 1726, "media_type": "movie"},
            {"name": "Thor", "tmdb_id": 10195, "media_type": "movie"},
            {"name": "Ant-Man", "tmdb_id": 102899, "media_type": "movie"},
        ]
        repo.set_watched_bulk(entries, watched=True)
        assert len(repo.read()) == 3

    def test_unwatch_a_mix_of_present_and_absent_entries_does_not_raise(self, tmp_path):
        repo = MCUTrackingRepository(str(tmp_path / "w.yaml"))
        repo.add("Iron Man", 1726, "movie")
        entries = [
            {"name": "Iron Man", "tmdb_id": 1726, "media_type": "movie"},
            {"name": "Never Added", "tmdb_id": 999, "media_type": "movie"},
        ]
        repo.set_watched_bulk(entries, watched=False)
        assert repo.read() == []

    def test_empty_entry_list_is_a_noop(self, tmp_path):
        repo = MCUTrackingRepository(str(tmp_path / "w.yaml"))
        repo.set_watched_bulk([], watched=True)
        assert repo.read() == []

    def test_matches_by_name_when_no_id(self, tmp_path):
        repo = MCUTrackingRepository(str(tmp_path / "w.yaml"))
        entries = [{"name": "Eyes of Wakanda", "tmdb_id": None, "media_type": "tv"}]
        repo.set_watched_bulk(entries, watched=True)
        repo.set_watched_bulk(entries, watched=True)   # re-mark: no dupe
        assert len(repo.read()) == 1
        repo.set_watched_bulk(entries, watched=False)
        assert repo.read() == []


class TestBulkToggleButtonRendering:
    def test_button_present_for_every_phase(self):
        from tv_calendar.domain.mcu_phases import MCU_PHASES, compute_all_progress
        progress = compute_all_progress([], MCU_PHASES)
        out = ui.build(progress, True)
        import json
        rendered = json.loads(json.dumps(out, default=lambda o: o.to_plotly_json()))

        def texts(node, acc):
            if isinstance(node, str):
                acc.append(node)
            elif isinstance(node, (list, tuple)):
                for item in node:
                    texts(item, acc)
            elif isinstance(node, dict):
                texts(node.get('props', {}).get('children'), acc)
            return acc

        found = texts(rendered, [])
        assert found.count("✓ Mark all watched") == len(MCU_PHASES)

    def test_button_says_unmark_all_when_phase_fully_watched(self):
        from tv_calendar.domain.mcu_phases import MCU_PHASES, compute_all_progress
        entries = [{"name": e.name, "tmdb_id": e.tmdb_id, "media_type": e.media_type}
                  for e in MCU_PHASES[0].entries]
        progress = compute_all_progress(entries, MCU_PHASES)
        out = ui.build(progress, True)
        import json
        rendered = json.loads(json.dumps(out, default=lambda o: o.to_plotly_json()))

        def texts(node, acc):
            if isinstance(node, str):
                acc.append(node)
            elif isinstance(node, (list, tuple)):
                for item in node:
                    texts(item, acc)
            elif isinstance(node, dict):
                texts(node.get('props', {}).get('children'), acc)
            return acc

        found = texts(rendered, [])
        assert "↺ Unmark all" in found
        # the other five phases are untouched, still offering "mark all"
        assert found.count("✓ Mark all watched") == len(MCU_PHASES) - 1

    def test_button_id_carries_the_phase_number(self):
        from tv_calendar.domain.mcu_phases import Phase, PhaseEntry, PhaseProgress, EntryStatus
        phase = Phase(3, (PhaseEntry("X", "movie"),))
        progress = PhaseProgress(phase, (EntryStatus(phase.entries[0], False),))
        card = ui.phase_card(progress, True)

        def find_toggle_all_id(node):
            if hasattr(node, "id") and isinstance(getattr(node, "id", None), dict) \
                    and node.id.get("type") == "mcu-phase-toggle-all":
                return node.id
            for child in getattr(node, "children", []) or []:
                if hasattr(child, "id") or hasattr(child, "children"):
                    found = find_toggle_all_id(child)
                    if found:
                        return found
                elif isinstance(child, (list, tuple)):
                    for c in child:
                        found = find_toggle_all_id(c)
                        if found:
                            return found
            return None

        result = find_toggle_all_id(card)
        assert result == {"type": "mcu-phase-toggle-all", "phase": 3}


class TestAutoCreatedPhaseRendersCleanly:
    """An auto-created Phase 7 (or beyond) is a real scenario this app is
    meant to handle without a code change — verify it actually renders
    sensibly, not just that the domain math produces the right number."""

    def test_a_new_phase_gets_a_real_saga_label_not_blank(self):
        """Caught by manually walking through what a future Phase 7 would
        look like: the saga subtitle was blank for any phase number Marvel
        hasn't branded yet. Small, but a real rendering gap — fixed."""
        from tv_calendar.domain.mcu_phases import Phase, PhaseEntry
        future_phase = Phase(7, (PhaseEntry("X", "movie"),))
        assert future_phase.saga
        assert future_phase.saga != ""

    def test_full_auto_created_phase_renders_without_crashing(self):
        from tv_calendar.domain.mcu_phases import (
            MCU_PHASES, merge_with_live_lineup, CURRENT_SAGA_CLOSER_NAME,
            compute_all_progress,
        )
        live = (
            {"name": CURRENT_SAGA_CLOSER_NAME, "media_type": "movie",
             "tmdb_id": 99999, "year": 2027, "confirmed": True},
            {"name": "Some New Film Nobody Has Named Yet", "media_type": "movie",
             "tmdb_id": 100000, "year": 2029, "confirmed": True},
        )
        merged = merge_with_live_lineup(MCU_PHASES, live)
        assert merged[-1].number == 7

        progress = compute_all_progress([], merged)
        out = ui.build(progress, True)
        import json
        rendered = json.loads(json.dumps(out, default=lambda o: o.to_plotly_json()))

        def texts(node, acc):
            if isinstance(node, str):
                acc.append(node)
            elif isinstance(node, (list, tuple)):
                for item in node:
                    texts(item, acc)
            elif isinstance(node, dict):
                texts(node.get('props', {}).get('children'), acc)
            return acc

        found = texts(rendered, [])
        assert "Phase 7" in found
        assert "Some New Film Nobody Has Named Yet" in found
        assert any("New Saga" in t for t in found)   # not a blank subtitle


class TestSeasonDisambiguation:
    """Regression guard for a real reported bug: Daredevil: Born Again's
    seasons 2 and 3 both appeared as bare "Daredevil: Born Again (TBA)"
    chips in Phase 6 — visually identical, and clicking one silently marked
    the other watched too, because name-only matching (used whenever a
    shared show-level TMDB id had been cleared to avoid the earlier
    duplicate-id-within-a-phase bug) can't tell two same-named seasons
    apart. Same root issue also affected Loki, What If...? and Your
    Friendly Neighborhood Spider-Man, which share a real TMDB id across
    seasons — fixed the same way, for all four."""

    def test_no_two_entries_anywhere_share_a_name(self):
        from tv_calendar.domain.mcu_phases import MCU_PHASES
        names = [e.name for p in MCU_PHASES for e in p.entries]
        assert len(names) == len(set(names)), "two entries render as identical chips"

    def test_no_two_entries_anywhere_share_a_real_tmdb_id(self):
        """Loki and What If...? genuinely share one show-level TMDB id
        across seasons (TMDB doesn't version ids per season) — that id must
        appear on at most one entry now, everywhere, not just within a
        single phase, or matching one season's watched state leaks onto
        the other via id, regardless of the name being distinct."""
        from tv_calendar.domain.mcu_phases import MCU_PHASES
        ids = [e.tmdb_id for p in MCU_PHASES for e in p.entries if e.tmdb_id]
        assert len(ids) == len(set(ids))

    def test_marking_one_season_of_daredevil_does_not_mark_the_others(self):
        from tv_calendar.domain.mcu_phases import MCU_PHASES, compute_all_progress
        watched = [{"name": "Daredevil: Born Again (Season 2)", "tmdb_id": None,
                   "media_type": "tv"}]
        progress = compute_all_progress(watched, MCU_PHASES)
        statuses = {s.entry.name: s.watched for p in progress for s in p.statuses
                   if "Daredevil" in s.entry.name}
        assert statuses["Daredevil: Born Again (Season 1)"] is False
        assert statuses["Daredevil: Born Again (Season 2)"] is True
        assert statuses["Daredevil: Born Again (Season 3)"] is False

    def test_marking_loki_season_1_does_not_mark_season_2(self):
        """The trickier case: Loki's two seasons genuinely share one real
        TMDB id (84958). Marking season 1 watched via that id must not
        cause season 2 to also read as watched."""
        from tv_calendar.domain.mcu_phases import MCU_PHASES, compute_all_progress
        watched = [{"name": "Loki (Season 1)", "tmdb_id": 84958, "media_type": "tv"}]
        progress = compute_all_progress(watched, MCU_PHASES)
        statuses = {s.entry.name: s.watched for p in progress for s in p.statuses
                   if s.entry.name.startswith("Loki")}
        assert statuses["Loki (Season 1)"] is True
        assert statuses["Loki (Season 2)"] is False

    def test_marking_what_if_season_2_does_not_mark_seasons_1_or_3(self):
        from tv_calendar.domain.mcu_phases import MCU_PHASES, compute_all_progress
        watched = [{"name": "What If...? (Season 2)", "tmdb_id": None, "media_type": "tv"}]
        progress = compute_all_progress(watched, MCU_PHASES)
        statuses = {s.entry.name: s.watched for p in progress for s in p.statuses
                   if "What If" in s.entry.name}
        assert statuses["What If...? (Season 1)"] is False
        assert statuses["What If...? (Season 2)"] is True
        assert statuses["What If...? (Season 3)"] is False

    def test_marking_yfnsm_season_1_does_not_mark_season_2(self):
        from tv_calendar.domain.mcu_phases import MCU_PHASES, compute_all_progress
        watched = [{"name": "Your Friendly Neighborhood Spider-Man (Season 1)",
                   "tmdb_id": None, "media_type": "tv"}]
        progress = compute_all_progress(watched, MCU_PHASES)
        statuses = {s.entry.name: s.watched for p in progress for s in p.statuses
                   if "Friendly Neighborhood" in s.entry.name}
        assert statuses["Your Friendly Neighborhood Spider-Man (Season 1)"] is True
        assert statuses["Your Friendly Neighborhood Spider-Man (Season 2)"] is False

    def test_every_multi_season_entry_reads_distinctly_in_the_rendered_chip(self):
        """The visible symptom: chips must not render as identical text."""
        from tv_calendar.domain.mcu_phases import MCU_PHASES, compute_all_progress
        progress = compute_all_progress([], MCU_PHASES)
        out = ui.build(progress, True)
        import json
        rendered = json.loads(json.dumps(out, default=lambda o: o.to_plotly_json()))

        def texts(node, acc):
            if isinstance(node, str):
                acc.append(node)
            elif isinstance(node, (list, tuple)):
                for item in node:
                    texts(item, acc)
            elif isinstance(node, dict):
                texts(node.get('props', {}).get('children'), acc)
            return acc

        found = texts(rendered, [])
        daredevil_chips = [t for t in found if t.startswith("Daredevil: Born Again")]
        assert len(daredevil_chips) == len(set(daredevil_chips))


class TestMCUPhasesCardIsScrollable:
    """Regression guard for a reported layout bug: the widget's content
    (up to 6 phase cards, 66+ chips) is genuinely tall, but the collapse
    wrapper shared with every other sidebar card (COLLAPSE_DIV_STYLE =
    {"height": "100%"}) has no overflow handling — content taller than
    whatever height got measured when the card opened either clipped with
    no way to scroll to it, or bled outside its box and overlapped the
    cards above it in the sidebar."""

    def test_mcu_phases_uses_a_bounded_scrollable_style(self):
        import tv_calendar.ui.theme as theme
        assert theme.TALL_COLLAPSE_DIV_STYLE["overflowY"] == "auto"
        assert "maxHeight" in theme.TALL_COLLAPSE_DIV_STYLE

    def test_the_shared_style_other_cards_use_is_untouched(self):
        """Countdown, Movie Box Office and the rest share COLLAPSE_DIV_STYLE
        and work fine with it (their content is inherently short) — the fix
        must not change that shared constant, only what MCU Phases uses."""
        import tv_calendar.ui.theme as theme
        assert theme.COLLAPSE_DIV_STYLE == {"height": "100%"}

    def test_layout_wires_the_tall_style_to_the_mcu_phases_collapse(self):
        import logging
        logging.disable(logging.ERROR)
        from tv_calendar.app import create_app
        import json

        app = create_app(refresh_air_dates=False)
        rendered = json.loads(json.dumps(app.layout, default=lambda o: o.to_plotly_json()))

        def find_by_id(node, target_id, acc):
            if isinstance(node, dict):
                if node.get("props", {}).get("id") == target_id:
                    acc.append(node)
                find_by_id(node.get("props", {}).get("children"), target_id, acc)
            elif isinstance(node, (list, tuple)):
                for item in node:
                    find_by_id(item, target_id, acc)
            return acc

        matches = find_by_id(rendered, "collapse-mcu-phases", [])
        assert len(matches) == 1
        inner_style = matches[0]["props"]["children"]["props"]["style"]
        assert inner_style.get("overflowY") == "auto"
        assert "maxHeight" in inner_style
