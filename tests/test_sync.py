"""PC → phone sync: encryption, bundle, Telegram calls (faked), upload logic."""
from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

import pytest

from tv_calendar.sync import bundle, crypto, telegram, uploader

NOW = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
TOKEN = "123456:SECRET-TOKEN-abc"


# ---------------------------------------------------------------- crypto
class TestCrypto:
    def test_round_trip(self):
        blob = crypto.encrypt(b"hello data", "pw")
        assert blob.startswith(crypto.MAGIC)
        assert b"hello data" not in blob
        assert crypto.decrypt(blob, "pw") == b"hello data"

    def test_fresh_salt_and_nonce_each_time(self):
        assert crypto.encrypt(b"x", "pw") != crypto.encrypt(b"x", "pw")

    def test_wrong_password(self):
        blob = crypto.encrypt(b"x", "right")
        with pytest.raises(crypto.BadPassword):
            crypto.decrypt(blob, "wrong")

    def test_tampered(self):
        blob = bytearray(crypto.encrypt(b"some bytes here", "pw"))
        blob[-1] ^= 1
        with pytest.raises(crypto.BadPassword):
            crypto.decrypt(bytes(blob), "pw")

    @pytest.mark.parametrize("blob", [b"", b"TVC1", b"NOPE" + b"\0" * 64])
    def test_not_a_sync_file(self, blob):
        with pytest.raises(crypto.BadPassword):
            crypto.decrypt(blob, "pw")

    def test_empty_password_refused(self):
        with pytest.raises(ValueError):
            crypto.encrypt(b"x", "")

    def test_unicode_password(self):
        assert crypto.decrypt(crypto.encrypt(b"x", "סיסמה🔑"), "סיסמה🔑") == b"x"


# ---------------------------------------------------------------- bundle
@pytest.fixture
def data_dir(tmp_path):
    d = tmp_path / "pc"
    d.mkdir()
    (d / "tv_shows.yaml").write_text("shows: []\n", "utf-8")
    (d / "tv_shows.season_watch.json").write_text("{}", "utf-8")
    (d / "tv_shows.steam.json").write_text('{"steamid": "1"}', "utf-8")
    (d / "tv_shows.sync.json").write_text("{}", "utf-8")        # own state: left out
    (d / "tv_shows.yaml.bak1").write_text("old", "utf-8")        # backups: left out
    (d / "other.season_watch.json").write_text("{}", "utf-8")    # other stem: left out
    return d


