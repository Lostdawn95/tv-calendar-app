"""📡 Anime radar: what's announced, what's trending, and the anime news.

Two sources, both public and keyless:

* **AniList** (one GraphQL request for three lists):
  ``announced``  not yet released, most popular first (the "most awaited");
  ``fresh``      not yet released, newest AniList entries first: a new entry
                 appears within hours of an announcement, so this is the
                 "just announced" list ("Dandadan Movie", "Slime season 4
                 part 5"...);
  ``trending``   airing or upcoming, by AniList's trending score (what people
                 are talking about this week).
* **News feeds**: Anime News Network and MyAnimeList's RSS headlines, kept to
  anime news (not manga, games or industry), tagged (new anime / new season /
  film / trailer / date) and matched to titles you watch or that are big.

Everything is cached (radar 30 min, news 30 min, then served stale while a
refresh runs), so opening the 🌸 panel costs nothing after the first time.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from html import unescape

from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

ANILIST_URL = "https://graphql.anilist.co"

_FIELDS = """id idMal siteUrl title { romaji english } format status popularity trending
  startDate { year month day } season seasonYear episodes averageScore genres bannerImage
  coverImage { large extraLarge color } studios(isMain: true) { nodes { name } }
  description(asHtml: false) trailer { id site } nextAiringEpisode { airingAt episode }
  relations { edges { relationType(version: 2) node { id type popularity title { english romaji } } } }"""

RADAR_QUERY = f"""query {{
  announced: Page(page: 1, perPage: 50) {{
    media(type: ANIME, isAdult: false, status: NOT_YET_RELEASED, sort: POPULARITY_DESC) {{ {_FIELDS} }} }}
  fresh: Page(page: 1, perPage: 50) {{
    media(type: ANIME, isAdult: false, status: NOT_YET_RELEASED, sort: ID_DESC) {{ {_FIELDS} }} }}
  trending: Page(page: 1, perPage: 30) {{
    media(type: ANIME, isAdult: false, status_in: [RELEASING, NOT_YET_RELEASED], sort: TRENDING_DESC) {{ {_FIELDS} }} }}
}}"""

FORMAT_LABEL = {"TV": "TV", "TV_SHORT": "TV short", "ONA": "ONA", "OVA": "OVA", "MOVIE": "Movie",
                "SPECIAL": "Special", "MUSIC": "Music video"}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


# ---------------------------------------------------------------------------
# AniList entries
# ---------------------------------------------------------------------------
@dataclass
class RadarEntry:
    id: int
    title: str
    alt_title: str = ""
    url: str = "#"
    mal_id: int | None = None
    format: str = ""
    status: str = ""
    popularity: int = 0
    trending: int = 0
    year: int | None = None
    month: int | None = None
    day: int | None = None
    season: str = ""
    season_year: int | None = None
    episodes: int | None = None
    score: float | None = None
    genres: list[str] = field(default_factory=list)
    studios: list[str] = field(default_factory=list)
    poster: str = ""
    banner: str = ""
    color: str = ""
    synopsis: str = ""
    trailer: str = ""                      # YouTube video id
    airing: datetime | None = None         # next episode, local time
    next_episode: int | None = None
    prequels: list[tuple[str, int]] = field(default_factory=list)   # (title, popularity)

    # --- what it is -------------------------------------------------------
    @property
    def kind(self) -> str:
        """movie / sequel / special / new."""
        if self.format == "MOVIE":
            return "movie"
        if self.prequels:
            return "sequel"
        if self.format in ("OVA", "SPECIAL", "MUSIC"):
            return "special"
        return "new"

    @property
    def kind_label(self) -> str:
        return {"movie": "🎬 Movie", "sequel": "🔁 New season" if self.format in ("TV", "TV_SHORT", "ONA", "")
                else "🔁 Sequel", "special": "📼 Special", "new": "✨ New anime"}[self.kind]

    @property
    def franchise_popularity(self) -> int:
        return max((p for _t, p in self.prequels), default=0)

    @property
    def clout(self) -> int:
        """How big a deal it is: its own fans, or the show it continues."""
        return max(self.popularity, self.franchise_popularity)

    @property
    def buzz(self) -> int:
        """Ranking for brand-new entries: own fans weigh more than the franchise."""
        return 3 * self.popularity + self.franchise_popularity

    @property
    def released(self) -> bool:
        return self.status not in ("NOT_YET_RELEASED", "")

    # --- when -------------------------------------------------------------
    @property
    def start(self) -> date | None:
        if self.year and self.month and self.day:
            try:
                return date(self.year, self.month, self.day)
            except ValueError:
                return None
        return None

    @property
    def sort_date(self) -> tuple[int, int, int]:
        """For ordering by date when only part of it is known (TBA last)."""
        month = self.month or {"WINTER": 1, "SPRING": 4, "SUMMER": 7, "FALL": 10}.get(self.season.upper(), 13)
        return (self.year or self.season_year or 9999, month, self.day or 32)

    @property
    def date_key(self) -> str:
        """What's known of the date, as precise as it is ("2027-10", "2027", "")."""
        if not self.year:
            return f"{self.season.lower()}-{self.season_year}" if self.season and self.season_year else ""
        if self.month and self.day:
            return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"
        if self.month:
            return f"{self.year:04d}-{self.month:02d}"
        if self.season and self.season_year == self.year:
            return f"{self.season.lower()}-{self.year}"
        return f"{self.year:04d}"

    def when_text(self) -> str:
        s = self.start
        if s:
            return f"{s:%a}, {s:%b} {s.day} {s.year}"
        if self.year and self.month:
            return f"{MONTHS[self.month - 1]} {self.year}"
        if self.season and (self.season_year or self.year):
            return f"{self.season.capitalize()} {self.season_year or self.year}"
        if self.year:
            return str(self.year)
        return "Date TBA"

    def countdown(self, today: date) -> str | None:
        s = self.start
        if s and s >= today and not self.released:
            n = (s - today).days
            return "today" if n == 0 else "tomorrow" if n == 1 else f"in {n} days"
        if self.airing and self.next_episode and self.airing.date() >= today:
            n = (self.airing.date() - today).days
            when = f"today {self.airing:%H:%M}" if n == 0 else "tomorrow" if n == 1 else f"in {n} days"
            return f"Ep {self.next_episode} {when}"
        return None

    @property
    def meta(self) -> str:
        return " · ".join(x for x in (", ".join(self.studios[:2]), FORMAT_LABEL.get(self.format, self.format.title()),
                                      f"{self.episodes} eps" if self.episodes else "") if x)


