"""PC → phone sync through your own Telegram bot.

The PC app packs the data file and its sidecar JSONs into one zip, encrypts
it with ``SYNC_PASSWORD`` and posts it to your bot chat, pinned. The Android
app downloads the pinned file and opens it with the same password.

Modules:
    crypto    password-based AES-GCM (scrypt key)
    bundle    build / restore the zip
    telegram  the few Bot API calls needed
    uploader  "upload when the last one is older than N hours" + the thread
"""
