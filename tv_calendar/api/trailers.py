"""Trailers: the YouTube link for a film or show, from TMDB's /videos.

Looked up only when a ▶ button is clicked (through the app's ``/trailer/...``
route), so rendering cards costs no extra requests — except the 🎬 Radar,
which checks its titles up front so it offers ▶ only where a trailer exists.

**Films and (non-anime) shows: real, official trailers only.**

* TMDB marks each video ``official`` when the studio, network or streamer
  posted it; only those are used.
* Each candidate is then checked against YouTube itself (oEmbed, no key):
  removed or private videos are dropped, and so is anything whose video title
  or channel looks fan-made — "concept trailer", "fan made", "AI", "what if",
  parody, "reimagined"… and the known fake-trailer channels.
* None left: **there is no trailer** — nothing is played and no YouTube search
  is offered first, because for a film like *Avengers: Secret Wars* that search
  is wall-to-wall fake "concept trailers".

Anime (from AniList / MyAnimeList) and games keep their own lookups (a YouTube
search), with the same fan-made filter on the results.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, wait
from urllib.parse import quote_plus

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger
from . import youtube

log = get_logger(__name__)


class LookupFailed(Exception):
    """TMDB / YouTube didn't answer: try again later rather than remember 'no trailer'."""


#: Words in a video's or channel's name that give away a fan-made video.
_FAKE = re.compile(
    r"\bconcept\b|\bfan[\s\-]?(made|film|trailer|edit|cut|art)\b|\bfanmade\b|\bparody\b|\bspoof\b"
    r"|\bunofficial\b|\bnot official\b|\bai[\s\-]?(generated|made|trailer|version)\b|\bmade (with|by) ai\b"
    r"|\(ai\)|\bwhat if\b"
    r"|\bre-?imagined\b|\bre-?cut\b|\bmash-?up\b|\bhonest trailers?\b|\bpredictions?\b|\bbreakdown\b"
    r"|\breaction\b|\bexplained\b|\bdeepfake\b|\bfake\b",
    re.I)

#: Channels known for fake "trailers" (lower-case). YouTube cut their ads in 2025.
FAKE_CHANNELS = frozenset({"screen culture", "kh studio", "teaser pro"})


def looks_fake(*texts: str) -> bool:
    """A video / channel name that gives away a fan-made or AI 'trailer'."""
    return any(t and (_FAKE.search(t) or t.strip().lower() in FAKE_CHANNELS) for t in texts)


def youtube_search_url(title: str, official: bool = False) -> str:
    words = f"{title} official trailer" if official else f"{title} trailer"
    return f"https://www.youtube.com/results?search_query={quote_plus(words)}"


def _rank(video: dict) -> tuple:
    """Best first: trailers, then teasers; official first; English before
    other languages; newest first within a tie."""
    kind = {"Trailer": 0, "Teaser": 1}.get(video.get("type"), 2)
    return (kind, 0 if video.get("official") else 1,
            0 if video.get("iso_639_1") == "en" else 1,
            "".join(chr(255 - ord(c)) for c in str(video.get("published_at") or "")))


def _all_videos(path: str) -> list[dict]:
    """Every YouTube trailer and teaser TMDB lists under ``/<path>/videos``.
    Raises :class:`LookupFailed` when TMDB doesn't answer."""
    try:
        resp = http.get(f"{config.TMDB_API_BASE}/{path}/videos",
                        params={"api_key": config.TMDB_API_KEY, "include_video_language": "en,null"},
                        timeout=10)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        data = resp.json() or {}
    except Exception as exc:
        log.warning("Trailer lookup failed for %s: %s", path, exc)
        raise LookupFailed(path) from exc
    return [v for v in data.get("results") or []
            if v.get("site") == "YouTube" and v.get("key") and v.get("type") in ("Trailer", "Teaser")]


def _videos_or_none(path: str) -> list[dict]:
    try:
        return _all_videos(path)
    except LookupFailed:
        return []


def _tmdb_videos(path: str) -> list[dict]:
    """Only the official ones (posted by the studio / network / streamer) whose
    name doesn't give away a fan edit."""
    return [v for v in _all_videos(path) if v.get("official") is True and not looks_fake(v.get("name", ""))]


@ttl_cache(ttl=7 * 24 * 3600, copy_result=False)
def _on_youtube(key: str) -> tuple[str, str] | None:
    """``(channel, video title)`` from YouTube's oEmbed; ``None`` when the video
    is gone or private. ``("", "")`` when it exists but can't be embedded.
    Raises :class:`LookupFailed` when YouTube doesn't answer (not cached)."""
    try:
        resp = http.get("https://www.youtube.com/oembed",
                        params={"url": watch_url(key), "format": "json"},
                        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}, timeout=8)
    except Exception as exc:
        raise LookupFailed(key) from exc
    if resp.status_code in (400, 404):
        return None
    if resp.status_code in (401, 403):            # embedding turned off — still a real video
        return "", ""
    if resp.status_code >= 300:
        raise LookupFailed(f"{key}: HTTP {resp.status_code}")
    try:
        data = resp.json()
    except ValueError as exc:
        raise LookupFailed(key) from exc
    return str(data.get("author_name") or ""), str(data.get("title") or "")


def _genuine(video: dict) -> bool:
    """Still on YouTube, and neither its title nor its channel looks fan-made.
    When YouTube can't be asked, TMDB's 'official' has to do."""
    try:
        found = _on_youtube(video["key"])
    except LookupFailed:
        return True
    if found is None:
        return False
    channel, title = found
    return not looks_fake(channel, title)


def watch_url(key: str) -> str:
    return f"https://www.youtube.com/watch?v={key}"