@dataclass
class Radar:
    announced: list[RadarEntry] = field(default_factory=list)
    fresh: list[RadarEntry] = field(default_factory=list)
    trending: list[RadarEntry] = field(default_factory=list)

    def all(self) -> list[RadarEntry]:
        seen, out = set(), []
        for e in [*self.announced, *self.fresh, *self.trending]:
            if e.id not in seen:
                seen.add(e.id)
                out.append(e)
        return out


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text or "")
    text = re.sub(r"\(Source:[^)]*\)\s*$", "", unescape(text)).strip()
    return re.sub(r"\n{2,}", "\n", text)


def entry_from_media(m: dict) -> RadarEntry:
    titles = m.get("title") or {}
    start = m.get("startDate") or {}
    cover = m.get("coverImage") or {}
    trailer = m.get("trailer") or {}
    nxt = m.get("nextAiringEpisode") or {}
    airing = None
    if nxt.get("airingAt"):
        try:
            airing = datetime.fromtimestamp(int(nxt["airingAt"]))
        except (TypeError, ValueError, OSError):
            airing = None
    prequels = []
    for edge in ((m.get("relations") or {}).get("edges") or []):
        node = (edge or {}).get("node") or {}
        if edge.get("relationType") in ("PREQUEL", "PARENT") and node.get("type") == "ANIME":
            t = node.get("title") or {}
            name = t.get("english") or t.get("romaji")
            if name:
                prequels.append((name, int(node.get("popularity") or 0)))
            if t.get("romaji") and t.get("english") and t["romaji"] != t["english"]:
                prequels.append((t["romaji"], int(node.get("popularity") or 0)))
    english, romaji = titles.get("english"), titles.get("romaji")
    title = english or romaji or "Unknown title"
    score = m.get("averageScore")
    entry = RadarEntry(
        id=int(m.get("id") or 0), title=title,
        alt_title=romaji if romaji and romaji != title else "",
        url=m.get("siteUrl") or "#", mal_id=m.get("idMal"),
        format=m.get("format") or "", status=m.get("status") or "",
        popularity=int(m.get("popularity") or 0), trending=int(m.get("trending") or 0),
        year=start.get("year"), month=start.get("month"), day=start.get("day"),
        season=m.get("season") or "", season_year=m.get("seasonYear"),
        episodes=m.get("episodes"),
        score=round(score / 10, 1) if isinstance(score, (int, float)) else None,
        genres=list(m.get("genres") or [])[:3],
        studios=[n.get("name") for n in ((m.get("studios") or {}).get("nodes") or []) if n.get("name")],
        poster=cover.get("extraLarge") or cover.get("large") or "",
        banner=m.get("bannerImage") or "", color=cover.get("color") or "",
        synopsis=_clean(m.get("description") or ""),
        trailer=str(trailer.get("id") or "") if str(trailer.get("site") or "").lower() == "youtube" else "",
        airing=airing, next_episode=nxt.get("episode"),
        prequels=prequels,
    )
    if airing is not None and entry.next_episode == 1:
        # AniList's start date is Japan's; the premiere's airing time gives the
        # day it lands here (a JST-midnight show is the day before).
        d = airing.date()
        entry.year, entry.month, entry.day = d.year, d.month, d.day
    return entry


