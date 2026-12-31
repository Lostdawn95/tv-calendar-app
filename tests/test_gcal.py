"""📅 Google Calendar copy: the Python side (sync/gcal.py) and the Apps Script
itself (tools/TVCalendar.gs, run under Node with a fake Google Calendar)."""
from __future__ import annotations

import json
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from tv_calendar import settings
from tv_calendar.sync import gcal

TODAY = date(2026, 12, 22)
ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "TVCalendar.gs"
HARNESS = Path(__file__).resolve().parent / "gas_harness.js"
NODE = shutil.which("node")


def _show(**kw):
    base = {"name": "Daredevil", "show_id": "tv-1", "episode_label": "S02E05", "media_type": "tv",
            "checked": False, "tooltip": "S02E05: The Hand", "link": "https://tmdb/tv/1"}
    base.update(kw)
    return base


# ---------------------------------------------------------------- titles / events
@pytest.mark.parametrize("show, title", [
    (_show(), "Daredevil, season 2 episode 5"),
    (_show(episode_label="S01E03 ~ E05"), "Daredevil, season 1 episodes 3 to 5"),
    (_show(episode_label="S03E01", marks=["premiere"]), "Daredevil, season 3 episode 1 (season premiere)"),
    (_show(episode_label="S01E08", marks=["finale"]), "Daredevil, season 1 episode 8 (season finale)"),
    (_show(name="Dune: Part Three", media_type="movie", episode_label=""), "Dune: Part Three (movie release)"),
    (_show(name="🎮 Ghost of Yotei", media_type="game", is_game=True, episode_label=""), "Ghost of Yotei (game release)"),
])
def test_spoken_titles(show, title):
    assert gcal.spoken_title(show) == title


def test_event_body():
    key, ev = gcal.event_body(TODAY, _show(checked=True))
    assert key == ev["key"] == "tv-1|2026-12-22"
    assert ev["date"] == "2026-12-22" and ev["title"] == "Daredevil, season 2 episode 5"
    assert "✅ Watched" in ev["description"] and "The Hand" in ev["description"]


def test_games_have_no_watched_line():
    _, ev = gcal.event_body(TODAY, _show(media_type="game", is_game=True, tooltip="Game Release"))
    assert "atched" not in ev["description"] and "Game Release" not in ev["description"]


def test_desired_events_reads_the_app_calendar(monkeypatch):
    """Uses the same schedule the calendar grid draws, over the whole window."""
    from tv_calendar.ui import calendar_view
    seen = []

    def fake_schedule(y, m, tv, mv, xlsx):
        seen.append((y, m))
        return {"Tuesday": {date(y, m, 1): [_show(show_id=f"s{y}{m}")]}}, 28
    monkeypatch.setattr(calendar_view, "generate_calendar_from_dicts", fake_schedule)
    out = gcal.desired_events(TODAY, 30, 45)
    assert seen == [(2026, 11), (2026, 12), (2027, 1), (2027, 2)]
    # Window 2026-11-22 .. 2027-02-05: Nov 1 falls outside it, the rest inside.
    assert sorted(out) == ["s202612|2026-12-01", "s20271|2027-01-01", "s20272|2027-02-01"]


# ---------------------------------------------------------------- Python <-> script
@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_DIR", str(tmp_path / ".google"))
    monkeypatch.setattr(settings, "GOOGLE_SCRIPT_URL", "https://script.google.com/macros/s/X/exec")
    monkeypatch.setattr(settings, "GOOGLE_SCRIPT_SECRET", "k3y")
    monkeypatch.setattr(settings, "GOOGLE_CALENDAR_SYNC", True)
    sent = []

    class R:
        status_code = 200
        def __init__(self, body): self._b = body
        def json(self):
            if isinstance(self._b, Exception):
                raise self._b
            return self._b

    answer = {"value": {"ok": True, "added": 1, "updated": 0, "removed": 0, "total": 1}}

    def fake_post(url, json=None, timeout=None):
        sent.append((url, json))
        return R(answer["value"])
    monkeypatch.setattr(gcal.requests, "post", fake_post)
    monkeypatch.setattr(gcal, "desired_events", lambda t, p, a: dict([gcal.event_body(TODAY, _show())]))
    return sent, answer


def test_sync_sends_secret_window_and_events(setup):
    sent, _ = setup
    res = gcal.sync(TODAY)
    assert res == {"added": 1, "updated": 0, "removed": 0, "total": 1}
    url, payload = sent[0]
    assert url.endswith("/exec") and payload["secret"] == "k3y" and payload["action"] == "sync"
    assert payload["calendar"] == "TV Calendar"
    assert payload["start"] == (TODAY - timedelta(days=settings.GOOGLE_CALENDAR_PAST_DAYS)).isoformat()
    assert payload["events"][0]["title"] == "Daredevil, season 2 episode 5"


