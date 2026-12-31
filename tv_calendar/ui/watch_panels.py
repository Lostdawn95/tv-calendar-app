"""Rendering for the 🔔 Updates and 🍿 Watch Planner sidebar sections.

Plain components plus class names; the look lives in :data:`WATCH_PANELS_CSS`
(design-token colours, so light/dark mode needs no callback)."""
from __future__ import annotations

from datetime import date

from dash import html

from ..domain.planner import BingeStatus, CatchUp, MovieStatus, NewSeason, duration_text
from ..domain.updates_feed import FeedItem, day_label

REMOVE_TYPE = "planner-remove"
PICK_TYPE = "binge-pick"          # 🍿 "binge it?" ☐ / ✕ on a new anime season


def _fmt(d: date, today: date) -> str:
    text = f"{d:%a}, {d:%b} {d.day}"
    return text if d.year == today.year else f"{text}, {d.year}"


def _in(d: date, today: date) -> str:
    n = (d - today).days
    if n <= 0:
        return "today"
    return "tomorrow" if n == 1 else f"in {n} days"


def _name(text: str, href: str | None):
    if href:
        return html.A(text, href=href, target="_blank", className="tvc-wp-name", title=text)
    return html.Span(text, className="tvc-wp-name", title=text)


def _pill(text: str, tone: str):
    return html.Span(text, className=f"tvc-wp-pill tvc-wp-pill--{tone}")


# ---------------------------------------------------------------- 🔔 Updates
def updates_header(new_count: int):
    if not new_count:
        return "🔔 Updates"
    return ["🔔 Updates", html.Span(str(new_count), className="tvc-upd-count",
                                    title=f"{new_count} new")]


def updates_body(items: list[FeedItem], today: date, seen: set[str], days: int):
    if not items:
        return html.Div([
            html.Div("Nothing new yet.", className="tvc-wp-empty-title"),
            html.Div("New seasons, premiere dates, cancelled or ended shows, release "
                     "date changes and Steam wishlist news about what you follow "
                     f"show up here for {days} days.", className="tvc-wp-empty"),
        ])
    out, current = [], None
    for item in items:
        if item.day != current:
            current = item.day
            out.append(html.Div(day_label(item.day, today), className="tvc-upd-day"))
        ended = getattr(item, "ended", False)
        is_new = item.key not in seen and not ended
        picture = None
        if getattr(item, "image", None):
            img = html.Img(src=item.image, alt="", className="tvc-upd-art")
            picture = (html.A(img, href=item.href, target="_blank", className="tvc-upd-art-link")
                       if item.href else img)
        out.append(html.Div([
            html.Span(item.icon, className="tvc-upd-icon"),
            picture,
            html.Div([
                html.Div([_name(item.name, item.href),
                          html.Span(className="tvc-upd-dot", title="New") if is_new else None],
                         className="tvc-upd-top"),
                html.Div([_pill(item.headline, item.tone),
                          html.Span(item.detail, className="tvc-wp-muted")], className="tvc-upd-line"),
            ], className="tvc-upd-main"),
        ], className="tvc-upd-row" + (" tvc-upd-row--new" if is_new else "")
                     + (" tvc-upd-row--ended" if ended else "")))
    return out


# ---------------------------------------------------------------- 🍿 Planner
def _remove(show_id: str, what: str):
    return html.Button("✕", id={"type": REMOVE_TYPE, "key": show_id}, n_clicks=0,
                       className="tvc-wp-x", title=f"Take it off {what}")


def _bar(watched: int, aired: int, total: int):
    denom = max(total, aired, 1)
    return html.Div([
        html.Div(className="tvc-wp-bar-aired", style={"width": f"{aired / denom * 100:.1f}%"}),
        html.Div(className="tvc-wp-bar-seen", style={"width": f"{watched / denom * 100:.1f}%"}),
    ], className="tvc-wp-bar", title=f"{watched} watched · {aired} aired · {total} in the season")


def _done(show_id: str):
    return html.Button("✔ Done", id={"type": REMOVE_TYPE, "key": show_id}, n_clicks=0,
                       className="tvc-wp-done", title="Done binge: take it off the stack")


