"""📡 The Radar tab of the 🌸 anime panel.

Top to bottom:

* ⭐ **Spotlight**: one big banner for the biggest news (a change on a show
  you watch, else the biggest fresh change, else the biggest new announcement);
* 🔗 **For you**: announced seasons / films of shows on your calendar;
* 🆕 **Just announced**: AniList's newest entries that matter (big franchise,
  or already lots of fans), newest first;
* ⏳ **Most awaited** (poster grid) beside 🔥 **Trending now** (ranked list);
* 📰 **Headlines**: anime news, ⭐ big news (your shows, big franchises) first.

Pure rendering: the data comes from ``api/anime_radar.py`` and the change
badges from ``sync/anime_radar.py``.
"""
from __future__ import annotations

from datetime import date, datetime

from dash import html

from ..api.anime_radar import TAG_LABEL, Headline, Radar, RadarEntry
from ..domain.anime_track import WAITING, dated
from ..sync.anime_radar import ADDED, BADGE_DAYS, DATED, KIND_HEADLINE, NEW, TRAILER, yours_for
from . import israel
from .hype import hype_meter

#: Brand-new entries shown under 🆕 need this much clout (own or franchise fans).
FRESH_MIN_CLOUT = 8000
FRESH_LIMIT = 14
AWAITED_LIMIT = 18
TRENDING_LIMIT = 12
BIG_NEWS_LIMIT = 8
MORE_NEWS_LIMIT = 14

_BADGE = {NEW: ("🆕 Just announced", "new"), DATED: ("📅 Date announced", "date"),
          TRAILER: ("▶ New trailer", "trailer"), ADDED: ("✅ Added", "added")}


def _yt(trailer: str) -> str:
    return f"https://www.youtube.com/watch?v={trailer}"


def action_button(e: RadarEntry, tracked, yours: str | None, watching: bool, spot: bool = False):
    """➕ when it has a date (on the calendar now), 👁 when it doesn't (tracked
    until it does), 👁 Tracking when already followed (click to stop). Nothing
    for titles on the calendar or seasons of shows on it (their row updates)."""
    if tracked is not None:
        return None
    if yours and e.format not in ("MOVIE", "SPECIAL", "OVA", "MUSIC"):
        # A new season of a show on the calendar: that row shows it already.
        if spot:
            return None
        return html.Div("✓ On your calendar", className="tvc-rc-act tvc-rc-act--have",
                        title=f"Your {yours} row shows this season by itself — nothing to add")
    index = f"radar|{e.id}|{e.title}" + ("|spot" if spot else "")
    if watching:
        label, tip, tone = "👁 Tracking", "Tracking: it goes on your calendar once it has a date · click to stop", "on"
    elif dated(e):
        label, tip, tone = "➕ Add", "Add to the calendar", "add"
    else:
        label, tip, tone = "👁 Track", "No date yet: track it — it goes on your calendar by itself once a date is announced", "track"
    if spot:
        label = {"add": "➕ Add to calendar", "track": "👁 Track it"}.get(tone, label)
        return html.Div(label, id={'type': 'add-show-button', 'index': index}, n_clicks=0, title=tip,
                        className=f"tvc-spot-btn tvc-spot-act tvc-spot-act--{tone}")
    return html.Div(label, id={'type': 'add-show-button', 'index': index}, n_clicks=0, title=tip,
                    className=f"tvc-rc-act tvc-rc-act--{tone}")


def _tracked(e: RadarEntry, watchlist):
    if watchlist is None:
        return None
    find = getattr(watchlist, "find_exact", None) or watchlist.find
    return find(e.title) or (find(e.alt_title) if e.alt_title else None)


def _israel(e: RadarEntry, big: bool = False):
    """🇮🇱 An anime film's release at Planet, when it has one."""
    if e.format != "MOVIE":
        return None
    c = israel.chip_for(e.title, e.year, e.alt_title, big=big)
    return html.Div(c, className="tvc-rc-il") if c is not None and not big else c


