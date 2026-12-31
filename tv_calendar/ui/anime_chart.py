"""🌸 Anime Season Chart: a season's anime as a grid of poster cards.

Each card: poster, title (links to AniList/MAL), studio · format · episodes,
premiere date and weekly slot in your local time, 🔥 hype (AniList members),
score, genres, and ➕ to put it on the calendar (or ✓ when it's already there).
Sort by hype, premiere date or score; filter to TV series or films/specials.

Works with every provider in ``api/anime_seasons.py``: AniList gives the full
card, Jikan/TMDB fallbacks simply lack the hype and slot lines.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from dash import html

from . import badges, tokens
from .hype import hype_meter, hype_score

SORTS = ("hype", "date", "score")
FORMATS = ("all", "tv", "other")
TV_FORMATS = {"TV", "TV_SHORT", "ONA"}
FORMAT_LABEL = {"TV": "TV", "TV_SHORT": "TV short", "ONA": "ONA", "OVA": "OVA", "MOVIE": "Movie",
                "SPECIAL": "Special", "MUSIC": "Music video"}
LIMIT = 60


@dataclass
class ChartEntry:
    title: str
    alt_title: str
    poster: str
    url: str
    mal_id: int | None = None
    studios: list[str] = field(default_factory=list)
    episodes: int | None = None
    score: float | None = None
    popularity: int | None = None
    format: str = ""
    start: date | None = None
    airing: datetime | None = None          # next episode, local time
    next_episode: int | None = None
    genres: list[str] = field(default_factory=list)
    synopsis: str = ""
    trailer: str = ""                        # YouTube video id
    prequels: list[str] = field(default_factory=list)

    @property
    def hype(self) -> int:
        return hype_score(self.popularity, "anilist") or 0

    @property
    def is_tv(self) -> bool:
        return not self.format or self.format in TV_FORMATS


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def entry_from_record(rec: dict) -> ChartEntry:
    """Normalise one ``anime_seasons`` record (any provider)."""
    title = (rec.get("title_english") or rec.get("title") or "Unknown title").strip()
    alt = (rec.get("title") or "").strip()
    images = rec.get("images") or {}
    poster = rec.get("poster_large") or (images.get("jpg") or {}).get("image_url") or ""
    start = None
    for raw in (rec.get("start_date"), ((rec.get("aired") or {}).get("from") or "")[:10]):
        if raw:
            try:
                start = date.fromisoformat(raw)
                break
            except ValueError:
                pass
    airing = None
    if rec.get("airing_at"):
        try:
            airing = datetime.fromtimestamp(int(rec["airing_at"]))
        except (TypeError, ValueError, OSError):
            airing = None
    if airing is not None and rec.get("next_episode") == 1:
        # AniList's startDate is the Japanese date; the premiere's own airing
        # time gives the day it lands here (a JST-midnight show is the day before).
        start = airing.date()
    episodes = rec.get("episodes")
    return ChartEntry(
        title=title, alt_title=alt if alt.lower() != title.lower() else "",
        poster=poster, url=rec.get("url") or "#",
        mal_id=rec.get("mal_id"),
        studios=[s.get("name") for s in (rec.get("studios") or []) if isinstance(s, dict) and s.get("name")],
        episodes=int(episodes) if isinstance(episodes, (int, float)) else None,
        score=_num(rec.get("score")),
        popularity=rec.get("popularity") or rec.get("members"),
        format=(rec.get("format") or rec.get("type") or "").upper().replace(" ", "_"),
        start=start, airing=airing, next_episode=rec.get("next_episode"),
        genres=[g if isinstance(g, str) else g.get("name") for g in (rec.get("genres") or [])][:3],
        synopsis=rec.get("synopsis") or "",
        trailer=str(rec.get("trailer") or ""),
        prequels=[str(t) for t in (rec.get("prequels") or []) if t],
    )


def select(entries: list[ChartEntry], sort: str = "hype", fmt: str = "all") -> list[ChartEntry]:
    if fmt == "tv":
        entries = [e for e in entries if e.is_tv]
    elif fmt == "other":
        entries = [e for e in entries if not e.is_tv]
    if sort == "date":
        return sorted(entries, key=lambda e: (e.start or date.max, -e.hype))
    if sort == "score":
        return sorted(entries, key=lambda e: (-(e.score or 0), -e.hype))
    return sorted(entries, key=lambda e: (-(e.popularity or 0), e.start or date.max))


def _when_line(e: ChartEntry, today: date) -> str:
    parts = []
    if e.start:
        verb = "Started" if e.start < today else "Starts"
        parts.append(f"{verb} {e.start.strftime('%a, %b %d').replace(' 0', ' ')}")
    if e.airing and e.is_tv:
        parts.append(f"{e.airing.strftime('%A')}s {e.airing.strftime('%H:%M')}")
    return " · ".join(parts) or "Date TBA"


def _days(n: int) -> str:
    return "today" if n <= 0 else "tomorrow" if n == 1 else f"in {n} days"


def countdown(e: ChartEntry, today: date) -> str | None:
    """'🔜 Premieres in 12 days' before it starts; '▶ Ep 4 in 2 days' while airing."""
    if e.start and e.start > today:
        return f"🔜 Premieres {_days((e.start - today).days)}"
    if e.airing and e.next_episode and e.airing.date() >= today:
        when = _days((e.airing.date() - today).days)
        if when == "today":
            when = f"today {e.airing:%H:%M}"
        return f"▶ Ep {e.next_episode} {when}"
    return None


def tracked_prequel(e: ChartEntry, watchlist) -> str | None:
    """For a sequel: the name of the show on your calendar it continues
    (by its prequel's title, or by its own: "Sakamoto Days Season 2")."""
    if not e.prequels:
        return None
    find = getattr(watchlist, "find_series", None) or watchlist.find
    for title in [*e.prequels, e.title, e.alt_title]:
        found = find(title) if title else None
        if found is not None:
            return getattr(found, "name", None) or title
    return None


def _card(e: ChartEntry, today: date, watchlist) -> html.Div:
    tracked = watchlist.find(e.title) or (watchlist.find(e.alt_title) if e.alt_title else None)
    yours = tracked_prequel(e, watchlist)
    meta = " · ".join(x for x in (", ".join(e.studios[:2]), FORMAT_LABEL.get(e.format, e.format.title()),
                                  f"{e.episodes} eps" if e.episodes else "") if x)
    soon = countdown(e, today)
    if yours:
        sequel = html.Span(f"🔗 New season of {yours} · you watch it",
                           className="tvc-anime-sequel tvc-anime-sequel--yours",
                           title=f"Continues {yours}, which is on your calendar")
    elif e.prequels:
        sequel = html.Span("🔗 Sequel", className="tvc-anime-sequel", title=f"Continues {e.prequels[0]}")
    else:
        sequel = None
    add = None
    if tracked is None:
        add = html.Div("➕", id={'type': 'add-show-button',
                                'index': f"anime|{e.mal_id or ''}|{e.title}"},
                       n_clicks=0, title="Add to the calendar", className="tvc-anime-add")
    poster = (html.Img(src=e.poster, alt=e.title, className="tvc-anime-poster")
              if e.poster else html.Div("🌸", className="tvc-anime-poster tvc-anime-poster--empty"))
    return html.Div([
        add,
        html.A(poster, href=e.url, target="_blank"),
        html.Div([
            html.A(e.title, href=e.url, target="_blank", className="tvc-anime-title", title=e.alt_title or e.title),
            html.Div(meta, className="tvc-anime-meta") if meta else None,
            html.Div(f"📅 {_when_line(e, today)}", className="tvc-anime-when"),
            html.Div([
                html.Span(soon, className="tvc-anime-soon") if soon else None,
                sequel,
                html.A("▶ Trailer", href=f"https://www.youtube.com/watch?v={e.trailer}", target="_blank",
                       className="tvc-anime-trailer", title="Watch the trailer on YouTube") if e.trailer else None,
            ], className="tvc-anime-row") if (soon or sequel or e.trailer) else None,
            html.Div([
                hype_meter(e.popularity, "anilist"),
                html.Span(f"⭐ {e.score:.1f}", className="tvc-anime-score") if e.score else None,
                badges.tracked_badge(tracked, compact=True) if tracked is not None else None,
            ], className="tvc-anime-row"),
            html.Div([html.Span(g, className="tvc-anime-genre") for g in e.genres],
                     className="tvc-anime-genres") if e.genres else None,
            html.Div(e.synopsis, className="tvc-anime-synopsis") if e.synopsis else None,
        ], className="tvc-anime-body"),
    ], className="tvc-anime-card" + (" tvc-anime-card--tracked" if tracked is not None else "")
       + (" tvc-anime-card--yours" if yours and tracked is None else ""))


def build_chart(records: list[dict], sort: str, fmt: str, watchlist, today: date | None = None):
    today = today or date.today()
    entries = select([entry_from_record(r) for r in records], sort, fmt)
    if not entries:
        return html.Div("Nothing in this season matches the filter.",
                        style={'color': tokens.TEXT_MUTED, 'textAlign': 'center', 'padding': '30px'})
    return html.Div([_card(e, today, watchlist) for e in entries[:LIMIT]], className="tvc-anime-grid")


#: 🔜 Coming up: premieres from a week ago to two months ahead.
COMING_BACK_DAYS = 7
COMING_AHEAD_DAYS = 60


def week_label(d: date, today: date) -> str:
    """The timeline group for a premiere day (weeks run Sunday-Saturday, like the calendar)."""
    if d < today:
        return "🆕 Just started"
    if d == today:
        return "📍 Today"
    sunday = today - timedelta(days=(today.weekday() + 1) % 7)
    weeks = (d - sunday).days // 7
    if weeks == 0:
        return "This week"
    if weeks == 1:
        return "Next week"
    start = sunday + timedelta(weeks=weeks)
    end = start + timedelta(days=6)
    return f"{start:%b} {start.day} – {end:%b} {end.day}"


def coming_up(records: list[dict], fmt: str = "tv", today: date | None = None) -> list[ChartEntry]:
    """Premieres in the window, one per title, by date (most hyped first on a day)."""
    today = today or date.today()
    seen, out = set(), []
    for r in records:
        e = entry_from_record(r)
        key = e.url if e.url not in ("", "#") else e.title.lower()
        if key in seen or not e.start:
            continue
        seen.add(key)
        if today - timedelta(days=COMING_BACK_DAYS) <= e.start <= today + timedelta(days=COMING_AHEAD_DAYS):
            out.append(e)
    out = select(out, "hype", fmt)
    return sorted(out, key=lambda e: e.start)          # stable: hype order kept within a day


#: Below this hype (≈5k AniList members) a premiere counts as "quiet" and is
#: hidden from 🔜 Coming up unless it's yours or "show quiet ones" is ticked.
QUIET_HYPE = 25


def is_quiet(e: ChartEntry, watchlist) -> bool:
    if e.hype >= QUIET_HYPE:
        return False
    tracked = watchlist.find(e.title) or (watchlist.find(e.alt_title) if e.alt_title else None)
    return tracked is None and not tracked_prequel(e, watchlist)


def build_coming_up(records: list[dict], fmt: str, watchlist, today: date | None = None,
                    show_quiet: bool = True, sort: str = "hype"):
    """🔜 The next two months' premieres: 🔥 most hyped first (default),
    ⭐ best scored first, or 📅 as a week-by-week timeline."""
    today = today or date.today()
    entries = coming_up(records, fmt, today)
    hidden = 0
    if not show_quiet:
        kept = [e for e in entries if not is_quiet(e, watchlist)]
        hidden = len(entries) - len(kept)
        entries = kept
    if not entries:
        return html.Div("No premieres in the next two months match the filter."
                        + (f" ({hidden} quiet ones hidden — tick “Show quiet ones”.)" if hidden else ""),
                        style={'color': tokens.TEXT_MUTED, 'textAlign': 'center', 'padding': '30px'})
    groups: dict[str, list[ChartEntry]] = {}
    for e in entries:
        groups.setdefault(week_label(e.start, today), []).append(e)
    yours = sum(1 for e in entries if tracked_prequel(e, watchlist))
    upcoming = sum(1 for e in entries if e.start >= today)
    head = f"🔜 {upcoming} premiere{'s' if upcoming != 1 else ''} in the next {COMING_AHEAD_DAYS} days"
    if yours:
        head += f" · 🔗 {yours} sequel{'s' if yours != 1 else ''} to shows you watch"
    if hidden:
        head += f" · 🤫 {hidden} quiet one{'s' if hidden != 1 else ''} hidden"
    parts = [html.Div(head, className="tvc-anime-summary")]
    if sort in ("hype", "score"):
        ranked = select(entries, sort, "all")
        parts.append(html.Div([html.Span("🔥 Most hyped first" if sort == "hype" else "⭐ Best scored first"),
                               html.Span(str(len(ranked)), className="tvc-anime-n")], className="tvc-anime-week"))
        parts.append(html.Div([_card(e, today, watchlist) for e in ranked], className="tvc-anime-grid"))
        return html.Div(parts)
    for label, items in groups.items():
        parts.append(html.Div([html.Span(label), html.Span(str(len(items)), className="tvc-anime-n")],
                              className="tvc-anime-week"))
        parts.append(html.Div([_card(e, today, watchlist) for e in items], className="tvc-anime-grid"))
    return html.Div(parts)


def default_tab_offset(today: date) -> int:
    """0 = current season; 1 = next, when the current one has under 3 weeks left
    (in late December "this season" is Winter, which hasn't started yet)."""
    from ..api.anime_seasons import SEASON_MONTHS, current_season

    name, year = current_season(today)
    last_month = SEASON_MONTHS[name.lower()][1]
    end = date(year + (last_month == 12), (last_month % 12) + 1, 1)
    return 1 if (end - today).days <= 21 else 0
