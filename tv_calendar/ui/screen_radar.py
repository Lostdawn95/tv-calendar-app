"""🎬 The Movie & TV radar panel: the 🌸 Anime Radar's layout, for everything else.

Top to bottom:

* ⭐ **Spotlight**: a change to one of yours, else the biggest change, else the
  most awaited film;
* 🔗 **For you**: your shows' next seasons and the next films in your collections;
* 👁 **Tracking**: films waiting for a release date;
* 🆕 **New on the radar**: titles that joined the lists in the last two weeks;
* ⏳ **Most awaited films** (poster grid) beside 🔥 **Trending now** (ranked list);
* 📺 **Coming back**: well-known shows whose next season premieres soon;
* ✨ **New series**: brand-new shows premiering soon;
* 📰 **Headlines**: Deadline, Variety, TVLine, THR — ⭐ big news first.

The "Show" switch (All / Films / Series) keeps one kind. Everything is ranked
by 🔥 hype (TMDB popularity). Pure rendering: data from ``api/screen_radar.py``,
badges from ``sync/screen_radar.py``.
"""
from __future__ import annotations

from contextvars import ContextVar
from datetime import date, datetime

from dash import html

from ..api.screen_radar import TAG_LABEL, ScreenEntry, ScreenRadar
from ..api.trailers import trailer_href, watch_url
from ..domain.screen_track import WAITING, on_calendar
from ..sync.screen_radar import ADDED, BADGE_DAYS, DATED, KIND_HEADLINE, NEW, memory_key
from . import israel
from .hype import hype_meter, hype_score

AWAITED_LIMIT = 18
TRENDING_LIMIT = 12
STRIP_LIMIT = 16
BIG_NEWS_LIMIT = 8
MORE_NEWS_LIMIT = 14

_BADGE = {NEW: ("🆕 New on the radar", "new"), DATED: ("📅 Date announced", "date"), ADDED: ("✅ Added", "added")}


def _badge_label(ev: dict) -> tuple[str, str]:
    if ev["kind"] == DATED and ev.get("old_when"):
        return "📅 Date moved", "date"
    return _BADGE[ev["kind"]]


def action_button(e: ScreenEntry, row, watching: bool, spot: bool = False):
    """➕ adds it now (a series, or a film with a date), 👁 tracks a film with
    no date, 👁 Tracking stops. A next season of a show on your calendar shows
    ✓ (its row picks the season up); a title on the calendar needs nothing."""
    if row is not None:
        if e.kind in ("season", "new") and e.yours and not spot:
            return html.Div("✓ On your calendar", className="tvc-rc-act tvc-rc-act--have",
                            title=f"Your {row.name} row shows this by itself — nothing to add")
        return None
    index = f"screen|{e.key}|{e.title}" + ("|spot" if spot else "")
    if watching:
        label, tip, tone = "👁 Tracking", "Tracking: it goes on your calendar once it has a date · click to stop", "on"
    elif e.media == "tv" or e.date:
        label, tip, tone = "➕ Add", ("Add to the calendar — its row fills in episodes as TMDB lists them"
                                     if e.media == "tv" else "Add to the calendar on its release day"), "add"
    else:
        label, tip, tone = "👁 Track", "No release date yet: track it — it goes on your calendar by itself once it has one", "track"
    if spot:
        label = {"add": "➕ Add to calendar", "track": "👁 Track it"}.get(tone, label)
        return html.Div(label, id={'type': 'add-show-button', 'index': index}, n_clicks=0, title=tip,
                        className=f"tvc-spot-btn tvc-spot-act tvc-spot-act--{tone}")
    return html.Div(label, id={'type': 'add-show-button', 'index': index}, n_clicks=0, title=tip,
                    className=f"tvc-rc-act tvc-rc-act--{tone}")


#: ``{(media, tmdb id, season): YouTube id or None}`` for the build under way
#: (callbacks/screen_radar.py looks them up first); a title not in it links
#: through the app's ▶ route, which checks on click.
_TRAILERS: ContextVar[dict | None] = ContextVar("screen_radar_trailers", default=None)


def trailer_key(e: ScreenEntry) -> tuple:
    return e.media, int(e.id or 0), e.season if e.kind == "season" else 0