def poster_card(e: RadarEntry, today: date, watchlist, badge: dict | None = None, rank: int | None = None,
                watching: bool = False):
    """A tall poster card: kind and change chips on the art, the date band below it."""
    yours = yours_for(e, watchlist)
    tracked = _tracked(e, watchlist)
    soon = e.countdown(today)
    chips = [html.Span(e.kind_label, className="tvc-rc-kind")]
    if badge:
        label, tone = _BADGE[badge["kind"]]
        chips.append(html.Span(label, className=f"tvc-rc-change tvc-rc-change--{tone}",
                               title=f"Noticed {badge['day']}"))
    art = html.Img(src=e.poster, alt=e.title, className="tvc-rc-img") if e.poster else \
        html.Div("🌸", className="tvc-rc-img tvc-rc-img--empty")
    band = html.Div([html.Span(f"📅 {e.when_text()}"), html.B(soon) if soon else None], className="tvc-rc-band")
    sub = None
    if yours:
        sub = html.Div(f"🔗 Continues {yours} · you watch it", className="tvc-rc-yours", title=yours)
    elif tracked is not None:
        sub = html.Div("✓ On your calendar", className="tvc-rc-yours tvc-rc-yours--tracked")
    elif watching:
        sub = html.Div("👁 Tracking · added once dated", className="tvc-rc-yours tvc-rc-yours--watch")
    elif e.prequels:
        sub = html.Div(f"🔁 After {e.prequels[0][0]}", className="tvc-rc-after", title=e.prequels[0][0])
    return html.Div([
        html.A([art, html.Div(chips, className="tvc-rc-chips"),
                html.Span(f"#{rank}", className="tvc-rc-rank") if rank else None, band],
               href=e.url, target="_blank", className="tvc-rc-art", title=e.alt_title or e.title),
        html.Div([
            html.A(e.title, href=e.url, target="_blank", className="tvc-rc-title", title=e.title),
            html.Div(e.meta, className="tvc-rc-meta") if e.meta else None,
            _israel(e),
            sub,
            html.Div([
                hype_meter(e.popularity, "anilist", compact=True),
                html.A("▶ Trailer", href=_yt(e.trailer), target="_blank", className="tvc-anime-trailer",
                       title="Watch the trailer on YouTube") if e.trailer else None,
            ], className="tvc-rc-row"),
            action_button(e, tracked, yours, watching),
        ], className="tvc-rc-body"),
    ], className="tvc-rc" + (" tvc-rc--yours" if yours else "") + (" tvc-rc--tracked" if tracked is not None else "")
       + (" tvc-rc--watch" if watching and tracked is None else ""))


def _section(title: str, count: int | None, hint: str, body, extra_class: str = ""):
    return html.Div([
        html.Div([html.Span(title), html.Span(str(count), className="tvc-anime-n") if count else None,
                  html.Span(hint, className="tvc-radar-hint")], className="tvc-radar-head"),
        body,
    ], className="tvc-radar-section " + extra_class)


def spotlight_pick(radar: Radar, badges: dict[int, dict], watchlist) -> tuple[RadarEntry | None, str]:
    entries = {e.id: e for e in radar.all()}
    changed = [(entries[i], b) for i, b in badges.items() if i in entries]
    mine = [(e, b) for e, b in changed if yours_for(e, watchlist)]
    for pool, label in ((mine, "🔗 For you"), (changed, None)):
        if pool:
            e, b = max(pool, key=lambda eb: (eb[1]["day"], eb[0].clout))
            return e, label or KIND_HEADLINE[b["kind"]]
    fresh = [e for e in radar.fresh[:20] if e.clout >= FRESH_MIN_CLOUT]
    if fresh:
        return max(fresh, key=lambda e: e.buzz), "Just announced"
    if radar.announced:
        return radar.announced[0], "Most awaited"
    return None, ""