def binge_card(b: BingeStatus, today: date):
    href = f"https://www.themoviedb.org/tv/{b.tmdb_id}" if b.tmdb_id else None
    if b.done:
        pill = _pill("🎉 All watched", "done")
    elif b.premiere:
        pill = _pill(f"Season {b.season} starts {_fmt(b.premiere, today)} · {_in(b.premiere, today)}", "info")
    elif b.binge_ready:
        pill = _pill(f"🍿 {b.name} season {b.season} is ready for binge!", "good")
    elif b.ready:
        pill = _pill(f"✅ All aired · 💾 {b.on_disk}/{b.total} downloaded", "wait")
    elif b.finale:
        pill = _pill(f"Finale {_fmt(b.finale, today)} · {_in(b.finale, today)}", "wait")
    else:
        pill = _pill("Finale date not announced", "wait")
    facts = [f"Season {b.season}", f"{b.aired}/{b.total} aired"]
    if b.waiting:
        facts.append(f"{b.waiting} waiting")
    if b.left:
        facts.append(f"{duration_text(b.minutes_left)} to watch")
    if b.next_episode and not b.ready and not b.premiere:
        facts.append(f"next {_fmt(b.next_episode, today)}")
    if b.on_disk is not None and not b.premiere:
        facts.append(f"💾 {b.on_disk}/{b.total} on disk")
    finished = b.binge_ready or b.done
    return html.Div([
        html.Div([_name(b.name, href),
                  _done(b.show_id) if finished else _remove(b.show_id, "the binge list")],
                 className="tvc-wp-head"),
        pill,
        html.Div(" · ".join(facts), className="tvc-wp-muted tvc-wp-facts"),
        _bar(b.watched, b.aired, b.total),
    ], className="tvc-wp-card" + (" tvc-wp-card--ready" if b.binge_ready and not b.done else ""))


def new_season_card(n: NewSeason, today: date):
    """🆕 A new anime season: 🍿 Binge it, or ✕ Skip?"""
    href = f"https://www.themoviedb.org/tv/{n.tmdb_id}" if n.tmdb_id else None
    if n.started > today:
        started = f"starts {_fmt(n.started, today)} · {_in(n.started, today)}"
    elif n.aired < n.total:
        started = f"airing since {_fmt(n.started, today)}"
    else:
        started = f"started {_fmt(n.started, today)}"
    return html.Div([
        html.Div([_name(n.name, href)], className="tvc-wp-head"),
        html.Div(f"Season {n.season} {started} · {n.aired}/{n.total} aired",
                 className="tvc-wp-muted tvc-wp-facts"),
        html.Div([
            html.Button("🍿 Binge it", id={"type": PICK_TYPE, "key": f"{n.key}|yes"}, n_clicks=0,
                        className="tvc-wp-pick",
                        title="Stack it up: you'll get “ready for binge!” once every episode is out"),
            html.Button("✕ Skip", id={"type": PICK_TYPE, "key": f"{n.key}|no"}, n_clicks=0,
                        className="tvc-wp-skip", title="Not binging this season: don't ask again"),
        ], className="tvc-wp-actions"),
    ], className="tvc-wp-card tvc-wp-card--new")


def movie_card(m: MovieStatus):
    href = f"https://www.themoviedb.org/movie/{m.tmdb_id}" if m.tmdb_id else None
    facts = [duration_text(m.minutes)] if m.minutes else []
    return html.Div([
        html.Div([_name(m.name, href), _remove(m.show_id, "the need-to-watch list")], className="tvc-wp-head"),
        _pill(("✅ " if m.watched else "") + m.text, m.tone),
        html.Div(" · ".join(facts), className="tvc-wp-muted tvc-wp-facts") if facts else None,
    ], className="tvc-wp-card")


def catch_up_card(c: CatchUp, today: date):
    href = f"https://www.themoviedb.org/tv/{c.tmdb_id}" if c.tmdb_id else None
    per = c.per_week(today)
    return html.Div([
        html.Div([_name(c.name, href)], className="tvc-wp-head"),
        _pill(f"Season {c.new_season} starts {_fmt(c.premiere, today)} · {_in(c.premiere, today)}", "info"),
        html.Div(f"{c.behind} episode{'s' if c.behind != 1 else ''} of season {c.new_season - 1} "
                 f"to catch up ({duration_text(c.minutes)}) · about {per} a week",
                 className="tvc-wp-muted tvc-wp-facts"),
    ], className="tvc-wp-card")


