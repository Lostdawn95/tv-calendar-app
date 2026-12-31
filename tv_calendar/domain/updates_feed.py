"""🔔 Updates: one list of everything the app noticed about what you follow.

The pop-up toasts only show the last day or three. This gathers the same news
for longer (``UPDATES_FEED_DAYS``, 30 by default) from the two memory files the
app already keeps, newest first:

* ``<data>.season_watch.json``: new seasons, premiere dates, cancelled /
  ended / renewed shows, Steam wishlist dates and sales;
* ``<data>.date_watch.json``: episodes and movies whose release date moved;
* ``<data>.deals.json``: free games and Steam deep discounts that were announced.

Read-only: nothing here calls the network or writes a file.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from . import date_watch, season_watch
from .season_watch import (DATE_CHANGED, DATE_SET, NEW_SEASON, STATUS_CANCELED, STATUS_ENDED,
                           STATUS_REVIVED, STEAM_DATED, STEAM_DELAYED, STEAM_MOVED, STEAM_SALE)

#: tone -> what the row's badge colour means
GOOD, BAD, WARN, INFO, SALE, MUTED = "good", "bad", "warn", "info", "sale", "muted"

_TONE = {
    NEW_SEASON: GOOD, STEAM_DATED: GOOD, STATUS_REVIVED: GOOD,
    STATUS_CANCELED: BAD, STEAM_DELAYED: BAD,
    STATUS_ENDED: MUTED, STEAM_SALE: SALE,
    DATE_SET: INFO, DATE_CHANGED: WARN, STEAM_MOVED: WARN,
}


@dataclass(frozen=True)
class FeedItem:
    key: str            # stable id (what "seen" remembers)
    day: str            # ISO date the app noticed it
    icon: str
    name: str
    headline: str
    detail: str
    tone: str
    href: str | None = None
    image: str | None = None     # 🎁/🔥 the game's store art
    ended: bool = False          # 🎁 the free offer is over: shown greyed, never counted as new


def _short(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%a}, {d:%b} {d.day}"


def _season_item(e: season_watch.SeasonEvent) -> FeedItem:
    if e.kind == STEAM_SALE:
        icon = "🏷️"
    elif e.is_steam:
        icon = "🎮"
    elif e.is_status:
        icon = {STATUS_CANCELED: "🪦", STATUS_ENDED: "🏁", STATUS_REVIVED: "🔁"}[e.kind]
    else:
        icon = "📺"
    href = e.url or (f"https://www.themoviedb.org/tv/{e.tmdb_id}" if e.tmdb_id else None)
    key = f"s|{e.show_id}|{e.season}|{e.kind}|{e.premiere or 'tba'}|{e.label or ''}|{e.detected_on}"
    return FeedItem(key=key, day=e.detected_on, icon=icon, name=e.name, headline=e.headline(),
                    detail=e.when_text(), tone=_TONE.get(e.kind, INFO), href=href)


def _date_item(g: date_watch.ChangeGroup) -> FeedItem:
    what = f"{g.label} · " if g.label and g.kind == "tv" else ""
    detail = f"{what}{_short(g.old)} → {_short(g.new)}"
    if g.calendar:
        detail += " (your calendar keeps its day)"
    kind = "movie" if g.kind == "movie" else "tv"
    href = f"https://www.themoviedb.org/{kind}/{g.tmdb_id}" if g.tmdb_id else None
    return FeedItem(key=f"d|{date_watch.group_key(g)}", day=g.detected_on,
                    icon="🎬" if g.kind == "movie" else "📅", name=g.name, headline=g.headline,
                    detail=detail, tone=BAD if g.days > 0 else GOOD, href=href)


def _deal_news(data_file, today: date, days: int) -> list[dict]:
    from ..sync.game_deals import news_items
    return news_items(data_file, today, days)


def _deal_item(n: dict) -> FeedItem:
    """🎁 A free game / 🔥 a Steam top seller on deep discount (sync/game_deals.py)."""
    free = n.get("kind") == "free"
    detail = str(n.get("detail") or "")
    if free and n.get("ended"):
        # "Free on Epic until Fri, Dec 25, 18:00" → "Was free on Epic until …"
        return FeedItem(key=f"g|{n.get('key')}|{n.get('day')}", day=str(n.get("day")), icon="🎁",
                        name=str(n.get("title") or ""), headline="Offer ended",
                        detail=("Was f" + detail[1:]) if detail.startswith("Free") else detail,
                        tone=MUTED, href=n.get("url") or None, image=n.get("image") or None, ended=True)
    return FeedItem(key=f"g|{n.get('key')}|{n.get('day')}", day=str(n.get("day")),
                    icon="🎁" if free else "🔥", name=str(n.get("title") or ""),
                    headline="Free to keep" if free else "Deep discount",
                    detail=detail, tone=GOOD if free else SALE,
                    href=n.get("url") or None, image=n.get("image") or None)


def _binge_item(n: dict) -> FeedItem:
    """🍿 A stacked season that has fully aired (and is downloaded)."""
    from .planner import duration_text
    detail = f"Season {n.get('season')} · {n.get('total')} episodes"
    if n.get("minutes"):
        detail += f" · {duration_text(int(n['minutes']))}"
    tid = n.get("tmdb_id")
    return FeedItem(key=f"b|{n.get('key')}|{n.get('day')}", day=str(n.get("day")), icon="🍿",
                    name=str(n.get("name") or ""), headline="Ready for binge!", detail=detail,
                    tone=GOOD, href=f"https://www.themoviedb.org/tv/{tid}" if tid else None)


def _radar_item(n: dict) -> FeedItem:
    """🌸 An anime announcement, date or trailer (sync/anime_radar.py)."""
    from ..sync.anime_radar import KIND_HEADLINE
    kind = n.get("kind")
    detail = " · ".join(x for x in (str(n.get("kind_label") or ""), str(n.get("when") or "")) if x)
    if n.get("yours"):
        detail += f" · continues {n['yours']}"
    trailer = n.get("trailer")
    href = f"https://www.youtube.com/watch?v={trailer}" if kind == "trailer" and trailer else n.get("url")
    return FeedItem(key=f"r|{n.get('key')}|{n.get('day')}", day=str(n.get("day")),
                    icon="🌸", name=str(n.get("title") or ""),
                    headline=KIND_HEADLINE.get(kind, "Anime news"), detail=detail,
                    tone=GOOD if kind in ("new", "added") else INFO, href=href if href and href != "#" else None,
                    image=n.get("poster") or None)


def _screen_item(n: dict) -> FeedItem:
    """🎬 A film or season joined the radar, got / moved its date, or a tracked
    film was added (sync/screen_radar.py)."""
    from ..sync.screen_radar import KIND_HEADLINE
    kind = n.get("kind")
    headline = KIND_HEADLINE.get(kind, "Movie & TV news")
    if kind == "date" and n.get("old_when"):
        headline = "Date moved"
    detail = " · ".join(x for x in (str(n.get("kind_label") or ""), str(n.get("when") or "")) if x)
    if n.get("old_when"):
        detail += f" (was {n['old_when']})"
    if n.get("yours") and n.get("yours") != n.get("title"):
        detail += f" · after {n['yours']}"
    return FeedItem(key=f"s|{n.get('key')}|{n.get('day')}", day=str(n.get("day")), icon="🎬",
                    name=str(n.get("title") or ""), headline=headline, detail=detail,
                    tone=GOOD if kind in ("new", "added") else INFO, href=n.get("url") or None,
                    image=n.get("poster") or None)


def collect(data_file, today: date | None = None, days: int = 30) -> list[FeedItem]:
    """Every update from the last ``days`` days, newest first."""
    today = today or date.today()
    items: list[FeedItem] = []
    try:
        items += [_season_item(e) for e in season_watch.load_store(data_file).recent(today, days)]
    except Exception:
        pass
    try:
        changes = date_watch.recent_changes(data_file, today, days)
        items += [_date_item(g) for g in date_watch.group(changes)]
    except Exception:
        pass
    try:
        items += [_deal_item(n) for n in _deal_news(data_file, today, days)]
    except Exception:
        pass
    try:
        from ..sync.binge_watch import news_items as binge_news
        items += [_binge_item(n) for n in binge_news(data_file, today, days)]
    except Exception:
        pass
    try:
        from ..sync.anime_radar import news_items as radar_news
        items += [_radar_item(n) for n in radar_news(data_file, today, days)]
    except Exception:
        pass
    try:
        from ..sync.screen_radar import news_items as screen_news
        items += [_screen_item(n) for n in screen_news(data_file, today, days)
                  if n.get("yours") or n.get("kind") == "added"]      # 🔔 only your titles
    except Exception:
        pass
    return sorted(items, key=lambda i: (i.day, i.name.lower()), reverse=True)


def day_label(iso: str, today: date) -> str:
    d = date.fromisoformat(iso)
    if d == today:
        return "Today"
    if d == today - timedelta(days=1):
        return "Yesterday"
    return f"{d:%a}, {d:%b} {d.day}"
