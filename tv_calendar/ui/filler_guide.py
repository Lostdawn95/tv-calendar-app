"""🍥 Filler Guide sidebar widget: an anime's episodes as a colour matrix.

One square per episode, 25 to a row, the row's first episode number at its
left. Colour = what the episode is (canon / anime canon / mixed / filler /
not listed yet / not aired). Episodes you've watched are faded, and the next
one gets a ring, so what's left, and how much of it is filler, reads at a
glance. Hover a square for its number, season/episode, title and air date.
"""
from __future__ import annotations

from datetime import date

from dash import html

from ..api.animefillerlist import page_url
from ..domain import filler as fg

CARD_ID = "filler-guide"
TOGGLE_ID = "toggle-filler"
COLLAPSE_ID = "collapse-filler"
SHOW_ID = "filler-show"
BODY_ID = "filler-body"

_LEGEND = (fg.CANON, fg.ANIME_CANON, fg.MIXED, fg.FILLER, fg.UNKNOWN, fg.UPCOMING)


def _muted(text, **kw):
    return html.Div(text, className="tvc-fg-muted", **kw)


def _cell(cell: fg.Cell, next_number: int | None) -> html.Div:
    cls = f"tvc-fg-c tvc-fg-{cell.kind}"
    if cell.seen:
        cls += " tvc-fg-seen"
    if cell.number == next_number:
        cls += " tvc-fg-next"
    return html.Div(className=cls, title=cell.tooltip)


def matrix(guide: fg.FillerGuide) -> html.Div:
    nxt = next((c.number for c in guide.cells if c.number > guide.at), None)
    rows = []
    for row in fg.rows(guide.cells):
        rows.append(html.Div(str(row[0].number), className="tvc-fg-rowno"))
        rows.extend(_cell(c, nxt) for c in row)
    return html.Div(rows, className="tvc-fg-grid")


def legend(guide: fg.FillerGuide) -> html.Div:
    items = []
    for kind in _LEGEND:
        n = guide.counts.get(kind, 0)
        if not n and kind in (fg.UNKNOWN, fg.UPCOMING, fg.ANIME_CANON, fg.MIXED):
            continue
        items.append(html.Span([html.Span(className=f"tvc-fg-c tvc-fg-{kind}"),
                                f"{fg.KIND_LABELS[kind]} {n}"], className="tvc-fg-key"))
    if guide.at:
        items.append(html.Span([html.Span(className="tvc-fg-c tvc-fg-canon tvc-fg-seen"), "Watched"],
                               className="tvc-fg-key"))
    return html.Div(items, className="tvc-fg-legend")


def _when(day: date | None, today: date) -> str:
    if day is None:
        return ""
    if day <= today:
        return f"aired {day:%b %d, %Y}".replace(" 0", " ")
    return f"{day:%a, %b %d}".replace(" 0", " ")


def _place(guide: fg.FillerGuide, today: date) -> list:
    out = []
    story = guide.next_story
    upcoming = next((c for c in guide.cells if c.number > guide.at and c.kind == fg.UPCOMING), None)
    if guide.show_id.startswith("afl:"):
        n = len([c for c in guide.cells if c.kind != fg.UPCOMING])
        out.append(html.B(f"{n} episodes aired"))
        out.append(" · not on your calendar, so your progress isn't tracked")
        return out
    if guide.at:
        out.append(html.B(f"You're at episode {guide.at}"))
    else:
        out.append(html.B("Not started"))
    if story is not None:
        where = f" (S{story.season}E{story.episode})" if story.season is not None else ""
        out.append(f" · next story episode {story.number}{where}")
    elif upcoming is not None:
        out.append(f" · caught up; episode {upcoming.number} airs {_when(upcoming.aired, today)}")
    elif guide.at and guide.at >= len(guide.cells):
        out.append(" · all caught up")
    return out


def _skip_line(guide: fg.FillerGuide) -> html.Div:
    ahead = guide.filler_ahead
    if ahead:
        return html.Div([
            html.Span("⏭ Skip ", className="tvc-fg-skip-label"),
            html.Span(fg.ranges(ahead), className="tvc-fg-skip-list"),
            html.Span(f" · {len(ahead)} filler ahead, saves {fg.duration_text(guide.minutes_saved)}",
                      className="tvc-fg-muted-inline"),
        ], className="tvc-fg-skip")
    if guide.listed and any(c.number > guide.at for c in guide.cells):
        return html.Div("✨ No filler between you and the latest episode.", className="tvc-fg-skip tvc-fg-skip--clear")
    return html.Div()