def _trailer(e: ScreenEntry, big: bool = False):
    # The official trailer only; a season premiere asks for that season's own.
    known = _TRAILERS.get() or {}
    k = trailer_key(e)
    if k in known and not known[k]:
        tip = ("No official trailer has been released yet — the ones on YouTube are fan-made "
               "concept or AI videos, so none is linked")
        return html.Span("No trailer yet", title=tip,
                         className="tvc-spot-btn tvc-spot-btn--none" if big else "tvc-anime-trailer tvc-trailer-none")
    href = watch_url(known[k]) if known.get(k) else trailer_href(e.media, e.id, e.title, k[2])
    if big:
        return html.A("▶ Watch the trailer", href=href, target="_blank", className="tvc-spot-btn tvc-spot-btn--red",
                      title="The official trailer on YouTube")
    return html.A("▶ Trailer", href=href, target="_blank", className="tvc-anime-trailer",
                  title="The official trailer on YouTube")


def _israel(e: ScreenEntry, big: bool = False):
    """🇮🇱 Planet's release in Israel (films only, when it has one)."""
    if e.media != "movie":
        return None
    c = israel.chip_for(e.title, e.start.year if e.start else None, e.alt_title, big=big)
    return html.Div(c, className="tvc-rc-il") if c is not None and not big else c


def _il_text(e: ScreenEntry):
    """The trending row is one link already (no link inside a link): the flag
    and the Planet date as plain text."""
    if e.media != "movie":
        return None
    from ..api.planet import israel_release
    f = israel_release(e.title, e.start.year if e.start else None, e.alt_title)
    if f is None:
        return None
    return html.Span([" · ", html.Img(src=israel.FLAG, alt="Israel", className="tvc-il-flag tvc-il-flag--inline"),
                      f" {f.label}"], title=f.tip)


def _sub(e: ScreenEntry, row, watching: bool):
    if e.yours and e.media == "tv":
        return html.Div(f"🔗 Your show · {e.kind_label.split(' ', 1)[1]}", className="tvc-rc-yours", title=e.yours)
    if e.yours:
        return html.Div(f"🔗 Next after {e.yours}", className="tvc-rc-yours", title=e.collection or e.yours)
    if row is not None:
        return html.Div("✓ On your calendar", className="tvc-rc-yours tvc-rc-yours--tracked")
    if watching:
        return html.Div("👁 Tracking · added once dated", className="tvc-rc-yours tvc-rc-yours--watch")
    if e.collection:
        return html.Div(f"🔁 {e.collection}", className="tvc-rc-after", title=e.collection)
    return None


def poster_card(e: ScreenEntry, today: date, watchlist, badge: dict | None = None, rank: int | None = None,
                watching: bool = False):
    row = on_calendar(e, watchlist)
    soon = e.countdown(today)
    chips = [html.Span(e.kind_label, className="tvc-rc-kind")]
    if badge:
        label, tone = _badge_label(badge)
        chips.append(html.Span(label, className=f"tvc-rc-change tvc-rc-change--{tone}",
                               title=f"Noticed {badge['day']}" + (f" · was {badge['old_when']}" if badge.get("old_when") else "")))
    art = html.Img(src=e.poster, alt=e.title, className="tvc-rc-img") if e.poster else \
        html.Div("🎬", className="tvc-rc-img tvc-rc-img--empty")
    band = html.Div([html.Span(f"📅 {e.when_text()}"), html.B(soon) if soon else None], className="tvc-rc-band")
    return html.Div([
        html.A([art, html.Div(chips, className="tvc-rc-chips"),
                html.Span(f"#{rank}", className="tvc-rc-rank") if rank else None, band],
               href=e.url, target="_blank", className="tvc-rc-art", title=e.alt_title or e.title),
        html.Div([
            html.A(e.title, href=e.url, target="_blank", className="tvc-rc-title", title=e.title),
            html.Div(e.meta, className="tvc-rc-meta") if e.meta else None,
            _israel(e),
            _sub(e, row, watching),
            html.Div([hype_meter(e.popularity, "tmdb", compact=True), _trailer(e)], className="tvc-rc-row"),
            action_button(e, row, watching),
        ], className="tvc-rc-body"),
    ], className="tvc-rc" + (" tvc-rc--yours" if e.yours else "")
       + (" tvc-rc--tracked" if row is not None and not e.yours else "")
       + (" tvc-rc--watch" if watching and row is None else ""))


