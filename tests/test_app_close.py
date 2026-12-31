"""⏻ Close button and the 📱 phone-sync chip (callbacks/app_control.py, shutdown.py)."""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from tv_calendar import config, shutdown
from tv_calendar.callbacks import app_control
from tv_calendar.sync import uploader


@pytest.fixture
def no_exit(monkeypatch):
    """Never really end the test process; record the exit instead."""
    exited = threading.Event()
    monkeypatch.setattr(shutdown, "_exit", lambda code: exited.set())
    monkeypatch.setattr(shutdown, "_closing", threading.Event())
    return exited


def _ids(component, found=None):
    found = set() if found is None else found
    cid = getattr(component, "id", None)
    if cid:
        found.add(cid)
    children = getattr(component, "children", None)
    for child in children if isinstance(children, (list, tuple)) else [children]:
        if hasattr(child, "to_plotly_json"):
            _ids(child, found)
    return found


def _text(component) -> str:
    children = getattr(component, "children", component)
    if isinstance(children, str):
        return children
    if isinstance(children, (list, tuple)):
        return " ".join(_text(c) for c in children)
    return _text(children) if hasattr(children, "children") else ""


# ---------------------------------------------------------------- layout
@pytest.mark.parametrize("allowed", [True, False])
def test_close_button_only_when_allowed(monkeypatch, allowed):
    from tv_calendar.ui.layout import build_layout
    monkeypatch.setattr(config, "ALLOW_SHUTDOWN", allowed)
    ids = _ids(build_layout(calendar_grid=[]))
    assert ("close-app-btn" in ids) is allowed
    assert {"phone-sync-chip", "phone-sync-poll", "close-app-overlay", "close-app-done"} <= ids


def test_phone_build_hides_close():
    from pathlib import Path
    phone = Path(__file__).resolve().parents[2] / "Android" / "project" / "app" / "src" / "main" / "python" / "phone_main.py"
    if not phone.is_file():
        pytest.skip("Android project not present")
    assert '"ALLOW_SHUTDOWN": "0"' in phone.read_text("utf-8")


def test_bat_window_closes_after_clean_exit():
    from pathlib import Path
    bat = Path(__file__).resolve().parents[2] / "Start TV Calendar.bat"
    if not bat.is_file():
        pytest.skip("launcher not present")
    lines = [l.strip().lower() for l in bat.read_text().splitlines()]
    assert "pause" not in lines and "if errorlevel 1 pause" in lines


# ---------------------------------------------------------------- close flow
def test_refused_when_not_allowed_or_not_local(monkeypatch, no_exit):
    monkeypatch.setattr(config, "ALLOW_SHUTDOWN", False)
    assert app_control.close_app(1, False, local=True) is None
    monkeypatch.setattr(config, "ALLOW_SHUTDOWN", True)
    assert app_control.close_app(1, False, local=False) is None
    assert app_control.close_app(0, False, local=True) is None
    assert app_control.close_app(1, True, local=True) is None          # already closing
    time.sleep(0.2)
    assert not no_exit.is_set()


def test_close_exits_without_uploading(monkeypatch, no_exit):
    """One sync a day: Close never uploads."""
    monkeypatch.setattr(config, "ALLOW_SHUTDOWN", True)
    monkeypatch.setattr(uploader, "maybe_upload", lambda *a, **k: pytest.fail("Close uploaded"))
    card = app_control.close_app(1, False, local=True)
    assert "is closed" in _text(card)
    assert no_exit.wait(5)


def test_exit_waits_for_a_save_in_progress(no_exit):
    from tv_calendar.excel import yaml_backend
    released = threading.Event()

    def saving():
        with yaml_backend._LOCK:
            time.sleep(0.5)
            released.set()

    t = threading.Thread(target=saving)
    t.start()
    time.sleep(0.05)
    assert shutdown.exit_soon(delay=0)
    assert no_exit.wait(5)
    assert released.is_set()          # exit came only after the save finished
    t.join()


def test_second_click_does_not_close_twice(no_exit):
    assert shutdown.exit_soon(delay=0)
    assert not shutdown.exit_soon(delay=0)


# ---------------------------------------------------------------- 📱 chip
def _st(**kw):
    base = {"set_up": True, "today_done": False, "last_sync_at": None, "last_upload": None,
            "error": "", "error_at": None, "pending": False, "retry_minutes": 10.0}
    base.update(kw)
    return base


def test_chip_states():
    now = datetime.now(timezone.utc)
    text, tip, cls = app_control.chip_view(_st(today_done=True, last_sync_at=now))
    assert text == f"📱 Synced today {now.astimezone():%H:%M}" and "has everything" in tip
    assert cls == "tvc-sync-chip"
    _, tip, _ = app_control.chip_view(_st(today_done=True, last_sync_at=now, pending=True))
    assert "tomorrow" in tip
    text, tip, cls = app_control.chip_view(_st(error="Telegram is unreachable", error_at=now))
    assert text == "⚠️ Phone sync failed" and "unreachable" in tip and "10 min" in tip
    assert cls.endswith("--bad")
    text, tip, cls = app_control.chip_view(_st(last_sync_at=now - timedelta(days=1)))
    assert text == "📱 Syncing…" and cls.endswith("--wait")
    assert app_control.chip_view(_st(set_up=False))[2].endswith("--off")