def parse_radar(body: dict) -> Radar:
    data = (body or {}).get("data") or {}
    out = Radar()
    for key in ("announced", "fresh", "trending"):
        media = ((data.get(key) or {}).get("media")) or []
        setattr(out, key, [entry_from_media(m) for m in media if m and m.get("id")])
    return out


@ttl_cache(ttl=1800.0, stale=6 * 3600.0)
def fetch_radar() -> Radar:
    """The three AniList lists in one request. Raises when AniList is down."""
    response = http.post(ANILIST_URL, json={"query": RADAR_QUERY},
                         headers={"Content-Type": "application/json", "Accept": "application/json"},
                         timeout=20)
    response.raise_for_status()
    body = response.json()
    if body.get("errors"):
        raise RuntimeError(f"AniList error: {body['errors'][:1]}")
    radar = parse_radar(body)
    if not (radar.announced or radar.trending):
        raise RuntimeError("AniList returned no radar entries")
    log.info("📡 Anime radar: %d announced, %d fresh, %d trending",
             len(radar.announced), len(radar.fresh), len(radar.trending))
    return radar


MEDIA_QUERY = f"""query ($ids: [Int]) {{
  Page(page: 1, perPage: 50) {{ media(id_in: $ids, type: ANIME) {{ {_FIELDS} }} }}
}}"""


def fetch_media(ids: list[int]) -> dict[int, RadarEntry]:
    """Fresh AniList entries for these ids (👁 tracked titles). Raises when down."""
    ids = [int(i) for i in ids][:50]
    if not ids:
        return {}
    response = http.post(ANILIST_URL, json={"query": MEDIA_QUERY, "variables": {"ids": ids}},
                         headers={"Content-Type": "application/json", "Accept": "application/json"},
                         timeout=20)
    response.raise_for_status()
    body = response.json()
    if body.get("errors"):
        raise RuntimeError(f"AniList error: {body['errors'][:1]}")
    media = (((body.get("data") or {}).get("Page") or {}).get("media")) or []
    return {e.id: e for e in (entry_from_media(m) for m in media if m and m.get("id"))}


# ---------------------------------------------------------------------------
# News headlines
# ---------------------------------------------------------------------------
NEWS_FEEDS = (
    ("ANN", "https://www.animenewsnetwork.com/news/rss.xml?ann-edition=w"),
    ("MAL", "https://myanimelist.net/rss/news.xml"),
)
_MEDIA_NS = "{http://search.yahoo.com/mrss/}"

_TAGS = (
    ("film", re.compile(r"\b(film|movie|theatrical)\b", re.I)),
    ("season", re.compile(r"\b(season|sequel|cour|part \d|\d+(st|nd|rd|th) (season|part|cour)|final arc|new arc)\b", re.I)),
    ("new", re.compile(r"\b(gets (\w+ ){0,2}anime|anime adaptation|(is )?announced|announces|in production|green-?lit|"
                       r"new (tv )?anime|gets (tv|anime|film)|reveals .*\banime\b.*\b(project|adaptation))\b", re.I)),
    ("trailer", re.compile(r"\b(trailer|teaser|promo|pv|video|visual)\b", re.I)),
    ("date", re.compile(r"\b(debut|premiere|premieres|opening|opens|release date|(jan|febr)uary|march|april|may|june|july|"
                        r"august|september|october|november|december|(spring|summer|fall|autumn|winter) 20\d\d|20\d\d)\b", re.I)),
)
TAG_LABEL = {"new": "🆕 New anime", "season": "🔁 New season", "film": "🎬 Film",
             "trailer": "▶ Trailer", "date": "📅 Date"}