def _section(title: str, count: int | None, hint: str, body, extra_class: str = ""):
    return html.Div([
        html.Div([html.Span(title), html.Span(str(count), className="tvc-anime-n") if count else None,
                  html.Span(hint, className="tvc-radar-hint")], className="tvc-radar-head"),
        body,
    ], className="tvc-radar-section " + extra_class)


def spotlight_pick(entries: list[ScreenEntry], badges: dict[str, dict], movies: list[ScreenEntry]):
    by_key = {memory_key(e): e for e in entries}
    changed = [(by_key[k], b) for k, b in badges.items() if k in by_key and not by_key[k].released]
    mine = [(e, b) for e, b in changed if e.yours]
    for pool, label in ((mine, "🔗 For you"), (changed, None)):
        if pool:
            e, b = max(pool, key=lambda eb: (eb[1]["day"], eb[0].popularity))
            return e, label or KIND_HEADLINE[b["kind"]]
    if movies:
        return movies[0], "Most awaited"
    return None, ""


def spotlight(e: ScreenEntry, label: str, today: date, watchlist, watching: bool = False):
    row = on_calendar(e, watchlist)
    soon = e.countdown(today)
    bg = e.banner or e.poster
    after = (f"🔗 Your show — {e.kind_label.split(' ', 1)[1].lower()}" if e.yours and e.media == "tv" else
             f"🔗 Next after {e.yours}, which is on your calendar" if e.yours else
             "✓ On your calendar" if row is not None else
             f"🔁 {e.collection}" if e.collection else "")
    return html.Div([
        html.Div(className="tvc-spot-bg", style={'backgroundImage': f"url('{bg}')"} if bg else {}),
        html.Div(className="tvc-spot-shade"),
        html.A(html.Img(src=e.poster, alt=e.title, className="tvc-spot-poster"), href=e.url, target="_blank")
        if e.poster else None,
        html.Div([
            html.Div([html.Span(f"⭐ {label}", className="tvc-spot-label"),
                      html.Span(e.kind_label, className="tvc-spot-kind")], className="tvc-spot-tags"),
            html.A(e.title, href=e.url, target="_blank", className="tvc-spot-title"),
            html.Div(e.alt_title, className="tvc-spot-alt") if e.alt_title else None,
            html.Div([html.Span(f"📅 {e.when_text()}"), html.B(soon) if soon else None,
                      html.Span(e.meta) if e.meta else None, _israel(e, big=True)], className="tvc-spot-when"),
            html.Div(after, className="tvc-spot-after") if after else None,
            html.Div(e.synopsis, className="tvc-spot-text") if e.synopsis else None,
            html.Div([
                _trailer(e, big=True),
                action_button(e, row, watching, spot=True),
                html.A("TMDB ↗", href=e.url, target="_blank", className="tvc-spot-btn"),
                hype_meter(e.popularity, "tmdb"),
            ], className="tvc-spot-actions"),
        ], className="tvc-spot-body"),
    ], className="tvc-spot")


def trending_row(e: ScreenEntry, rank: int, today: date, watchlist):
    row = on_calendar(e, watchlist)
    icon = "🎬" if e.media == "movie" else "📺"
    if e.released:
        status = (f"{icon} In cinemas since {e.start:%b} {e.start.day}" if e.media == "movie"
                  and (today - e.start).days <= 75 else f"{icon} Out · {e.start.year}" if e.media == "movie"
                  else f"{icon} Series · since {e.start.year}")
    else:
        soon = e.countdown(today)
        status = f"🔜 {e.when_text()}" + (f" · {soon}" if soon else "")
    score = hype_score(e.popularity, "tmdb") or 0
    return html.A([
        html.Span(str(rank), className="tvc-tr-rank" + (" tvc-tr-rank--top" if rank <= 3 else "")),
        html.Img(src=e.poster, alt="", className="tvc-tr-img") if e.poster else html.Div(icon, className="tvc-tr-img"),
        html.Div([html.Div(e.title, className="tvc-tr-title"),
                  html.Div([status, _il_text(e)], className="tvc-tr-status")], className="tvc-tr-body"),
        html.Span("✓", className="tvc-tr-mark", title="On your calendar") if row is not None else None,
        html.Span(f"🔥 {score}", className="tvc-tr-heat", title=f"Hype {score}/100 (TMDB popularity {e.popularity:,.1f})"),
    ], href=e.url, target="_blank", className="tvc-tr" + (" tvc-tr--yours" if row is not None else ""))