def spotlight(e: RadarEntry, label: str, today: date, watchlist, watching: bool = False):
    yours = yours_for(e, watchlist)
    soon = e.countdown(today)
    bg = e.banner or e.poster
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
            html.Div(f"🔗 Continues {yours}, which you watch" if yours else
                     (f"🔁 After {e.prequels[0][0]}" if e.prequels else ""), className="tvc-spot-after")
            if (yours or e.prequels) else None,
            html.Div(e.synopsis, className="tvc-spot-text") if e.synopsis else None,
            html.Div([
                html.A("▶ Watch the trailer", href=_yt(e.trailer), target="_blank", className="tvc-spot-btn tvc-spot-btn--red")
                if e.trailer else None,
                action_button(e, _tracked(e, watchlist), yours, watching, spot=True),
                # (a season of a show you watch gets the button too: films and
                # spin-offs need their own calendar entry)
                html.A("AniList ↗", href=e.url, target="_blank", className="tvc-spot-btn"),
                hype_meter(e.popularity, "anilist"),
            ], className="tvc-spot-actions"),
        ], className="tvc-spot-body"),
    ], className="tvc-spot")


def trending_row(e: RadarEntry, rank: int, today: date, watchlist):
    yours = yours_for(e, watchlist)
    tracked = _tracked(e, watchlist)
    if e.released:
        status = f"▶ Airing · {e.countdown(today)}" if e.countdown(today) else "▶ Airing"
    else:
        soon = e.countdown(today)
        status = f"🔜 {e.when_text()}" + (f" · {soon}" if soon else "")
    mark = "✓" if tracked is not None else ("🔗" if yours else "")
    return html.A([
        html.Span(str(rank), className="tvc-tr-rank" + (" tvc-tr-rank--top" if rank <= 3 else "")),
        html.Img(src=e.poster, alt="", className="tvc-tr-img") if e.poster else
        html.Div("🌸", className="tvc-tr-img"),
        html.Div([html.Div(e.title, className="tvc-tr-title"),
                  html.Div(status, className="tvc-tr-status")], className="tvc-tr-body"),
        html.Span(mark, className="tvc-tr-mark", title="On your calendar" if tracked is not None else
                  (f"Continues {yours}" if yours else "")) if mark else None,
        html.Span(f"🔥 {e.trending}", className="tvc-tr-heat", title="AniList trending score (activity this week)"),
    ], href=e.url, target="_blank", className="tvc-tr" + (" tvc-tr--yours" if (yours or tracked is not None) else ""))


def headline_row(h: Headline, now: datetime):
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
    """👁 What you're tracking (waiting for a date) and what it already added."""
    rows = []
    for key, item in sorted(items.items(), key=lambda kv: (kv[1].get("status") != WAITING, kv[1].get("since", ""))):
        waiting = item.get("status") == WAITING
        state = ("⏳ " + (item.get("note") or "waiting for a date")) if waiting else \
            f"✅ On your calendar since {item.get('added', '')}"
        rows.append(html.Div([
            html.Img(src=item["poster"], alt="", className="tvc-tk-img") if item.get("poster") else
            html.Div("🌸", className="tvc-tk-img"),
            html.Div([html.A(item.get("title", ""), href=item.get("url") or "#", target="_blank", className="tvc-tk-title"),
                      html.Div(f"📅 {item.get('when') or 'Date TBA'}", className="tvc-tk-when"),
                      html.Div(state, className="tvc-tk-state")], className="tvc-tk-body"),
            html.Div("✕", id={'type': 'add-show-button', 'index': f"radar|{key}|{item.get('title', '')}|strip"},
                     n_clicks=0, title="Stop tracking", className="tvc-tk-stop") if waiting else None,
        ], className="tvc-tk" + ("" if waiting else " tvc-tk--done")))
    return html.Div(rows, className="tvc-tk-list")


