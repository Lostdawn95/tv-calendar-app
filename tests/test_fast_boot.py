"""FAST_BOOT: the server answers before the boot data is loaded, and callbacks
wait for it, so the GUI appears early but never renders half-loaded data."""
from __future__ import annotations

import threading


def _deferred_app(monkeypatch):
    import tv_calendar.app as app_module

    # Other test files build deferred apps whose real background load may still
    # be running; finishing mid-test it would open the gate under us.
    for t in threading.enumerate():
        if t.name == "boot-data" and t is not threading.current_thread():
            t.join(timeout=120)

    release = threading.Event()
    calls = []

    def slow_bootstrap(refresh_air_dates=True):
        calls.append(refresh_air_dates)
        release.wait(timeout=10)

    monkeypatch.setattr(app_module, "bootstrap_data", slow_bootstrap)
    monkeypatch.setattr(app_module.config, "BOOT_GATE_TIMEOUT", 10, raising=False)
    app = app_module.create_app(refresh_air_dates=False, defer_data=True)
    return app_module, app, release, calls


def test_page_is_served_while_data_is_still_loading(monkeypatch):
    app_module, app, release, calls = _deferred_app(monkeypatch)
    try:
        client = app.server.test_client()
        assert client.get("/").status_code == 200
        assert client.get("/_dash-layout").status_code == 200
        assert not app_module._boot_ready.is_set()
    finally:
        release.set()
    assert app_module._boot_ready.wait(timeout=10)
    assert calls == [False]  # refresh flag is passed through to the loader


def test_callback_requests_wait_for_the_data(monkeypatch):
    app_module, app, release, _ = _deferred_app(monkeypatch)
    client = app.server.test_client()
    done = threading.Event()

    def hit_callback():
        # Body is irrelevant: the gate runs before Dash parses it.
        client.post("/_dash-update-component", json={})
        done.set()

    worker = threading.Thread(target=hit_callback, daemon=True)
    worker.start()
    try:
        assert not done.wait(timeout=0.5), "callback ran before boot data was ready"
    finally:
        release.set()
    assert done.wait(timeout=10), "callback never ran after boot data was ready"


def test_synchronous_create_app_is_ready_on_return():
    import tv_calendar.app as app_module

    app_module.create_app(refresh_air_dates=False)
    assert app_module._boot_ready.is_set()