def headline_row(h, now: datetime):
    thumb = h.thumb or (h.match.poster if h.match else "")
    who = None
    if h.yours:
        who = html.Span(f"🔗 {h.yours}", className="tvc-nw-who tvc-nw-who--yours")
    elif h.match is not None:
        who = html.Span(h.match.title, className="tvc-nw-who")
    return html.A([
        html.Img(src=thumb, alt="", className="tvc-nw-img") if thumb else
        html.Div("📰", className="tvc-nw-img tvc-nw-img--empty"),
        html.Div([
            html.Div(h.title, className="tvc-nw-title"),
            html.Div([who, *[html.Span(TAG_LABEL[t], className=f"tvc-nw-tag tvc-nw-tag--{t}") for t in h.tags
                             if t in TAG_LABEL][:3],
                      html.Span(f"{h.source} · {h.ago(now)}", className="tvc-nw-src")], className="tvc-nw-meta"),
        ], className="tvc-nw-body"),
    ], href=h.url, target="_blank", className="tvc-nw" + (" tvc-nw--big" if h.big else ""), title=h.summary)


def tracking_strip(items: dict[str, dict]):
    rows = []
    for key, item in sorted(items.items(), key=lambda kv: (kv[1].get("status") != WAITING, kv[1].get("since", ""))):
        waiting = item.get("status") == WAITING
        state = "⏳ waiting for a release date" if waiting else f"✅ On your calendar since {item.get('added', '')}"
        rows.append(html.Div([
            html.Img(src=item["poster"], alt="", className="tvc-tk-img") if item.get("poster") else
            html.Div("🎬", className="tvc-tk-img"),
            html.Div([html.A(item.get("title", ""), href=item.get("url") or "#", target="_blank", className="tvc-tk-title"),
                      html.Div(f"📅 {item.get('when') or 'Date TBA'}", className="tvc-tk-when"),
                      html.Div(state, className="tvc-tk-state")], className="tvc-tk-body"),
            html.Div("✕", id={'type': 'add-show-button', 'index': f"screen|{key}|{item.get('title', '')}|strip"},
                     n_clicks=0, title="Stop tracking", className="tvc-tk-stop") if waiting else None,
        ], className="tvc-tk" + ("" if waiting else " tvc-tk--done")))
    return html.Div(rows, className="tvc-tk-list")


def _strip(entries, today, watchlist, badges, watching):
    return html.Div([poster_card(e, today, watchlist, badges.get(memory_key(e)), watching=e.key in watching)
                     for e in entries], className="tvc-rc-strip")


def build_screen_radar(radar: ScreenRadar | None, yours: list[ScreenEntry], headlines: list, watchlist,
                       events: list[dict], today: date | None = None, now: datetime | None = None,
                       failed: str = "", tracking: dict[str, dict] | None = None, show: str = "all",
                       trailers: dict | None = None):
    """The whole panel. ``trailers``: :func:`trailer_key` → official YouTube id
    or ``None`` (no trailer yet, so the card says so instead of offering ▶)."""
    token = _TRAILERS.set(trailers)
    try:
        return _build(radar, yours, headlines, watchlist, events, today, now, failed, tracking, show)
    finally:
        _TRAILERS.reset(token)


