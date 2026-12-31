"""Paste a link into Search Media to add that title straight to the calendar.

Understood links:

* TMDB    themoviedb.org/tv/1399…, themoviedb.org/movie/438631…
* IMDb    imdb.com/title/tt0944947/ (a show, a movie, or one of a show's episodes)
* Steam   store.steampowered.com/app/1091500/…
* MAL     myanimelist.net/anime/52991/…

:func:`plus_index` turns a link into the same ``kind|id|title`` index the ➕
buttons on the widget cards use, so adding goes through exactly the same path
(``callbacks.search._entry_from_plus``) — duplicates, dates and anime handling
included.
"""
from __future__ import annotations

import re

from .. import config
from ..infra import http
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

_PATTERNS = (
    ("tmdb_tv", re.compile(r"themoviedb\.org/tv/(\d+)", re.I)),
    ("tmdb_movie", re.compile(r"themoviedb\.org/movie/(\d+)", re.I)),
    ("imdb", re.compile(r"imdb\.com/(?:[a-z]{2}/)?title/(tt\d+)", re.I)),
    ("steam", re.compile(r"store\.steampowered\.com/app/(\d+)", re.I)),
    ("mal", re.compile(r"myanimelist\.net/anime/(\d+)", re.I)),
)


def parse(text) -> tuple[str, str] | None:
    """``(source, id)`` for a supported link, else None (plain search text)."""
    text = str(text or "").strip()
    if not text or " " in text or not re.search(r"(https?://|www\.|\.(com|org|net)/)", text, re.I):
        return None
    for source, pattern in _PATTERNS:
        m = pattern.search(text)
        if m:
            return source, m.group(1)
    return None


def is_link(text) -> bool:
    return parse(text) is not None


def _tmdb(path: str, **params) -> dict:
    return http.get_json(f"{config.TMDB_API_BASE}{path}",
                         params={"api_key": config.TMDB_API_KEY, **params}) or {}


def _clean(title: str) -> str:
    return str(title or "").replace("|", " ").strip()


def plus_index(text) -> tuple[str, str | None]:
    """``("", index)`` for a link that resolved, or ``(message, None)``."""
    parsed = parse(text)
    if parsed is None:
        return "That isn't a TMDB, IMDb, Steam or MyAnimeList link.", None
    source, ident = parsed
    try:
        if source == "tmdb_tv":
            name = _clean(_tmdb(f"/tv/{ident}").get("name"))
            return ("", f"tv|{ident}|{name}") if name else ("Couldn't find that show on TMDB.", None)
        if source == "tmdb_movie":
            name = _clean(_tmdb(f"/movie/{ident}").get("title"))
            return ("", f"movie|{ident}|{name}") if name else ("Couldn't find that movie on TMDB.", None)
        if source == "imdb":
            found = _tmdb(f"/find/{ident}", external_source="imdb_id")
            for item in found.get("tv_results") or []:
                return "", f"tv|{item['id']}|{_clean(item.get('name'))}"
            for item in found.get("movie_results") or []:
                return "", f"movie|{item['id']}|{_clean(item.get('title'))}"
            for item in found.get("tv_episode_results") or []:
                show = item.get("show_id")
                if show:
                    name = _clean(_tmdb(f"/tv/{show}").get("name"))
                    if name:
                        return "", f"tv|{show}|{name}"
            return "Couldn't match that IMDb title on TMDB.", None
        if source == "steam":
            from ..api.steam_wishlist import _store_items, parse_store_item

            game = parse_store_item(_store_items([int(ident)]).get(int(ident)) or {})
            if game is None:
                return "Couldn't find that game on Steam.", None
            when = game.exact_date.isoformat() if game.exact_date else ""
            return "", f"steam|{game.appid}@{when}|{_clean(game.name)}"
        if source == "mal":
            data = (http.get_json(f"{config.JIKAN_API_BASE}/anime/{ident}") or {}).get("data") or {}
            name = _clean(data.get("title_english") or data.get("title"))
            return ("", f"anime|{ident}|{name}") if name else ("Couldn't find that anime on MyAnimeList.", None)
    except Exception as exc:  # network trouble: say so, never break the add flow
        log.warning("Couldn't read link %s: %s", text, exc)
        return "Couldn't reach the site for that link. Try again in a moment.", None
    return "That link isn't supported.", None
