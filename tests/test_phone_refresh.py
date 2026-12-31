"""📱 Phone refresh: the PC's start-up checks run on the phone, one after
another, without Telegram, and again when you come back after a while."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from tv_calendar.sync import phone_refresh as pr

PHONE_MAIN = Path(__file__).resolve().parents[2] / "Android" / "project" / "app" / "src" / "main" / "python" / "phone_main.py"
MAIN_ACTIVITY = (Path(__file__).resolve().parents[2] / "Android" / "project" / "app" / "src" / "main" / "java"
                 / "com" / "tvcalendar" / "app" / "MainActivity.java")


@pytest.fixture(autouse=True)
def fresh():
    pr.reset_for_tests()
    yield
    pr.reset_for_tests()


def _steps(log, fail=()):
    def make(name):
        def step():
            log.append(name)
            if name in fail:
                raise RuntimeError(f"{name} is down")
        return step
    return (("air dates", make("air dates"), True), ("steam", make("steam"), True),
            ("anime radar", make("anime radar"), False), ("deals", make("deals"), False))


def test_runs_every_step_in_order_and_survives_a_failure():
    log = []
    results = pr.refresh_now(steps=_steps(log, fail={"anime radar"}))
    assert log == ["air dates", "steam", "anime radar", "deals"]
    assert results["anime radar"] == "anime radar is down" and results["deals"] == "ok"
    assert pr.last_refresh() and pr.version() == 1


def test_start_up_skips_the_air_dates_the_boot_just_did():
    log = []
    pr.refresh_now(air_dates=False, steps=_steps(log))
    assert log == ["anime radar", "deals"]
    assert pr.air_version() == 0              # nothing for the page to reload


def test_the_calendar_part_signals_once_before_the_slow_checks():
    seen = []
    log = []
    steps = list(_steps(log))
    steps[2] = ("anime radar", lambda: seen.append(pr.air_version()), False)
    pr.refresh_now(steps=steps)
    assert seen == [1] and pr.air_version() == 1


def test_one_refresh_at_a_time():
    gate = threading.Event()
    steps = (("slow", gate.wait, False),)
    t = threading.Thread(target=pr.refresh_now, kwargs={"steps": steps})
    t.start()
    time.sleep(0.05)
    assert pr.busy() and pr.refresh_now(steps=steps) is None and not pr.refresh_in_background()
    gate.set()
    t.join(2)
    assert not pr.busy()


def test_coming_back_refreshes_only_when_stale(monkeypatch):
    started = []
    monkeypatch.setattr(pr, "refresh_in_background", lambda air_dates=True: started.append(air_dates) or True)
    assert not pr.refresh_if_stale(3)              # the app hasn't started its refresh loop
    pr._state.started = True
    assert pr.refresh_if_stale(3) and started == [True]
    pr._state.last_done = time.time()
    assert not pr.refresh_if_stale(3)
    pr._state.last_done = time.time() - 4 * 3600
    assert pr.refresh_if_stale(3)


def test_stale():
    pr._state.last_done = 1000.0
    assert not pr.stale(1, now=1000.0 + 3599)
    assert pr.stale(1, now=1000.0 + 3600)


def test_the_real_steps_honour_their_switches(monkeypatch):
    from tv_calendar import config
    from tv_calendar.sync import anime_radar, game_deals, screen_radar
    monkeypatch.setattr(config, "ANIME_RADAR", False, raising=False)
    monkeypatch.setattr(config, "SCREEN_RADAR", False, raising=False)
    monkeypatch.setattr(config, "GAME_DEALS", False, raising=False)
    monkeypatch.setattr(anime_radar, "check", lambda *a, **k: pytest.fail("radar ran while off"))
    monkeypatch.setattr(screen_radar, "check", lambda *a, **k: pytest.fail("radar ran while off"))
    monkeypatch.setattr(game_deals, "check_now", lambda *a, **k: pytest.fail("deals ran while off"))
    pr._anime_radar()
    pr._screen_radar()
    pr._deals()


def test_screen_radar_check_can_skip_the_trailer_warm_up(monkeypatch):
    from tv_calendar import config
    from tv_calendar.api import screen_radar as api
    from tv_calendar.api import trailers
    from tv_calendar.sync import screen_radar
    monkeypatch.setattr(config, "TRAILER_WARMUP", False, raising=False)
    monkeypatch.setattr(api, "fetch_radar", lambda: api.ScreenRadar())
    monkeypatch.setattr(api, "fetch_yours", lambda *a: [])
    monkeypatch.setattr(api, "fetch_news", lambda: [])
    monkeypatch.setattr(screen_radar, "observe", lambda *a, **k: [])
    monkeypatch.setattr(screen_radar, "notify", lambda *a, **k: 0)
    monkeypatch.setattr(trailers, "official_trailers", lambda *a, **k: pytest.fail("warmed up on the phone"))
    from tv_calendar.domain import screen_track
    monkeypatch.setattr(screen_track, "check", lambda *a, **k: None)
    assert screen_radar.check() == 0


@pytest.mark.skipif(not PHONE_MAIN.is_file(), reason="Android project not present")
def test_phone_build_refreshes_without_telegram():
    src = PHONE_MAIN.read_text("utf-8")
    for key in ("ANIME_RADAR_TELEGRAM", "SCREEN_RADAR_TELEGRAM", "GAME_DEALS_TELEGRAM"):
        assert f'"{key}": "0"' in src
    assert '"SYNC_UPLOAD": "0"' in src and '"TRAILER_WARMUP": "0"' in src
    assert "phone_refresh.start(data_ready=app_module._boot_ready)" in src
    assert "current_sha=_current_sha()" in src


@pytest.mark.skipif(not MAIN_ACTIVITY.is_file(), reason="Android project not present")
def test_phone_refreshes_when_you_come_back():
    src = MAIN_ACTIVITY.read_text("utf-8")
    assert "protected void onResume()" in src and '"refresh_if_stale"' in src and "web.reload()" in src