def build_radar(radar: Radar | None, headlines: list[Headline], watchlist, events: list[dict],
                today: date | None = None, now: datetime | None = None, failed: str = "",
                tracking: dict[str, dict] | None = None):
    from ..sync.anime_radar import badges_by_id

    today = today or date.today()
    now = now or datetime.now()
    radar = radar or Radar()
    badges = badges_by_id(events)
    tracking = tracking or {}
    watching = {int(k) for k, v in tracking.items() if v.get("status") == WAITING}
    parts: list = []

    # 🔗 For you: anything upcoming that continues a show on your calendar.
    upcoming = [e for e in radar.all() if not e.released]
    for_you = sorted([e for e in upcoming if yours_for(e, watchlist)],
                     key=lambda e: -e.popularity)          # 🔥 most hyped first
    shown = {e.id for e in for_you}
    fresh = [e for e in radar.fresh if e.clout >= FRESH_MIN_CLOUT and e.id not in shown][:FRESH_LIMIT]
    shown |= {e.id for e in fresh}
    awaited = [e for e in radar.announced if e.id not in shown][:AWAITED_LIMIT]
    trending = radar.trending[:TRENDING_LIMIT]
    big = [h for h in headlines if h.big][:BIG_NEWS_LIMIT]
    more = [h for h in headlines if not h.big][:MORE_NEWS_LIMIT]

    summary = []
    if for_you:
        summary.append(f"🔗 {len(for_you)} for you")
    news_count = sum(1 for e in badges.values())
    if news_count:
        summary.append(f"✨ {news_count} change{'s' if news_count != 1 else ''} in the last {BADGE_DAYS} days")
    if fresh:
        summary.append(f"🆕 {len(fresh)} just announced")
    if big:
        summary.append(f"⭐ {len(big)} big headline{'s' if len(big) != 1 else ''}")
    if summary:
        parts.append(html.Div(" · ".join(summary), className="tvc-anime-summary"))
    if failed:
        parts.append(html.Div(failed, className="tvc-radar-warn"))

    pick, label = spotlight_pick(radar, badges, watchlist)
    if pick is not None:
        parts.append(spotlight(pick, label, today, watchlist, pick.id in watching))

    if for_you:
        parts.append(_section("🔗 For you", len(for_you), "new seasons and films of shows on your calendar",
                              html.Div([poster_card(e, today, watchlist, badges.get(e.id), watching=e.id in watching) for e in for_you],
                                       className="tvc-rc-strip")))
    shown_tracking = {k: v for k, v in tracking.items()
                      if v.get("status") == WAITING or str(v.get("added", "")) >= (today.isoformat()[:8] + "01")}
    if shown_tracking:
        n = sum(1 for v in shown_tracking.values() if v.get("status") == WAITING)
        parts.append(_section("👁 Tracking", n or None, "added to your calendar by itself once a date is announced",
                              tracking_strip(shown_tracking)))
    if fresh:
        parts.append(_section("🆕 Just announced", len(fresh), "newest on AniList · big franchises or already popular",
                              html.Div([poster_card(e, today, watchlist, badges.get(e.id), watching=e.id in watching) for e in fresh],
                                       className="tvc-rc-strip")))

    columns = []
    if awaited:
        columns.append(_section("⏳ Most awaited", None, "not out yet · most AniList fans first",
                                html.Div([poster_card(e, today, watchlist, badges.get(e.id), rank=i, watching=e.id in watching)
                                          for i, e in enumerate(awaited, 1)], className="tvc-rc-grid"),
                                "tvc-radar-main"))
    if trending:
        columns.append(_section("🔥 Trending now", None, "what people talk about this week",
                                html.Div([trending_row(e, i, today, watchlist) for i, e in enumerate(trending, 1)],
                                         className="tvc-tr-list"), "tvc-radar-side"))
    if columns:
        parts.append(html.Div(columns, className="tvc-radar-cols"))

    if big or more:
        news = []
        if big:
            news.append(html.Div("⭐ Big news", className="tvc-nw-group"))
            news.append(html.Div([headline_row(h, now) for h in big], className="tvc-nw-list"))
        if more:
            news.append(html.Div("More anime news", className="tvc-nw-group"))
            news.append(html.Div([headline_row(h, now) for h in more], className="tvc-nw-list tvc-nw-list--more"))
        parts.append(_section("📰 Headlines", None, "Anime News Network · MyAnimeList", html.Div(news)))

    if not parts or (pick is None and not headlines):
        return html.Div("The radar couldn't reach AniList or the news feeds — try again in a moment.",
                        className="tvc-radar-warn", style={'textAlign': 'center', 'padding': '30px'})
    return html.Div(parts, className="tvc-radar")