def _build(radar, yours, headlines, watchlist, events, today, now, failed, tracking, show):
    from ..sync.screen_radar import badges_by_key

    today = today or date.today()
    now = now or datetime.now()
    radar = radar or ScreenRadar()
    badges = badges_by_key(events)
    tracking = tracking or {}
    watching = {k for k, v in tracking.items() if v.get("status") == WAITING}

    def keep(entries):
        return [e for e in entries if show == "all" or e.media == show]

    parts: list = []
    for_you = sorted(keep([e for e in yours if not e.released]),
                     key=lambda e: (not badges.get(memory_key(e)), -e.popularity))
    shown = {memory_key(e) for e in for_you}
    everything = [*for_you, *keep(radar.movies), *keep(radar.series), *keep(radar.returning)]
    fresh, seen_fresh = [], set()
    for e in everything:
        k = memory_key(e)
        ev = badges.get(k)
        if ev and ev["kind"] == NEW and k not in shown and k not in seen_fresh and not e.released:
            fresh.append(e)
            seen_fresh.add(k)
    fresh = sorted(fresh, key=lambda e: -e.popularity)[:STRIP_LIMIT]
    shown |= seen_fresh
    awaited = [e for e in keep(radar.movies) if memory_key(e) not in shown][:AWAITED_LIMIT]
    trending = keep(radar.trending)[:TRENDING_LIMIT]
    back = [e for e in keep(radar.returning) if memory_key(e) not in shown and on_calendar(e, watchlist) is None][:STRIP_LIMIT]
    series = [e for e in keep(radar.series) if memory_key(e) not in shown][:STRIP_LIMIT]
    news = [h for h in headlines if show == "all" or h.match is None or h.match.media == show]
    big = [h for h in news if h.big][:BIG_NEWS_LIMIT]
    more = [h for h in news if not h.big][:MORE_NEWS_LIMIT]

    summary = []
    if for_you:
        summary.append(f"🔗 {len(for_you)} for you")
    changes = sum(1 for k in badges if any(memory_key(e) == k for e in everything))
    if changes:
        summary.append(f"✨ {changes} change{'s' if changes != 1 else ''} in the last {BADGE_DAYS} days")
    if back:
        summary.append(f"📺 {len(back)} coming back")
    if big:
        summary.append(f"⭐ {len(big)} big headline{'s' if len(big) != 1 else ''}")
    if summary:
        parts.append(html.Div(" · ".join(summary), className="tvc-anime-summary"))
    if failed:
        parts.append(html.Div(failed, className="tvc-radar-warn"))

    pick, label = spotlight_pick(everything, badges, keep(radar.movies) or keep(radar.returning))
    if pick is not None:
        parts.append(spotlight(pick, label, today, watchlist, pick.key in watching))

    if for_you:
        parts.append(_section("🔗 For you", len(for_you), "your shows' next seasons · the next film after yours",
                              _strip(for_you, today, watchlist, badges, watching)))
    shown_tracking = {k: v for k, v in tracking.items()
                      if v.get("status") == WAITING or str(v.get("added", "")) >= (today.isoformat()[:8] + "01")}
    if shown_tracking:
        n = sum(1 for v in shown_tracking.values() if v.get("status") == WAITING)
        parts.append(_section("👁 Tracking", n or None, "added to your calendar by itself once it has a date",
                              tracking_strip(shown_tracking)))
    if fresh:
        parts.append(_section("🆕 New on the radar", len(fresh), f"joined the lists in the last {BADGE_DAYS} days",
                              _strip(fresh, today, watchlist, badges, watching)))

    trend_box = _section("🔥 Trending now", None, "what people watch and talk about this week",
                         html.Div([trending_row(e, i, today, watchlist) for i, e in enumerate(trending, 1)],
                                  className="tvc-tr-list"), "tvc-radar-side") if trending else None
    if awaited:
        grid = _section("⏳ Most awaited films", None, "not out yet · most popular on TMDB first",
                        html.Div([poster_card(e, today, watchlist, badges.get(memory_key(e)), rank=i,
                                              watching=e.key in watching)
                                  for i, e in enumerate(awaited, 1)], className="tvc-rc-grid"), "tvc-radar-main")
        parts.append(html.Div([grid, trend_box] if trend_box else [grid], className="tvc-radar-cols"))
        trend_box = None
    if back:
        parts.append(_section("📺 Coming back", len(back), "next season premieres soon · most popular first",
                              _strip(back, today, watchlist, badges, watching)))
    if series:
        parts.append(_section("✨ New series", len(series), "brand-new shows premiering soon",
                              _strip(series, today, watchlist, badges, watching)))
    if trend_box is not None:
        parts.append(trend_box)

    if big or more:
        rows = []
        if big:
            rows.append(html.Div("⭐ Big news", className="tvc-nw-group"))
            rows.append(html.Div([headline_row(h, now) for h in big], className="tvc-nw-list"))
        if more:
            rows.append(html.Div("More news", className="tvc-nw-group"))
            rows.append(html.Div([headline_row(h, now) for h in more], className="tvc-nw-list tvc-nw-list--more"))
        parts.append(_section("📰 Headlines", None, "Deadline · Variety · TVLine · The Hollywood Reporter", html.Div(rows)))

    if pick is None and not headlines and not for_you:
        return html.Div("The radar couldn't reach TMDB or the news feeds — try again in a moment.",
                        className="tvc-radar-warn", style={'textAlign': 'center', 'padding': '30px'})
    return html.Div(parts, className="tvc-radar")
