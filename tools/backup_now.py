"""📦 Force a backup of your data to your Telegram bot chat, right now.

Same encrypted bundle as the daily phone sync (data file + its sidecar JSONs,
locked with SYNC_PASSWORD), sent even when nothing changed. It becomes the
pinned file the phone app downloads; the previous one is removed so the chat
keeps one copy. Counts as today's sync.

    python tools/backup_now.py            # back up now
    python tools/backup_now.py --dry-run  # only build and encrypt it, send nothing
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def main(argv: list[str]) -> int:
    from tv_calendar import config
    from tv_calendar.sync import bundle, crypto, uploader

    dry = "--dry-run" in argv
    data_file = config.DATA_FILE
    print(f"📦 Backing up {data_file}")
    missing = [n for n, v in (("TELEGRAM_BOT_TOKEN", config.TELEGRAM_BOT_TOKEN),
                              ("TELEGRAM_CHAT_ID", config.TELEGRAM_CHAT_ID),
                              ("SYNC_PASSWORD", config.SYNC_PASSWORD)) if not v]
    if missing:
        print("❌ Not set up: add " + ", ".join(missing) + " to .env first.")
        return 2
    if dry:
        zipped, manifest = bundle.build(data_file)
        blob = crypto.encrypt(zipped, config.SYNC_PASSWORD)
        print(f"✔ Dry run: {len(manifest['files'])} files, {len(blob) / 1024:.0f} KB encrypted. Nothing sent.")
        return 0
    try:
        res = uploader.upload_now(data_file, config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID,
                                  config.SYNC_PASSWORD, force=True)
    except Exception as exc:          # Telegram errors are token-free
        print(f"❌ Backup failed: {exc}")
        return 1
    state = uploader.load_state(data_file)
    now = uploader._now()
    state["last_day"] = uploader._local_day(now)
    state["last_sync_at"] = now.isoformat(timespec="seconds")
    uploader.save_state(data_file, state)
    print(f"✔ Backed up to Telegram: {res['files']} files, {res['bytes'] / 1024:.0f} KB "
          "(pinned in your bot chat).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
