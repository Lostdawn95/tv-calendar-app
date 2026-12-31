"""The few Telegram Bot API calls the sync needs.

Every request URL contains the bot token, and ``requests`` puts the URL into
its exception messages. So every failure is re-raised as ``TelegramError``
with the token masked out: it never reaches a log or the screen.
"""
from __future__ import annotations

import requests

API = "https://api.telegram.org"
TIMEOUT = 60
MAX_DOWNLOAD = 20 * 1024 * 1024   # Bot API getFile limit
MAX_UPLOAD = 50 * 1024 * 1024     # Bot API sendDocument limit


class TelegramError(RuntimeError):
    pass


def _mask(text: str, token: str) -> str:
    return text.replace(token, "<token>") if token else text


def _call(token: str, method: str, *, data=None, files=None, timeout=TIMEOUT) -> dict:
    if not token:
        raise TelegramError("No bot token set (TELEGRAM_BOT_TOKEN).")
    try:
        r = requests.post(f"{API}/bot{token}/{method}", data=data, files=files,
                          timeout=timeout)
        body = r.json()
    except Exception as exc:
        raise TelegramError(_mask(f"{method} failed: {exc}", token)) from None
    if not body.get("ok"):
        raise TelegramError(_mask(
            f"{method}: {body.get('description', 'error')} ({body.get('error_code')})",
            token))
    return body.get("result")


def send_document(token: str, chat_id: str, filename: str, data: bytes,
                  caption: str = "", *, mime: str = "application/octet-stream",
                  timeout: int = 120, notify: bool = False) -> dict:
    if len(data) > MAX_UPLOAD:
        raise TelegramError("Bundle is larger than Telegram's 50 MB bot limit.")
    return _call(token, "sendDocument",
                 data={"chat_id": chat_id, "caption": caption,
                       "disable_notification": "false" if notify else "true"},
                 files={"document": (filename, data, mime)},
                 timeout=timeout)


def send_message(token: str, chat_id: str, text: str) -> dict:
    """A normal (ringing) chat message; ``text`` is Telegram HTML."""
    return _call(token, "sendMessage", data={
        "chat_id": chat_id, "text": text[:4096], "parse_mode": "HTML",
        "disable_web_page_preview": "true"}, timeout=30)


def pin(token: str, chat_id: str, message_id: int) -> None:
    _call(token, "pinChatMessage", data={
        "chat_id": chat_id, "message_id": message_id, "disable_notification": "true"})


def unpin(token: str, chat_id: str, message_id: int) -> None:
    _call(token, "unpinChatMessage", data={"chat_id": chat_id, "message_id": message_id})


def delete(token: str, chat_id: str, message_id: int) -> None:
    _call(token, "deleteMessage", data={"chat_id": chat_id, "message_id": message_id})


def pinned_document(token: str, chat_id: str) -> dict | None:
    """The pinned message's document (``file_id``, ``file_name``, ``file_size``)
    plus the message ``date``, or None when nothing with a file is pinned."""
    chat = _call(token, "getChat", data={"chat_id": chat_id})
    msg = (chat or {}).get("pinned_message") or {}
    doc = msg.get("document")
    if not doc:
        return None
    return {**doc, "date": msg.get("date"), "message_id": msg.get("message_id")}


def download(token: str, file_id: str) -> bytes:
    info = _call(token, "getFile", data={"file_id": file_id})
    path = (info or {}).get("file_path")
    if not path:
        raise TelegramError("Telegram gave no file path (file too large?).")
    try:
        r = requests.get(f"{API}/file/bot{token}/{path}", timeout=120)
        r.raise_for_status()
    except Exception as exc:
        raise TelegramError(_mask(f"download failed: {exc}", token)) from None
    if len(r.content) > MAX_DOWNLOAD:
        raise TelegramError("Downloaded file is larger than expected.")
    return r.content