_ANIME_HINT = re.compile(r"\b(anime|season|film|movie|trailer|promo|sequel|cour|tv|ova|ona|episode|premiere|debut)\b", re.I)
_NOT_ANIME = re.compile(r"^(manga|light novel|novel|webtoon)\b(?!.*\banime\b)|\bmanga\b.*\b(ends|launches|hiatus|resumes)\b(?!.*\banime\b)", re.I)


@dataclass
class Headline:
    title: str
    url: str
    source: str
    published: datetime | None = None
    thumb: str = ""
    summary: str = ""
    tags: list[str] = field(default_factory=list)
    match: RadarEntry | None = None      # the radar title it's about
    yours: str | None = None             # the show on your calendar it's about
    big: bool = False

    def ago(self, now: datetime | None = None) -> str:
        if not self.published:
            return ""
        secs = ((now or datetime.now()) - self.published).total_seconds()
        if secs < 3600:
            return f"{max(1, int(secs // 60))}m ago"
        if secs < 86400:
            return f"{int(secs // 3600)}h ago"
        days = int(secs // 86400)
        return "yesterday" if days == 1 else f"{days}d ago"


def tag_headline(title: str) -> list[str]:
    tags = [name for name, rx in _TAGS if rx.search(title)]
    if "new" in tags and ("season" in tags or "film" in tags):
        tags.remove("new")             # "Third Season in Production" is a season, not a new anime
    return tags


def is_anime_news(title: str, category: str = "") -> bool:
    if category:
        return category.strip().lower() == "anime"
    return bool(_ANIME_HINT.search(title)) and not _NOT_ANIME.search(title)


def _thumb(item) -> str:
    """The item's picture: <media:thumbnail>, an image <media:content>, or an
    image <enclosure> (feeds differ)."""
    el = item.find(f"{_MEDIA_NS}thumbnail")
    if el is not None and ((el.text or "").strip() or el.get("url")):
        return ((el.text or "").strip() or el.get("url") or "").strip()
    for el in item.findall(f"{_MEDIA_NS}content"):
        url = (el.get("url") or "").strip()
        if el.get("medium") == "image" or re.search(r"\.(jpe?g|png|webp)(\?|$)", url, re.I):
            return url
    el = item.find("enclosure")
    if el is not None and str(el.get("type") or "").startswith("image"):
        return (el.get("url") or "").strip()
    return ""


def parse_feed(source: str, content: bytes, keep=None, tagger=None) -> list[Headline]:
    """Headlines from one RSS feed. ``keep(title, categories)`` picks the
    stories (default: anime news); ``tagger(title)`` tags them."""
    if b"<!DOCTYPE" in content[:2000].upper():
        raise ValueError("refusing a feed with a DOCTYPE")
    root = ET.fromstring(content)
    tagger = tagger or tag_headline
    out = []
    for item in root.iter("item"):
        title = unescape((item.findtext("title") or "").strip())
        link = (item.findtext("link") or "").strip()
        if not title or not link.startswith("http"):
            continue
        if keep is None:
            if not is_anime_news(title, item.findtext("category") or ""):
                continue
        elif not keep(title, [unescape((c.text or "").strip()) for c in item.findall("category")]):
            continue
        published = None
        try:
            stamp = parsedate_to_datetime(item.findtext("pubDate") or "")
            published = stamp.astimezone().replace(tzinfo=None) if stamp.tzinfo else stamp
        except (TypeError, ValueError, IndexError):
            published = None
        thumb = _thumb(item)
        if "?_location" in link:
            link = link.split("?_location")[0]
        out.append(Headline(title=title, url=link, source=source, published=published,
                            thumb=thumb if thumb.startswith("https://") else "",
                            summary=_clean(item.findtext("description") or "")[:280],
                            tags=tagger(title)))
    return out


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2}


def dedupe(headlines: list[Headline]) -> list[Headline]:
    """Same story from both feeds: keep one (the one with a picture, else the first)."""
    kept: list[Headline] = []
    for h in sorted(headlines, key=lambda h: (not h.thumb, -(h.published.timestamp() if h.published else 0))):
        words = _words(h.title)
        if any(len(words & _words(k.title)) / max(1, len(words | _words(k.title))) >= 0.55 for k in kept):
            continue
        kept.append(h)
    return sorted(kept, key=lambda h: h.published or datetime.min, reverse=True)