def _section(title: str, count: int, children, hint: str | None = None):
    head = html.Div([html.Span(title), html.Span(str(count), className="tvc-wp-n")] if count else title,
                    className="tvc-wp-section")
    body = children if children else [html.Div(hint, className="tvc-wp-empty")] if hint else []
    return html.Div([head, *body])


def planner_body(binges: list[BingeStatus], movies: list[MovieStatus], catchups: list[CatchUp],
                 missing: list[dict], today: date, new_seasons=()):
    # Ready first, then by finale; done last. Movies: still-to-watch first.
    binges = sorted(binges, key=lambda b: (b.done, not b.binge_ready, not b.ready,
                                           b.finale or b.premiere or date.max))
    movies = sorted(movies, key=lambda m: (m.watched, {"good": 0, "info": 1, "wait": 2}.get(m.tone, 3), m.name))
    gone = [html.Div([html.Span(f"{r.get('Name') or r.get('Show ID')} (no longer in your list)",
                                className="tvc-wp-muted"),
                      _remove(str(r.get("Show ID")), "the planner")], className="tvc-wp-head tvc-wp-card")
            for r in missing]
    # Starting soon first (soonest first), then airing ones (newest first).
    upcoming = sorted((n for n in new_seasons if n.started > today), key=lambda n: n.started)
    airing = sorted((n for n in new_seasons if n.started <= today), key=lambda n: n.started, reverse=True)
    parts = [_section("🆕 New anime seasons · binge it?", len(new_seasons),
                      [new_season_card(n, today) for n in upcoming + airing],
                      "Anime seasons on your calendar that are airing or about to start show up "
                      "here: 🍿 Binge it or ✕ Skip."),
             ]
    parts += [
        _section("📦 Stacking to binge", len(binges), [binge_card(b, today) for b in binges],
                 "Pick a show above to stack it up. It shows when the season has finished airing "
                 "and how long the binge takes."),
        _section("🎬 Need to watch", len(movies), [movie_card(m) for m in movies],
                 "Pick a movie above. It shows whether it's streaming, out on digital, or still "
                 "in cinemas."),
    ]
    if catchups:
        parts.append(_section("⏰ Catch up before it returns", len(catchups),
                              [catch_up_card(c, today) for c in sorted(catchups, key=lambda c: c.premiere)]))
    if gone:
        parts.append(html.Div(gone))
    return parts