def _best(videos: list[dict]) -> str | None:
    """The best of ``videos`` (official films / shows): ranked, then checked on
    YouTube one by one."""
    for v in sorted(videos, key=_rank)[:5]:
        if _genuine(v):
            return v["key"]
    return None


@ttl_cache(ttl=12 * 3600, copy_result=False, stale=24 * 3600)
def official_trailer(kind: str, tmdb_id: int, season: int = 0) -> str | None:
    """YouTube id of the film's / show's official trailer (a later season's own
    first, then the show's), or ``None`` — there is no real trailer yet.
    Raises :class:`LookupFailed` when TMDB doesn't answer, so that isn't
    remembered as 'no trailer'."""
    if kind not in ("movie", "tv") or not tmdb_id:
        return None
    paths = [f"{kind}/{int(tmdb_id)}"]
    if kind == "tv" and season > 1:
        paths.insert(0, f"tv/{int(tmdb_id)}/season/{int(season)}")
    for path in paths:
        key = _best(_tmdb_videos(path))
        if key:
            return key
    return None


def find_official(kind: str, tmdb_id, season: int = 0) -> str | None:
    """:func:`official_trailer`, with a failed lookup read as 'none found'."""
    try:
        return official_trailer(kind, int(tmdb_id or 0), int(season or 0))
    except (LookupFailed, ValueError, TypeError):
        return None


def official_trailers(items, timeout: float | None = None) -> dict:
    """``{(kind, tmdb id, season): YouTube id or None}`` for many titles at
    once (the 🎬 Radar's cards), looked up side by side.

    With ``timeout``, titles not answered by then are left out (their ▶
    checks on click); their lookups carry on in the background and fill the
    cache for next time. A failed lookup is left out too, never read as 'no
    trailer'."""
    todo = list(dict.fromkeys((k, int(i or 0), int(s or 0)) for k, i, s in items if k in ("movie", "tv") and i))
    if not todo:
        return {}

    def one(t):
        try:
            return official_trailer(*t)
        except LookupFailed:
            return LookupFailed

    pool = ThreadPoolExecutor(max_workers=10, thread_name_prefix="trailers")
    futures = {pool.submit(one, t): t for t in todo}
    done, _ = wait(futures, timeout=timeout)
    pool.shutdown(wait=False)
    out = {}
    for f in done:
        value = f.result()
        if value is not LookupFailed:
            out[futures[f]] = value
    return out


def trailer_url(kind: str, tmdb_id: int, title: str = "", season: int = 0) -> str | None:
    """The ▶ link: the official trailer's watch page. Films and shows with no
    real trailer: ``None`` (the route says so). Anything else: a search."""
    if kind not in ("movie", "tv"):
        return youtube_search_url(title)
    key = find_official(kind, tmdb_id, season)
    return watch_url(key) if key else None


#: What the hover popup can ask for ("anime" / "anime-movie" may carry a TMDB
#: id: they keep the anime lookup, not the official-only rule).
HOVER_KINDS = ("movie", "tv", "anime", "anime-movie", "game")

NO_TRAILER = "No official trailer yet"


def _search_query(kind: str, title: str, season: int) -> str:
    if kind == "game":
        return f"{title} game trailer"
    if kind in ("tv", "anime") and season > 1:
        return f"{title} season {season} trailer"
    return f"{title} trailer"


@ttl_cache(ttl=24 * 3600, copy_result=False)
def _anime_or_game_video(kind: str, tmdb_id: int, title: str, season: int = 0) -> dict:
    def search() -> str | None:
        return youtube.search_trailer_video(_search_query(kind, title, season), title) if title else None

    def best(videos):
        ok = [v for v in videos if not looks_fake(v.get("name", ""))]
        return sorted(ok, key=_rank)[0]["key"] if ok else None

    key = None
    if kind in ("anime", "anime-movie") and tmdb_id:
        # Anime: TMDB's trailers (official or not — studios' and Crunchyroll's
        # uploads are often unflagged), a later season's own first; a search
        # before the show's first trailer, which is the wrong one.
        base = f"{'movie' if kind == 'anime-movie' else 'tv'}/{int(tmdb_id)}"
        if kind == "anime" and season > 1:
            key = best(_videos_or_none(f"{base}/season/{int(season)}")) or search()
        key = key or best(_videos_or_none(base))
    key = key or search()
    return {"video": key, "url": watch_url(key) if key else youtube_search_url(title)}


def trailer_video(kind: str, tmdb_id: int, title: str, season: int = 0) -> dict:
    """The trailer a calendar entry's hover popup plays.

    Films and shows: the official trailer only (a later season's own first —
    Daredevil S2's, not the show's first one); none → ``video`` and ``url``
    empty and ``note`` says there's no official trailer yet. Anime and games:
    YouTube's search, as before. Returns
    ``{"video": <YouTube id or None>, "url": <watch page, a search, or "">}``.
    """
    if kind in ("movie", "tv"):
        key = find_official(kind, tmdb_id, season)
        if key:
            return {"video": key, "url": watch_url(key)}
        return {"video": None, "url": "", "note": NO_TRAILER}
    return _anime_or_game_video(kind, tmdb_id, title, season)


trailer_video.cache_clear = lambda: (_anime_or_game_video.cache_clear(),  # type: ignore[attr-defined]
                                     official_trailer.cache_clear())


def trailer_href(kind: str, tmdb_id, title: str, season: int = 0) -> str:
    """The ▶ button's link: the app's redirect route when there is a TMDB id,
    else (MyAnimeList cards) a YouTube search straight away."""
    if kind in ("movie", "tv") and str(tmdb_id or "").isdigit():
        tail = f"&season={int(season)}" if kind == "tv" and season and int(season) > 1 else ""
        return f"/trailer/{kind}/{tmdb_id}?title={quote_plus(title)}{tail}"
    return youtube_search_url(title)
