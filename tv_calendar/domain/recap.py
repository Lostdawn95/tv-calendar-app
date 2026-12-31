"""📼 Recap before a premiere: what happened last season, and videos that sum it up.

Opened from the 📼 beside a 🎬 Premiere badge on the calendar (season 2 and
up). Built from what TMDB already gives the app (episode titles, dates and
overviews) plus a YouTube search for recap videos of the previous season.
"""
from __future__ import annotations

import html
import urllib.parse
from dataclasses import dataclass, field
from datetime import date

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

#: Episodes of the previous season shown under "Where you left off".
LAST_EPISODES = 3


@dataclass(frozen=True)
class RecapEpisode:
    season: int            # as the calendar shows it (split-cour anime numbering)
    episode: int
    title: str
    aired: date | None
    overview: str
    raw: tuple[int, int]   # TMDB's own (season, episode)


@dataclass(frozen=True)
class Video:
    video_id: str
    title: str
    channel: str
    thumb: str

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video_id}"


@dataclass
class Recap:
    name: str
    tmdb_id: int
    season: int                          # the season that's about to start
    premiere: date | None = None
    last: list[RecapEpisode] = field(default_factory=list)   # oldest first; the finale last
    season_overview: str = ""
    videos: list[Video] = field(default_factory=list)
    episodes_before: int = 0             # how many episodes came before this season

    @property
    def previous(self) -> int:
        return max(1, self.season - 1)

    @property
    def finale(self) -> RecapEpisode | None:
        return self.last[-1] if self.last else None

    @property
    def search_url(self) -> str:
        q = f"{self.name} season {self.previous} recap"
        return "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(q)

    def gap_text(self) -> str:
        """"Season 1 ended 2 years, 3 months before this premiere"."""
        end = self.finale.aired if self.finale else None
        if not end or not self.premiere or self.premiere <= end:
            return ""
        months = (self.premiere.year - end.year) * 12 + self.premiere.month - end.month
        if self.premiere.day < end.day:
            months -= 1
        years, months = divmod(max(months, 0), 12)
        parts = []
        if years:
            parts.append(f"{years} year{'s' if years != 1 else ''}")
        if months:
            parts.append(f"{months} month{'s' if months != 1 else ''}")
        if not parts:
            days = (self.premiere - end).days
            parts.append(f"{days} day{'s' if days != 1 else ''}")
        return f"Season {self.previous} ended {', '.join(parts)} before this premiere"


def _int(v) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _date(text) -> date | None:
    try:
        return date.fromisoformat(str(text)[:10])
    except (TypeError, ValueError):
        return None


def previous_episodes(episodes, raw_season: int, raw_episode: int, shown_season: int,
                      limit: int = LAST_EPISODES) -> tuple[list[RecapEpisode], RecapEpisode | None, int]:
    """The last ``limit`` episodes of the season before the premiere at TMDB
    (raw_season, raw_episode), the premiere itself, and how many came before."""
    rows = []
    for ep in episodes or []:
        s, e = _int(ep.get("Season")), _int(ep.get("Episode"))
        if not s or s <= 0 or e is None:
            continue
        rows.append(RecapEpisode(
            season=_int(ep.get("Inferred Season")) or s, episode=_int(ep.get("Inferred Episode")) or e,
            title=str(ep.get("Title") or "").strip(), aired=_date(ep.get("Air Date")),
            overview=str(ep.get("Overview") or "").strip(), raw=(s, e)))
    rows.sort(key=lambda r: r.raw)
    here = next((i for i, r in enumerate(rows) if r.raw == (raw_season, raw_episode)), None)
    if here is None:
        # Not in TMDB's list (yet): everything before that season counts.
        before = [r for r in rows if r.raw < (raw_season, raw_episode)]
        premiere = None
    else:
        before, premiere = rows[:here], rows[here]
    prev = shown_season - 1
    last_season = [r for r in before if r.season == prev] or before
    return last_season[-limit:], premiere, len(before)


@ttl_cache(ttl=7 * 24 * 3600, copy_result=False)
def season_overview(tmdb_id: int, raw_season: int) -> str:
    if not tmdb_id or not raw_season or raw_season <= 0:
        return ""
    data = http.get_json(f"{config.TMDB_API_BASE}/tv/{int(tmdb_id)}/season/{int(raw_season)}",
                         params={"api_key": config.TMDB_API_KEY})
    return str((data or {}).get("overview") or "").strip()


_RECAP_WORDS = ("recap", "summary", "explained", "everything you need", "refresher", "catch up")


@ttl_cache(ttl=24 * 3600, copy_result=False)
def recap_videos(name: str, season: int, limit: int = 4) -> tuple[Video, ...]:
    """YouTube videos recapping ``season`` of ``name``; empty without a key."""
    key = getattr(config, "YT_API_KEY", "")
    if not key or not name:
        return ()
    data = http.get_json("https://www.googleapis.com/youtube/v3/search", params={
        "part": "snippet", "q": f"{name} season {season} recap", "type": "video",
        "maxResults": 10, "key": key, "safeSearch": "moderate", "relevanceLanguage": "en"})
    items = (data or {}).get("items") or []
    first_word = name.lower().split()[0] if name.split() else ""
    good, rest = [], []
    for it in items:
        vid = (it.get("id") or {}).get("videoId")
        sn = it.get("snippet") or {}
        if not vid:
            continue
        title = _unescape(sn.get("title") or "")
        thumbs = sn.get("thumbnails") or {}
        thumb = (thumbs.get("medium") or thumbs.get("high") or thumbs.get("default") or {}).get("url", "")
        video = Video(vid, title, _unescape(sn.get("channelTitle") or ""), thumb)
        low = title.lower()
        if first_word in low and any(w in low for w in _RECAP_WORDS):
            good.append(video)
        else:
            rest.append(video)
    good.sort(key=lambda v: "episode" in v.title.lower())   # whole-season recaps first
    return tuple((good + rest)[:limit])


def _unescape(text: str) -> str:
    return html.unescape(text)


def build_recap(tmdb_id: int, raw_season: int, raw_episode: int, shown_season: int, name: str) -> Recap:
    from .episodes import get_show_episode_details

    episodes = get_show_episode_details(tmdb_id) or []
    last, premiere, before = previous_episodes(episodes, raw_season, raw_episode, shown_season)
    recap = Recap(name=name, tmdb_id=tmdb_id, season=shown_season,
                  premiere=premiere.aired if premiere else None, last=last, episodes_before=before)
    if last:
        try:
            recap.season_overview = season_overview(tmdb_id, last[-1].raw[0])
        except Exception as exc:
            log.debug("Season overview for %s failed: %s", tmdb_id, exc)
    try:
        recap.videos = list(recap_videos(name, recap.previous))
    except Exception as exc:
        log.warning("Recap videos for %s failed: %s", name, exc)
    return recap