def test_script_error_is_reported(setup):
    _, answer = setup
    answer["value"] = {"ok": False, "error": "wrong secret"}
    with pytest.raises(gcal.GcalError, match="wrong secret"):
        gcal.sync(TODAY)


def test_html_answer_explains_deployment(setup):
    _, answer = setup
    answer["value"] = ValueError("not json")
    with pytest.raises(gcal.GcalError, match="Anyone"):
        gcal.ping()


def test_once_a_day(setup):
    now = datetime.now(timezone.utc)
    assert gcal.maybe_sync(now) == "synced"
    assert gcal.maybe_sync(now + timedelta(hours=5)) is None
    assert gcal.maybe_sync(now + timedelta(hours=25)) == "synced"


def test_failure_is_logged_not_raised(setup):
    _, answer = setup
    answer["value"] = {"ok": False, "error": "boom"}
    assert gcal.maybe_sync() == "failed"


def test_not_set_up(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_SCRIPT_URL", "")
    assert not gcal.is_set_up()
    with pytest.raises(gcal.NotSetUp):
        gcal.ping()
    assert gcal.maybe_sync() is None


def test_started_from_main_only():
    import inspect
    from tv_calendar import app as app_mod
    assert "gcal.start_daily_thread" in inspect.getsource(app_mod.main)
    assert "gcal" not in inspect.getsource(app_mod.create_app)


# ---------------------------------------------------------------- the Apps Script
needs_node = pytest.mark.skipif(not NODE, reason="Node.js not installed")


def _run(requests):
    proc = subprocess.run([NODE, str(HARNESS)], capture_output=True, text=True, encoding="utf-8",
                          input=json.dumps({"script": str(SCRIPT), "secret": "k3y", "requests": requests}))
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _req(events, start="2026-12-08", end="2027-06-20"):
    return {"secret": "k3y", "action": "sync", "calendar": "TV Calendar",
            "start": start, "end": end, "events": events}


def _ev(key, title, day, desc=""):
    return {"key": key, "title": title, "date": day, "description": desc}


@needs_node
def test_script_rejects_wrong_secret():
    out = _run([{"secret": "nope", "action": "sync", "events": []}])
    assert out["responses"] == [{"ok": False, "error": "wrong secret"}]
    assert out["calendars"] == 0


@needs_node
def test_script_ping():
    assert _run([{"secret": "k3y", "action": "ping"}])["responses"][0] == {"ok": True, "pong": True}


@needs_node
def test_script_first_sync_creates_calendar_and_quiet_events():
    out = _run([_req([_ev("a|2026-12-22", "Daredevil, season 2 episode 5", "2026-12-22", "x"),
                      _ev("b|2026-12-25", "Dune (movie release)", "2026-12-25")])])
    assert out["responses"][0]["added"] == 2 and out["calendars"] == 1
    assert [(e["date"], e["title"], e["tag"], e["reminders"]) for e in out["events"]] == [
        ("2026-12-22", "Daredevil, season 2 episode 5", "a|2026-12-22", False),
        ("2026-12-25", "Dune (movie release)", "b|2026-12-25", False)]


@needs_node
def test_script_second_sync_changes_only_what_changed():
    first = [_ev("a", "A", "2026-12-22"), _ev("b", "B", "2026-12-29"), _ev("c", "C", "2027-01-05")]
    second = [_ev("a", "A", "2026-12-22", "✅ Watched"),   # description changed
              _ev("b", "B", "2027-01-12"),                # moved
              _ev("d", "D", "2026-12-24")]                # new; c gone
    out = _run([_req(first), _req(second), _req(second)])
    r1, r2, r3 = out["responses"]
    assert (r2["added"], r2["updated"], r2["removed"], r2["total"]) == (1, 2, 1, 3)
    assert (r3["added"], r3["updated"], r3["removed"]) == (0, 0, 0)
    assert [(e["date"], e["title"]) for e in out["events"]] == [
        ("2026-12-22", "A"), ("2026-12-24", "D"), ("2027-01-12", "B")]


@needs_node
def test_script_never_touches_your_own_events():
    out = _run([_req([_ev("a", "A", "2026-12-22")]),
                {"addOwn": {"title": "Pizza night", "date": "2026-12-23"}},
                _req([])])
    assert out["responses"][1]["removed"] == 1
    assert [e["title"] for e in out["events"]] == ["Pizza night"]


@needs_node
def test_script_keeps_history_outside_the_window():
    out = _run([_req([_ev("old", "Old", "2026-11-01")], start="2026-10-01"),
                _req([], start="2026-12-08")])
    assert [e["title"] for e in out["events"]] == ["Old"]


@needs_node
def test_script_recreates_a_deleted_calendar():
    out = _run([_req([_ev("a", "A", "2026-12-22")]), {"deleteCalendar": True},
                _req([_ev("a", "A", "2026-12-22")])])
    assert out["responses"][1]["added"] == 1 and out["calendars"] == 1