class TestBundle:
    def test_files_picked(self, data_dir):
        names = [p.name for p in bundle.bundle_files(data_dir / "tv_shows.yaml")]
        assert names == ["tv_shows.yaml", "tv_shows.season_watch.json", "tv_shows.steam.json"]

    def test_build_and_restore(self, data_dir, tmp_path):
        zipped, manifest = bundle.build(data_dir / "tv_shows.yaml", NOW)
        assert manifest["data_file"] == "tv_shows.yaml"
        assert manifest["created"].startswith("2026-12-21T10:00")
        out = tmp_path / "phone"
        got = bundle.restore(zipped, out)
        assert got["files"] == manifest["files"]
        assert (out / "tv_shows.yaml").read_text("utf-8") == "shows: []\n"
        assert (out / "tv_shows.steam.json").read_text("utf-8") == '{"steamid": "1"}'
        assert not list(out.glob("*.part"))

    def test_hash_tracks_content(self, data_dir):
        f = data_dir / "tv_shows.yaml"
        a = bundle.build(f)[1]["sha256"]
        assert bundle.build(f)[1]["sha256"] == a
        f.write_text("shows: [x]\n", "utf-8")
        assert bundle.build(f)[1]["sha256"] != a

    def test_missing_data_file(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            bundle.build(tmp_path / "nope.yaml")

    @pytest.mark.parametrize("bad", ["../evil.yaml", "sub/x.json", "C:\\x.yaml", "..", ""])
    def test_restore_refuses_unsafe_names(self, tmp_path, bad):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(bundle.MANIFEST, json.dumps(
                {"format": 1, "data_file": bad, "files": [bad]}))
        with pytest.raises(ValueError):
            bundle.restore(buf.getvalue(), tmp_path / "out")
        assert not (tmp_path / "evil.yaml").exists()

    def test_restore_refuses_newer_format(self, tmp_path):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(bundle.MANIFEST, json.dumps({"format": 99, "data_file": "a", "files": ["a"]}))
            zf.writestr("a", "x")
        with pytest.raises(ValueError):
            bundle.restore(buf.getvalue(), tmp_path / "out")


# ---------------------------------------------------------------- fake Bot API
class FakeBot:
    """Stands in for requests.post / requests.get against api.telegram.org."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.messages: dict[int, bytes] = {}
        self.pinned: int | None = None
        self.next_id = 100
        self.fail: set[str] = set()

    def _resp(self, payload, status=200):
        class R:
            status_code = status
            content = payload if isinstance(payload, bytes) else b""

            def json(self_inner):
                return payload

            def raise_for_status(self_inner):
                if status >= 400:
                    raise RuntimeError(f"HTTP {status}")
        return R()

    def post(self, url, data=None, files=None, timeout=None):
        method = url.rsplit("/", 1)[1]
        self.calls.append((method, dict(data or {})))
        if method in self.fail:
            return self._resp({"ok": False, "error_code": 400, "description": "nope"})
        if method == "sendDocument":
            self.next_id += 1
            self.messages[self.next_id] = files["document"][1]
            return self._resp({"ok": True, "result": {"message_id": self.next_id}})
        if method == "pinChatMessage":
            self.pinned = int(data["message_id"])
        if method == "deleteMessage":
            mid = int(data["message_id"])
            self.messages.pop(mid, None)
            if self.pinned == mid:
                self.pinned = None
        if method == "getChat":
            res = {"id": 1}
            if self.pinned:
                res["pinned_message"] = {"message_id": self.pinned, "date": 1,
                                         "document": {"file_id": f"F{self.pinned}"}}
            return self._resp({"ok": True, "result": res})
        if method == "getFile":
            return self._resp({"ok": True, "result": {"file_path": data["file_id"]}})
        return self._resp({"ok": True, "result": True})

    def get(self, url, timeout=None):
        mid = int(url.rsplit("/F", 1)[1])
        return self._resp(self.messages[mid])


@pytest.fixture
def bot(monkeypatch):
    fake = FakeBot()
    monkeypatch.setattr(telegram.requests, "post", fake.post)
    monkeypatch.setattr(telegram.requests, "get", fake.get)
    return fake


# ---------------------------------------------------------------- telegram
class TestTelegram:
    def test_errors_never_show_the_token(self, monkeypatch):
        def boom(url, **kw):
            raise ConnectionError(f"could not reach {url}")
        monkeypatch.setattr(telegram.requests, "post", boom)
        with pytest.raises(telegram.TelegramError) as e:
            telegram.pin(TOKEN, "1", 5)
        assert TOKEN not in str(e.value) and "<token>" in str(e.value)

    def test_api_error_reported(self, bot):
        bot.fail.add("pinChatMessage")
        with pytest.raises(telegram.TelegramError, match="nope"):
            telegram.pin(TOKEN, "1", 5)

    def test_no_token(self):
        with pytest.raises(telegram.TelegramError):
            telegram.pin("", "1", 5)

    def test_upload_too_big(self, bot):
        with pytest.raises(telegram.TelegramError):
            telegram.send_document(TOKEN, "1", "f", b"x" * (telegram.MAX_UPLOAD + 1))

    def test_nothing_pinned(self, bot):
        assert telegram.pinned_document(TOKEN, "1") is None


# ---------------------------------------------------------------- uploader
class TestUploader:
    def test_upload_pins_and_phone_fetches(self, bot, data_dir, tmp_path):
        f = data_dir / "tv_shows.yaml"
        res = uploader.upload_now(f, TOKEN, "1", "pw", now=NOW)
        assert res["status"] == "uploaded" and res["files"] == 3
        assert bot.pinned == 101
        state = uploader.load_state(f)
        assert state["message_id"] == 101 and state["last_upload"].startswith("2026-12-21")
        manifest = uploader.fetch(tmp_path / "phone", TOKEN, "1", "pw")
        assert manifest["data_file"] == "tv_shows.yaml"
        assert (tmp_path / "phone" / "tv_shows.yaml").read_text("utf-8") == "shows: []\n"

    def test_uploaded_file_is_encrypted(self, bot, data_dir):
        uploader.upload_now(data_dir / "tv_shows.yaml", TOKEN, "1", "pw", now=NOW)
        blob = bot.messages[101]
        assert blob.startswith(crypto.MAGIC) and b"shows" not in blob

    def test_unchanged_skips_upload(self, bot, data_dir):
        f = data_dir / "tv_shows.yaml"
        uploader.upload_now(f, TOKEN, "1", "pw", now=NOW)
        later = NOW + timedelta(days=1)
        res = uploader.upload_now(f, TOKEN, "1", "pw", now=later)
        assert res["status"] == "unchanged"
        assert [c for c, _ in bot.calls].count("sendDocument") == 1
        assert uploader.load_state(f)["last_check"].startswith("2026-12-22")

    def test_changed_replaces_previous(self, bot, data_dir):
        f = data_dir / "tv_shows.yaml"
        uploader.upload_now(f, TOKEN, "1", "pw", now=NOW)
        f.write_text("shows: [new]\n", "utf-8")
        uploader.upload_now(f, TOKEN, "1", "pw", now=NOW + timedelta(days=1))
        assert bot.pinned == 102 and 101 not in bot.messages

    def test_old_message_undeletable_is_unpinned(self, bot, data_dir):
        f = data_dir / "tv_shows.yaml"
        uploader.upload_now(f, TOKEN, "1", "pw", now=NOW)
        bot.fail.add("deleteMessage")
        f.write_text("shows: [new]\n", "utf-8")
        uploader.upload_now(f, TOKEN, "1", "pw", now=NOW + timedelta(days=3))
        assert ("unpinChatMessage", {"chat_id": "1", "message_id": 101}) in bot.calls

    def test_failed_send_keeps_state(self, bot, data_dir):
        f = data_dir / "tv_shows.yaml"
        bot.fail.add("sendDocument")
        with pytest.raises(telegram.TelegramError):
            uploader.upload_now(f, TOKEN, "1", "pw", now=NOW)
        assert uploader.load_state(f) == {}

    def test_fetch_wrong_password_touches_nothing(self, bot, data_dir, tmp_path):
        uploader.upload_now(data_dir / "tv_shows.yaml", TOKEN, "1", "pw", now=NOW)
        out = tmp_path / "phone"
        with pytest.raises(crypto.BadPassword):
            uploader.fetch(out, TOKEN, "1", "WRONG")
        assert not out.exists()

    def test_fetch_of_the_same_bundle_keeps_the_phones_newer_files(self, bot, data_dir, tmp_path):
        """PC off for days: the pinned bundle is the one the phone already has,
        so what the phone refreshed by itself meanwhile isn't overwritten."""
        uploader.upload_now(data_dir / "tv_shows.yaml", TOKEN, "1", "pw", now=NOW)
        phone = tmp_path / "phone"
        first = uploader.fetch(phone, TOKEN, "1", "pw")
        (phone / "tv_shows.yaml").write_text("shows: [found on the phone]\n", "utf-8")
        again = uploader.fetch(phone, TOKEN, "1", "pw", current_sha=first["sha256"])
        assert again["unchanged"] is True
        assert (phone / "tv_shows.yaml").read_text("utf-8") == "shows: [found on the phone]\n"
        # a newer upload from the PC replaces it as before
        (data_dir / "tv_shows.yaml").write_text("shows: [newer on the pc]\n", "utf-8")
        uploader.upload_now(data_dir / "tv_shows.yaml", TOKEN, "1", "pw", now=NOW + timedelta(days=1))
        newer = uploader.fetch(phone, TOKEN, "1", "pw", current_sha=first["sha256"])
        assert "unchanged" not in newer
        assert (phone / "tv_shows.yaml").read_text("utf-8") == "shows: [newer on the pc]\n"

    def test_fetch_nothing_pinned(self, bot, tmp_path):
        with pytest.raises(telegram.TelegramError, match="PC first"):
            uploader.fetch(tmp_path, TOKEN, "1", "pw")


class TestMaybeUpload:
    @pytest.fixture
    def cfg(self, monkeypatch):
        from tv_calendar import config
        for k, v in {"SYNC_UPLOAD": True, "TELEGRAM_BOT_TOKEN": TOKEN,
                     "TELEGRAM_CHAT_ID": "1", "SYNC_PASSWORD": "pw",
                     "SYNC_RETRY_MINUTES": 10.0}.items():
            monkeypatch.setattr(config, k, v)
        return config

    def test_off_or_unconfigured(self, cfg, monkeypatch, data_dir, bot):
        monkeypatch.setattr(cfg, "SYNC_PASSWORD", "")
        assert uploader.maybe_upload(data_dir / "tv_shows.yaml", now=NOW) is None
        monkeypatch.setattr(cfg, "SYNC_PASSWORD", "pw")
        monkeypatch.setattr(cfg, "SYNC_UPLOAD", False)
        assert uploader.maybe_upload(data_dir / "tv_shows.yaml", now=NOW) is None
        assert bot.calls == []

    def test_one_sync_per_day(self, cfg, data_dir, bot):
        """The day's first launch syncs; later launches that day don't."""
        f = data_dir / "tv_shows.yaml"
        assert uploader.maybe_upload(f, now=NOW) == "uploaded"
        (data_dir / "tv_shows.season_watch.json").write_text('{"x": 1}', "utf-8")
        assert uploader.maybe_upload(f, now=NOW + timedelta(minutes=30)) is None   # same day
        assert uploader.maybe_upload(f, now=NOW + timedelta(days=1)) == "uploaded"  # next day
        assert uploader.maybe_upload(f, now=NOW + timedelta(days=1, minutes=5)) is None
        assert [c for c, _ in bot.calls].count("sendDocument") == 2

    def test_unchanged_day_still_counts(self, cfg, data_dir, bot):
        f = data_dir / "tv_shows.yaml"
        uploader.maybe_upload(f, now=NOW)
        assert uploader.maybe_upload(f, now=NOW + timedelta(days=1)) == "unchanged"
        f.write_text("shows: [later]\n", "utf-8")
        assert uploader.maybe_upload(f, now=NOW + timedelta(days=1, minutes=40)) is None
        assert [c for c, _ in bot.calls].count("sendDocument") == 1

    def test_old_state_counts_its_day(self, cfg, data_dir, bot):
        """State written before this rule (no last_day) still blocks a second
        sync on the day of its last check."""
        f = data_dir / "tv_shows.yaml"
        uploader.save_state(f, {"last_check": NOW.isoformat(), "sha256": "old", "message_id": 1})
        assert uploader.maybe_upload(f, now=NOW + timedelta(minutes=10)) is None
        assert uploader.maybe_upload(f, now=NOW + timedelta(days=1)) == "uploaded"

    def test_start_thread_retries_until_the_day_succeeds(self, cfg, data_dir, monkeypatch):
        import threading
        results = iter(["failed", "failed", "uploaded"])
        calls = []
        done = threading.Event()

        def fake():
            calls.append(1)
            r = next(results)
            if r != "failed":
                done.set()
            return r
        monkeypatch.setattr(uploader, "maybe_upload", fake)
        monkeypatch.setattr(uploader, "_thread_started", threading.Event())
        assert uploader.start_sync_thread(first_delay=0, retry_seconds=0.01)
        assert done.wait(5)
        import time; time.sleep(0.1)
        assert len(calls) == 3                      # stopped after the success

    def test_failure_is_logged_not_raised(self, cfg, data_dir, bot, caplog):
        bot.fail.add("sendDocument")
        assert uploader.maybe_upload(data_dir / "tv_shows.yaml", now=NOW) == "failed"
        assert TOKEN not in caplog.text

    def test_failure_is_retried_and_shown(self, cfg, data_dir, bot):
        f = data_dir / "tv_shows.yaml"
        bot.fail.add("sendDocument")
        assert uploader.maybe_upload(f, now=NOW) == "failed"
        st = uploader.status(f)
        assert st["pending"] and st["error"] and st["error_at"] == NOW
        assert TOKEN not in st["error"]
        assert not uploader.status(f, now=NOW)["today_done"]   # a failure doesn't count
        bot.fail.clear()                                  # Telegram is back
        assert uploader.maybe_upload(f, now=NOW + timedelta(minutes=10)) == "uploaded"
        st = uploader.status(f, now=NOW + timedelta(minutes=10))
        assert st["today_done"] and not st["pending"] and not st["error"]
        assert st["last_sync_at"] == NOW + timedelta(minutes=10)

    def test_status_sees_new_changes(self, cfg, data_dir, bot):
        f = data_dir / "tv_shows.yaml"
        assert uploader.status(f)["pending"]               # never uploaded
        uploader.maybe_upload(f, now=NOW)
        assert not uploader.status(f)["pending"]
        f.write_text("shows: [z]\n", "utf-8")
        assert uploader.status(f)["pending"]               # waits for tomorrow

    def test_status_when_not_set_up(self, cfg, monkeypatch, data_dir):
        monkeypatch.setattr(cfg, "TELEGRAM_BOT_TOKEN", "")
        assert uploader.status(data_dir / "tv_shows.yaml")["set_up"] is False


def test_create_app_does_not_start_sync():
    """Uploads start from app.main() only, never from create_app (tests)."""
    import inspect
    from tv_calendar import app as app_mod
    assert "uploader.start_sync_thread" in inspect.getsource(app_mod.main)
    assert "start_sync_thread" not in inspect.getsource(app_mod.create_app)