def guide_view(guide: fg.FillerGuide, today: date) -> html.Div:
    all_filler = [c.number for c in guide.cells if c.kind == fg.FILLER]
    mixed = [c.number for c in guide.cells if c.kind == fg.MIXED]
    parts = [
        html.Div([
            html.Span(guide.name, className="tvc-fg-title"),
            html.A("animefillerlist ↗", href=page_url(guide.slug), target="_blank",
                   rel="noopener noreferrer", className="tvc-fg-src"),
        ], className="tvc-fg-head"),
        html.Div(_place(guide, today), className="tvc-fg-place"),
        _skip_line(guide),
        matrix(guide),
        legend(guide),
    ]
    details = []
    if all_filler:
        details.append(html.Div([html.B("All filler: "), fg.ranges(all_filler)]))
    if mixed:
        details.append(html.Div([html.B("Mixed: "), fg.ranges(mixed)]))
    if guide.counts.get(fg.UNKNOWN):
        details.append(_muted("Grey squares have aired but aren't on the filler list yet. New "
                              "episodes usually get listed within a few weeks."))
    if details:
        parts.append(html.Div(details, className="tvc-fg-details"))
    return html.Div(parts)


def body(guide: fg.FillerGuide | None, today: date, uncovered: list[str],
         message: str | None = None) -> html.Div:
    parts = []
    if message:
        parts.append(_muted(message, style={"padding": "6px 0"}))
    if guide is not None:
        parts.append(guide_view(guide, today))
    if uncovered:
        parts.append(html.Div("Not on animefillerlist.com (usually means no filler): "
                              + ", ".join(sorted(uncovered, key=str.lower)),
                              className="tvc-fg-muted tvc-fg-uncovered"))
    return html.Div(parts)


def option_label(name: str, summary: str) -> str:
    return f"🍥 {name} · {summary}"


FILLER_GUIDE_CSS = """
/* 🍥 Filler Guide (ui/filler_guide.py) */
.tvc-fg-head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; margin: 8px 0 2px; }
.tvc-fg-title { font-weight: 700; font-size: 14px; color: var(--tvc-text); }
.tvc-fg-src { font-size: 11px; color: var(--tvc-text-3); text-decoration: none; white-space: nowrap; }
.tvc-fg-src:hover { color: var(--tvc-accent); }
.tvc-fg-place { font-size: 12px; color: var(--tvc-text-2); margin-bottom: 4px; }
.tvc-fg-skip { font-size: 12px; padding: 5px 8px; border-radius: 8px; margin: 4px 0 8px;
  background: color-mix(in srgb, #ef4444 12%, transparent); color: var(--tvc-text); }
.tvc-fg-skip--clear { background: color-mix(in srgb, #22c55e 12%, transparent); }
.tvc-fg-skip-label { font-weight: 700; color: #ef4444; }
.tvc-fg-skip-list { font-weight: 700; }
.tvc-fg-muted-inline { color: var(--tvc-text-3); }
.tvc-fg-grid { display: grid; grid-template-columns: 30px repeat(25, minmax(0, 1fr)); gap: 2px;
  align-items: center; margin: 2px 0 6px; }
.tvc-fg-rowno { font-size: 9px; color: var(--tvc-text-3); text-align: right; padding-right: 4px;
  font-variant-numeric: tabular-nums; line-height: 1; }
.tvc-fg-c { display: block; aspect-ratio: 1; min-height: 8px; border-radius: 2px; cursor: default;
  transition: transform .08s ease; }
.tvc-fg-grid .tvc-fg-c:hover { transform: scale(1.6); position: relative; z-index: 2;
  box-shadow: 0 0 0 1px var(--tvc-surface); }
.tvc-fg-canon { background: #22c55e; }
.tvc-fg-anime { background: #14b8a6; }
.tvc-fg-mixed { background: #f59e0b; }
.tvc-fg-filler { background: #ef4444; }
.tvc-fg-unknown { background: #94a3b8; opacity: .55; }
.tvc-fg-upcoming { background: transparent; box-shadow: inset 0 0 0 1px var(--tvc-border-strong); }
.tvc-fg-seen { opacity: .5; }
.tvc-fg-unknown.tvc-fg-seen { opacity: .3; }
.tvc-fg-next { box-shadow: 0 0 0 2px var(--tvc-surface), 0 0 0 3.5px var(--tvc-accent); position: relative; z-index: 1; }
.tvc-fg-legend { display: flex; flex-wrap: wrap; gap: 4px 10px; font-size: 11px; color: var(--tvc-text-2); margin-bottom: 6px; }
.tvc-fg-key { display: inline-flex; align-items: center; gap: 4px; }
.tvc-fg-key .tvc-fg-c { width: 10px; height: 10px; min-height: 0; }
.tvc-fg-details { font-size: 11px; color: var(--tvc-text-2); display: grid; gap: 3px;
  border-top: 1px solid var(--tvc-border); padding-top: 6px; }
.tvc-fg-muted { font-size: 11px; color: var(--tvc-text-3); }
.tvc-fg-uncovered { margin-top: 8px; }
"""