WATCH_PANELS_CSS = """
/* 🔔 Updates + 🍿 Watch Planner (ui/watch_panels.py) */
/* The sidebar is a fixed-height flex column: never squash a card (closed ones
   were cut to half a title when open cards overflowed) - scroll instead. */
#left-panel > .card { flex-shrink: 0; }
.tvc-upd-count { display: inline-block; min-width: 18px; height: 18px; margin-left: 6px; padding: 0 5px;
  border-radius: 999px; background: #e5484d; color: #fff; font-size: 11px; font-weight: 700;
  line-height: 18px; text-align: center; vertical-align: 1px; }
.tvc-upd-day { margin: 10px 2px 4px; font-size: 10.5px; font-weight: 700; letter-spacing: .5px;
  text-transform: uppercase; color: var(--tvc-text-3); }
.tvc-upd-day:first-child { margin-top: 0; }
.tvc-upd-row { display: flex; gap: 8px; align-items: flex-start; padding: 7px 8px; margin-bottom: 5px;
  border-radius: 9px; background: var(--tvc-surface-2); border: 1px solid var(--tvc-border); }
.tvc-upd-row--new { border-color: var(--tvc-accent); box-shadow: inset 3px 0 0 var(--tvc-accent); }
/* 🎁 a free offer that's over: still listed, clearly not claimable any more */
.tvc-upd-row--ended { opacity: .55; }
.tvc-upd-row--ended .tvc-upd-art { filter: grayscale(1); }
.tvc-upd-icon { font-size: 15px; line-height: 20px; }
.tvc-upd-art-link { flex: none; line-height: 0; }
.tvc-upd-art { width: 112px; height: 44px; object-fit: cover; border-radius: 6px; flex: none;
  box-shadow: 0 1px 4px rgba(0,0,0,.18); }
.tvc-upd-main { min-width: 0; flex: 1; }
.tvc-upd-top { display: flex; align-items: center; gap: 6px; }
.tvc-upd-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--tvc-accent); flex: none; }
.tvc-upd-line { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; margin-top: 3px; }
.tvc-wp-name { font-size: 13px; font-weight: 700; color: var(--tvc-text) !important; text-decoration: none;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
a.tvc-wp-name:hover { color: var(--tvc-accent) !important; }
.tvc-wp-muted { font-size: 11.5px; color: var(--tvc-text-2); }
.tvc-wp-pill { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 11px;
  font-weight: 700; color: #fff; white-space: nowrap; max-width: 100%; overflow: hidden; text-overflow: ellipsis; }
.tvc-wp-pill--good { background: #16A34A; } .tvc-wp-pill--bad { background: #DC2626; }
.tvc-wp-pill--warn, .tvc-wp-pill--wait { background: #D97706; } .tvc-wp-pill--info { background: #2563EB; }
.tvc-wp-pill--sale { background: #7C3AED; } .tvc-wp-pill--muted { background: #64748B; }
.tvc-wp-pill--done { background: var(--tvc-surface-3); color: var(--tvc-text-2); }
.tvc-wp-section { display: flex; align-items: center; gap: 6px; margin: 12px 2px 6px; font-size: 12px;
  font-weight: 800; color: var(--tvc-text); }
.tvc-wp-section:first-child { margin-top: 2px; }
.tvc-wp-n { padding: 0 6px; border-radius: 999px; background: var(--tvc-surface-3); color: var(--tvc-text-2);
  font-size: 10.5px; line-height: 16px; }
.tvc-wp-card { padding: 8px 9px; margin-bottom: 6px; border-radius: 10px; background: var(--tvc-surface-2);
  border: 1px solid var(--tvc-border); display: flex; flex-direction: column; gap: 4px; }
.tvc-wp-head { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.tvc-wp-x { flex: none; width: 20px; height: 20px; border: none; border-radius: 50%; padding: 0;
  background: transparent; color: var(--tvc-text-3); font-size: 11px; cursor: pointer; line-height: 20px; }
.tvc-wp-x:hover { background: #e5484d; color: #fff; }
.tvc-wp-actions { display: flex; gap: 6px; margin-top: 2px; }
.tvc-wp-pick, .tvc-wp-skip { flex: none; border-radius: 7px; padding: 3px 10px; font-size: 12px; font-weight: 700;
  line-height: 1.4; cursor: pointer; transition: background .15s, color .15s, filter .15s; }
.tvc-wp-pick { border: none; background: var(--tvc-accent); color: #fff; }
.tvc-wp-pick:hover { filter: brightness(1.1); }
.tvc-wp-skip { border: 1px solid var(--tvc-border); background: var(--tvc-surface); color: var(--tvc-text-2); }
.tvc-wp-skip:hover { background: #e5484d; border-color: #e5484d; color: #fff; }
.tvc-wp-card--new { border-style: dashed; border-color: var(--tvc-accent); }
.tvc-wp-card--ready { border-color: #10B981; box-shadow: inset 3px 0 0 #10B981; }
.tvc-wp-done { flex: none; border: none; border-radius: 7px; padding: 2px 8px; font-size: 11px; font-weight: 700;
  background: #10B981; color: #fff; cursor: pointer; }
.tvc-wp-done:hover { filter: brightness(1.08); }
.tvc-wp-facts { line-height: 1.35; }
.tvc-wp-bar { position: relative; height: 5px; border-radius: 3px; overflow: hidden; background: var(--tvc-surface-3); }
.tvc-wp-bar > div { position: absolute; left: 0; top: 0; height: 100%; border-radius: 3px; }
.tvc-wp-bar-aired { background: var(--tvc-border-strong); }
.tvc-wp-bar-seen { background: #16A34A; }
.tvc-wp-empty-title { font-size: 13px; font-weight: 700; color: var(--tvc-text); margin-bottom: 4px; }
.tvc-wp-empty { font-size: 11.5px; color: var(--tvc-text-3); line-height: 1.4; padding: 2px 2px 6px; }
.tvc-plan-add { margin-bottom: 4px; font-size: 13px; }
"""