@ttl_cache(ttl=1800.0, stale=6 * 3600.0)
def fetch_news() -> list[Headline]:
    """Anime headlines from both feeds, newest first. [] only if both fail."""
    found: list[Headline] = []
    for source, url in NEWS_FEEDS:
        try:
            response = http.get(url, timeout=15)
            response.raise_for_status()
            found += parse_feed(source, response.content)
        except Exception as exc:
            log.warning("📰 %s news feed failed: %s", source, exc)
    return dedupe(found)


# ---------------------------------------------------------------------------
# Matching headlines to titles
# ---------------------------------------------------------------------------
_STOP = {"season", "anime", "movie", "film", "the movie", "monster", "summer", "winter", "spring", "promise",
         "spotlight", "love", "hero", "final", "special", "new", "part", "girl", "world", "story", "ghost"}
_CUT = re.compile(r"\s*(:| - | – |\(|\[).*$")
_TAIL = re.compile(r"\s+(season \d+|\d+(st|nd|rd|th) season|part \d+|cour \d+|final season|the movie|movie|film|"
                   r"(2|3|4|5|ii|iii|iv))$", re.I)


def norm(text: str) -> str:
    from ..domain.watchlist import normalise
    return normalise(text)


def title_keys(title: str) -> set[str]:
    """Ways a headline might name ``title``: the full name and its core
    ("Jujutsu Kaisen: The Culling Game Part 2" → "jujutsu kaisen")."""
    keys = set()
    if not title:
        return keys
    for variant in (title, _CUT.sub("", title)):
        v = variant.strip()
        for _ in range(2):
            v = _TAIL.sub("", v).strip()
        k = norm(v)
        if k and k not in _STOP and (len(k) >= 6 if " " in k else len(k) >= 7):
            keys.add(k)
    return keys


class TitleMatcher:
    """Finds which known title a headline is about (longest name wins)."""

    def __init__(self, entries: list[RadarEntry], watch_names: list[str] = (), loose_watch: bool = True) -> None:
        """``loose_watch=False``: calendar titles match by their full name only
        ("Star Wars: The Mandalorian and Grogu" is not every Star Wars story)."""
        self._keys: list[tuple[str, RadarEntry | None, str | None]] = []
        for e in entries:
            for t in [e.title, e.alt_title, *[p for p, _ in e.prequels]]:
                for k in title_keys(t):
                    self._keys.append((k, e, None))
        for name in watch_names:
            keys = title_keys(name) if loose_watch else {k for k in title_keys(name) if k == norm(name)}
            for k in keys:
                self._keys.append((k, None, name))
        self._keys.sort(key=lambda x: -len(x[0]))

    def match(self, text: str) -> tuple[RadarEntry | None, str | None]:
        hay = f" {norm(text)} "
        entry = yours = None
        for key, e, name in self._keys:
            if f" {key} " in hay:
                if name and yours is None:
                    yours = name
                if e is not None and entry is None:
                    entry = e
                if entry is not None and yours is not None:
                    break
        return entry, yours


#: A headline about a title this big (its fans, or its franchise's) is big news.
BIG_CLOUT = 20000


def annotate(headlines: list[Headline], radar: Radar | None, watch_names: list[str] = ()) -> list[Headline]:
    matcher = TitleMatcher(radar.all() if radar else [], list(watch_names))
    for h in headlines:
        h.match, h.yours = matcher.match(h.title)
        news = bool(set(h.tags) & {"new", "season", "film", "date", "trailer"})
        h.big = bool(h.yours) or bool(news and h.match is not None and h.match.clout >= BIG_CLOUT)
    return same_story(headlines)


def same_story(headlines: list[Headline]) -> list[Headline]:
    """One story reported by both feeds under different names ("Reincarnated as
    a Sword Anime Gets 3rd Season" / "'Tensei shitara Ken deshita' Third Season
    in Production"): same matched title, same kind of news, within two days.
    The English (ANN) headline is kept; the matched poster stands in for a picture."""
    def kind(h):
        return next((t for t in ("film", "season", "new") if t in h.tags), None)

    kept: list[Headline] = []
    for h in sorted(headlines, key=lambda h: h.source != "ANN"):
        twin = next((k for k in kept if h.match is not None and k.match is not None and k.match.id == h.match.id
                     and kind(k) and kind(k) == kind(h) and h.published and k.published
                     and abs((h.published - k.published).total_seconds()) <= 2 * 86400), None)
        if twin is None:
            kept.append(h)
    return sorted(kept, key=lambda h: h.published or datetime.min, reverse=True)
