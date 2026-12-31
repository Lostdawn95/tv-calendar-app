"""🎬 Movie & TV radar: what's coming, what's back, what's hot, and the news.

The 🌸 Anime Radar's sibling for everything else. Sources:

* **TMDB** (the key the app already uses):
  ``movies``     films not out yet, most popular first ("most awaited");
  ``series``     brand-new series premiering soon, most popular first;
  ``returning``  well-known shows whose next season premieres in the next five
                 months (episode 1 of season 2+, found per show, so mid-season
                 episodes and daily shows don't count);
  ``trending``   TMDB's trending films and series this week.
  Anime is left out everywhere (the 🌸 radar covers it), and so are talk, news,
  reality, soap and kids TV.
* **Your calendar** (``fetch_yours``): your shows' next seasons (dated, or
  announced with no date yet) and the next films in the collections of films
  on your calendar ("Avengers: Secret Wars" after "Avengers: Doomsday").
* **News**: Deadline, Variety, TVLine and The Hollywood Reporter headlines,
  tagged (renewed / cancelled / date / trailer / new project / casting / film)
  and matched to your titles or to big ones. Stories with no tag and no title
  they're about are left out.

Cached like the anime radar (30 min, then served stale while a refresh runs).
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, timedelta

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger
from .anime_radar import Headline, TitleMatcher, dedupe, parse_feed, same_story
from .franchises import GENRE_NAMES

log = get_logger(__name__)

IMG = "https://image.tmdb.org/t/p/"
TV_GENRES = {10759: "Action & Adventure", 10762: "Kids", 10763: "News", 10764: "Reality",
             10765: "Sci-Fi & Fantasy", 10766: "Soap", 10767: "Talk", 10768: "War & Politics"}
GENRES = {**GENRE_NAMES, **TV_GENRES}
#: Talk, news, reality, soap and kids TV: never "awaited".
SKIP_TV_GENRES = {10762, 10763, 10764, 10766, 10767}
ANIMATION = 16
#: Season premieres this far ahead count as "coming back".
RETURNING_DAYS = 150
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


# ---------------------------------------------------------------------------
# Entries
# ---------------------------------------------------------------------------
@dataclass
class ScreenEntry:
    id: int
    media: str                          # "movie" | "tv"
    title: str
    kind: str                           # "movie" | "new" (series) | "season" | "show" (airing)
    date: str = ""                      # ISO day; "" when there's no date yet
    season: int = 0                     # the season that premieres ("season")
    alt_title: str = ""
    poster: str = ""
    banner: str = ""
    popularity: float = 0.0
    genres: list[str] = field(default_factory=list)
    language: str = ""
    synopsis: str = ""
    collection: str = ""                # films: "The Avengers Collection"
    prequels: list[tuple[str, float]] = field(default_factory=list)   # what it follows (headline matching)
    yours: str = ""                     # the calendar title it belongs to / follows
    trend: int = 0                      # rank in this week's trending list

    @property
    def key(self) -> str:
        return f"{self.media}:{self.id}"

    @property
    def url(self) -> str:
        base = f"https://www.themoviedb.org/{self.media}/{self.id}"
        return f"{base}/season/{self.season}" if self.kind == "season" and self.season else base

    @property
    def kind_label(self) -> str:
        return {"movie": "🎬 Movie", "new": "✨ New series", "season": f"🔁 Season {self.season}" if self.season
                else "🔁 New season", "show": "📺 Series"}.get(self.kind, "📺 Series")

    @property
    def clout(self) -> float:
        return self.popularity

    @property
    def buzz(self) -> float:
        return self.popularity

    @property
    def start(self) -> date | None:
        try:
            return date.fromisoformat(self.date) if self.date else None
        except ValueError:
            return None

    @property
    def released(self) -> bool:
        s = self.start
        return s is not None and s <= date.today()

    @property
    def date_key(self) -> str:
        return self.date

    def when_text(self) -> str:
        s = self.start
        if s:
            return f"{s:%a}, {s:%b} {s.day} {s.year}"
        return "Date TBA"

    def countdown(self, today: date) -> str | None:
        s = self.start
        if s and s >= today:
            n = (s - today).days
            return "today" if n == 0 else "tomorrow" if n == 1 else f"in {n} days"
        return None

    @property
    def meta(self) -> str:
        what = "Movie" if self.media == "movie" else "TV"
        lang = self.language.upper() if self.language and self.language != "en" else ""
        return " · ".join(x for x in (", ".join(self.genres[:2]), what, lang) if x)


@dataclass
class ScreenRadar:
    movies: list[ScreenEntry] = field(default_factory=list)
    series: list[ScreenEntry] = field(default_factory=list)
    returning: list[ScreenEntry] = field(default_factory=list)
    trending: list[ScreenEntry] = field(default_factory=list)

    def all(self) -> list[ScreenEntry]:
        seen, out = set(), []
        for e in [*self.movies, *self.series, *self.returning, *self.trending]:
            if e.key not in seen:
                seen.add(e.key)
                out.append(e)
        return out


def is_anime(x: dict) -> bool:
    return ANIMATION in (x.get("genre_ids") or [g.get("id") for g in x.get("genres") or []]) and (
        x.get("original_language") == "ja" or "JP" in (x.get("origin_country") or []))


def keep_result(x: dict, media: str) -> bool:
    if x.get("adult") or is_anime(x):
        return False
    genres = set(x.get("genre_ids") or [g.get("id") for g in x.get("genres") or []])
    if media == "tv" and genres & SKIP_TV_GENRES:
        return False
    return bool(x.get("poster_path"))


def _img(path: str | None, size: str) -> str:
    return f"{IMG}{size}{path}" if path else ""


def entry_from_result(x: dict, media: str, kind: str | None = None) -> ScreenEntry:
    title = x.get("title") or x.get("name") or ""
    original = x.get("original_title") or x.get("original_name") or ""
    day = x.get("release_date") or x.get("first_air_date") or ""
    ids = x.get("genre_ids") or [g.get("id") for g in x.get("genres") or []]
    if kind is None:
        kind = "movie" if media == "movie" else ("new" if day and day > date.today().isoformat() else "show")
    return ScreenEntry(
        id=int(x["id"]), media=media, title=title, kind=kind, date=day,
        alt_title=original if original and original != title and original.isascii() else "",
        poster=_img(x.get("poster_path"), "w342"), banner=_img(x.get("backdrop_path"), "w1280"),
        popularity=round(float(x.get("popularity") or 0), 1),
        genres=[GENRES[g] for g in ids if g in GENRES and g not in SKIP_TV_GENRES],
        language=x.get("original_language") or "", synopsis=(x.get("overview") or "").strip())


# ---------------------------------------------------------------------------
# TMDB
# ---------------------------------------------------------------------------
def _get(path: str, **params) -> dict:
    response = http.get(f"{config.TMDB_API_BASE}{path}",
                        params={"api_key": config.TMDB_API_KEY, "language": "en-US", **params}, timeout=15)
    response.raise_for_status()
    return response.json() or {}


def _pages(path: str, pages: int, **params) -> list[dict]:
    out: list[dict] = []
    for page in range(1, pages + 1):
        data = _get(path, page=page, **params)
        out += data.get("results") or []
        if page >= int(data.get("total_pages") or 1):
            break
    return out


@ttl_cache(ttl=6 * 3600.0, stale=24 * 3600.0)
def tv_details(tmdb_id: int) -> dict:
    return _get(f"/tv/{int(tmdb_id)}")


@ttl_cache(ttl=24 * 3600.0, stale=3 * 24 * 3600.0)
def movie_details(tmdb_id: int) -> dict:
    return _get(f"/movie/{int(tmdb_id)}")


@ttl_cache(ttl=12 * 3600.0, stale=3 * 24 * 3600.0)
def collection(collection_id: int) -> dict:
    return _get(f"/collection/{int(collection_id)}")


def _quiet(fn, *args):
    try:
        return fn(*args)
    except Exception as exc:
        log.warning("🎬 TMDB lookup failed: %s", exc)
        return None


def next_season(details: dict, today: date | None = None) -> tuple[int, str] | None:
    """``(season, premiere day or "")`` when the show's next season is coming:
    episode 1 of a later season is scheduled, or a season after the last aired
    one is listed (announced, maybe with no date yet). Mid-season: None."""
    today = today or date.today()
    nxt = details.get("next_episode_to_air") or {}
    if nxt.get("episode_number") == 1 and nxt.get("season_number"):
        return int(nxt["season_number"]), nxt.get("air_date") or ""
    if nxt:
        return None                                     # mid-season
    last = (details.get("last_episode_to_air") or {}).get("season_number") or 0
    for s in sorted(details.get("seasons") or [], key=lambda s: s.get("season_number") or 0):
        n = s.get("season_number") or 0
        if n > last >= 1:
            day = s.get("air_date") or ""
            if not day or day >= today.isoformat():
                return n, day
    return None


def season_entry(details: dict, season: int, day: str, kind: str = "season") -> ScreenEntry:
    e = entry_from_result(details, "tv", kind=kind)
    e.season, e.date = season, day
    for s in details.get("seasons") or []:
        if s.get("season_number") == season and s.get("poster_path"):
            e.poster = _img(s["poster_path"], "w342")
    return e


def _coming_back(today: date) -> list[ScreenEntry]:
    cands = _pages("/discover/tv", 4, **{
        "air_date.gte": str(today + timedelta(days=1)), "air_date.lte": str(today + timedelta(days=RETURNING_DAYS)),
        "first_air_date.lte": str(today - timedelta(days=200)), "with_status": "0|2",
        "without_genres": ",".join(str(g) for g in sorted(SKIP_TV_GENRES)), "vote_count.gte": 150,
        "sort_by": "popularity.desc"})
    cands = [x for x in cands if keep_result(x, "tv")]
    with ThreadPoolExecutor(8) as pool:
        details = list(pool.map(lambda x: _quiet(tv_details, x["id"]), cands))
    out = []
    for det in details:
        if not det:
            continue
        nxt = next_season(det, today)
        if nxt and nxt[0] >= 2 and nxt[1]:
            out.append(season_entry(det, *nxt))
    return sorted(out, key=lambda e: -e.popularity)


@ttl_cache(ttl=1800.0, stale=6 * 3600.0)
def fetch_radar() -> ScreenRadar:
    """All four lists. Raises only when every one of them failed."""
    today = date.today()
    radar, failures = ScreenRadar(), 0
    jobs = {
        "movies": lambda: [entry_from_result(x, "movie", "movie") for x in _pages("/discover/movie", 2, **{
            "primary_release_date.gte": str(today + timedelta(days=1)), "sort_by": "popularity.desc",
            "include_adult": "false"}) if keep_result(x, "movie")],
        "series": lambda: [entry_from_result(x, "tv", "new") for x in _pages("/discover/tv", 3, **{
            "first_air_date.gte": str(today + timedelta(days=1)), "sort_by": "popularity.desc"})
            if keep_result(x, "tv")],
        "returning": lambda: _coming_back(today),
        "trending": lambda: [entry_from_result(x, x["media_type"]) for x in _pages("/trending/all/week", 2)
                             if x.get("media_type") in ("movie", "tv") and keep_result(x, x["media_type"])],
    }
    for name, job in jobs.items():
        try:
            setattr(radar, name, job())
        except Exception as exc:
            failures += 1
            log.warning("🎬 Radar list %s failed: %s", name, exc)
    if failures == len(jobs):
        raise RuntimeError("TMDB didn't answer")
    for rank, e in enumerate(radar.trending, 1):
        e.trend = rank
    return radar


# ---------------------------------------------------------------------------
# Your calendar
# ---------------------------------------------------------------------------
def calendar_rows(frame) -> tuple[tuple[tuple[int, str], ...], tuple[tuple[int, str], ...]]:
    """``(tv, movies)``: (TMDB id, name) of the calendar's non-anime shows and
    its films, once each."""
    tv, movies, seen = [], [], set()
    if frame is None:
        return (), ()
    try:
        for _, row in frame.iterrows():
            kind = str(row.get("Type", "") or "").strip().lower()
            if kind not in ("tv", "movie") or str(row.get("Anime", "") or "").strip().lower() == "anime":
                continue
            try:
                tmdb_id = int(float(row.get("TMDB ID")))
            except (TypeError, ValueError):
                continue
            if (kind, tmdb_id) in seen:
                continue
            seen.add((kind, tmdb_id))
            (tv if kind == "tv" else movies).append((tmdb_id, str(row.get("Name", "") or "").strip()))
    except Exception as exc:
        log.warning("🎬 Couldn't read the calendar: %s", exc)
    return tuple(tv), tuple(movies)


@ttl_cache(ttl=1800.0, stale=6 * 3600.0)
def fetch_yours(tv: tuple = (), movies: tuple = ()) -> list[ScreenEntry]:
    """🔗 Your shows' next seasons, and the next films in your films' collections."""
    today = date.today()
    out: list[ScreenEntry] = []
    with ThreadPoolExecutor(8) as pool:
        shows = list(pool.map(lambda r: (r, _quiet(tv_details, r[0])), tv))
        films = list(pool.map(lambda r: (r, _quiet(movie_details, r[0])), movies))
    for (tmdb_id, name), det in shows:
        if not det or is_anime(det):
            continue
        nxt = next_season(det, today)
        if nxt is None:
            continue
        season, day = nxt
        e = season_entry(det, season, day, kind="season" if season >= 2 else "new")
        e.yours = name
        out.append(e)
    mine = {tmdb_id for tmdb_id, _ in movies}
    by_collection: dict[int, list[str]] = {}
    names: dict[int, str] = {}
    for (tmdb_id, name), det in films:
        coll = (det or {}).get("belongs_to_collection") or {}
        if coll.get("id"):
            by_collection.setdefault(int(coll["id"]), []).append(name)
            names[int(coll["id"])] = coll.get("name") or ""
    with ThreadPoolExecutor(8) as pool:
        colls = list(pool.map(lambda cid: (cid, _quiet(collection, cid)), by_collection))
    for cid, data in colls:
        for part in (data or {}).get("parts") or []:
            day = part.get("release_date") or ""
            if part.get("id") in mine or (day and day <= today.isoformat()) or part.get("adult"):
                continue
            e = entry_from_result(part, "movie", "movie")
            e.collection = names.get(cid, "")
            e.yours = by_collection[cid][-1]
            e.prequels = [(t, 0.0) for t in by_collection[cid]]
            out.append(e)
    return out


# ---------------------------------------------------------------------------
# News
# ---------------------------------------------------------------------------
NEWS_FEEDS = (
    ("Deadline", "https://deadline.com/feed/"),
    ("Variety", "https://variety.com/feed/"),
    ("TVLine", "https://tvline.com/feed/"),
    ("THR", "https://www.hollywoodreporter.com/feed/"),
)
_TAGS = (
    ("renewed", re.compile(r"\b(renew(ed|s|al)?|picked up for (a )?\w+ season|season \d+ (order|pickup)|"
                           r"(second|third|fourth|fifth|sixth|\d+(st|nd|rd|th)) season)\b", re.I)),
    ("cancelled", re.compile(r"\b(cancel+(ed|s)?|axed|scrapped|to end with|ending with|final season)\b", re.I)),
    ("date", re.compile(r"\b(premiere date|release date|sets (\w+ ){0,5}(date|premiere|debut|release|return)|"
                        r"gets (\w+ ){0,3}(date|premiere|release)|(re)?dated|delayed|postponed|pushed (back|to)|"
                        r"moves? (up |back )?to (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|19|20)|"
                        r"premieres? (on|in) )\b", re.I)),
    ("trailer", re.compile(r"\b(trailer|teaser|first[- ]look|sneak peek|footage)\b", re.I)),
    ("new", re.compile(r"\b(green-?lit|greenlights?|series order|ordered to series|orders? (\w+ ){0,3}series|"
                       r"in (the )?works|in development|adaptation|reboot|spinoff|spin-off|prequel series|"
                       r"sequel (is )?(in the works|set|confirmed|greenlit))\b", re.I)),
    ("film", re.compile(r"\b(movie|film|sequel)\b", re.I)),
    ("cast", re.compile(r"\b(casts?|joins|to star|boards|to play|cast as)\b", re.I)),
)
TAG_LABEL = {"renewed": "🔁 Renewed", "cancelled": "🛑 Cancelled", "date": "📅 Date", "trailer": "▶ Trailer",
             "new": "🆕 New project", "film": "🎬 Film", "cast": "🎭 Casting"}
#: Tags that make a story news on their own (casting / "film" alone don't).
NEWSY = {"renewed", "cancelled", "date", "trailer", "new"}
_DROP_CATEGORIES = {"music", "music news", "business", "business news", "sports", "politics", "politics news",
                    "obituaries", "awards", "awards news", "theater", "theater news", "style", "lifestyle"}


def tag_headline(title: str) -> list[str]:
    tags = [name for name, rx in _TAGS if rx.search(title)]
    if "cancelled" in tags and "renewed" in tags and re.search(r"final season", title, re.I):
        tags.remove("renewed")
    return tags


def keep_story(title: str, categories: list[str]) -> bool:
    return not any(c.strip().lower() in _DROP_CATEGORIES for c in categories)


@ttl_cache(ttl=1800.0, stale=6 * 3600.0)
def fetch_news() -> list[Headline]:
    found: list[Headline] = []
    for source, url in NEWS_FEEDS:
        try:
            response = http.get(url, timeout=15)
            response.raise_for_status()
            found += parse_feed(source, response.content, keep=keep_story, tagger=tag_headline)
        except Exception as exc:
            log.warning("📰 %s feed failed: %s", source, exc)
    return dedupe(found)


#: A newsworthy story about a title this popular on TMDB is big news.
BIG_POPULARITY = 30.0


def annotate(headlines: list[Headline], entries: list[ScreenEntry], watch_names: list[str] = ()) -> list[Headline]:
    """Match each story to a title (radar or yours) and your calendar; keep the
    ones that are news (tagged) or about a title; ⭐ the big ones."""
    matcher = TitleMatcher(entries, list(watch_names), loose_watch=False)
    kept = []
    for h in headlines:
        h.match, h.yours = matcher.match(h.title)
        newsy = bool(set(h.tags) & NEWSY)
        if not (newsy or h.match is not None or h.yours):
            continue
        h.big = bool(h.yours) or bool(newsy and h.match is not None and h.match.popularity >= BIG_POPULARITY)
        kept.append(h)
    return same_story(kept)
