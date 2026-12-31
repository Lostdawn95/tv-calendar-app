"""The toolbar over the calendar: what each button is, at a glance.

Each button is an icon with a short label under it ("Anime", "Film & TV",
"Games"…), in groups split by a thin line:

* **Calendar** · **Edit**: your calendar;
* **Anime** · **Film & TV** · **Games** · **Trailers**: discover what's coming;
* **Up next** · **Stats** · **Library**: what you watch;
* **Health**: the app's diagnostics.

Resting on a button shows what it opens. When the window is too narrow for
the labels (under ``WIDE_MIN_PX``), the buttons shrink to icons and the label
moves into that hover tip. On a phone, ``ui/mobile.py`` lays them out in its
own row (it keeps every button id).

The buttons stay direct children of ``#right-panel`` with their old ids, so
callbacks, the page flip (``ui/page_flip.py``) and the phone layout keep
working unchanged.
"""
from __future__ import annotations

from typing import Final, NamedTuple

from dash import html

from .. import branding


class Tool(NamedTuple):
    id: str
    icon: str            # an emoji, or "youtube" for the YouTube mark
    label: str
    tip: str
    group: str


TOOLS: Final[tuple[Tool, ...]] = (
    Tool("collapse-right-header-btn", "🗓️", "Calendar", "Back to the calendar (closes any open window)", "home"),
    Tool("edit-excel-btn", "✏️", "Edit", "Edit a show or film on your calendar: dates, link, day shift", "home"),
    Tool("open-mal-btn", "🌸", "Anime", "Anime Radar and the season chart", "discover"),
    Tool("open-screen-radar-btn", "🎬", "Film & TV", "Movie & TV Radar: awaited films, returning shows, headlines",
         "discover"),
    Tool("open-igdb-btn", "🕹️", "Games", "Upcoming games: most wishlisted, most anticipated, all upcoming",
         "discover"),
    Tool("open-youtube-trailers-btn", "youtube", "Trailers", "The newest trailers and teasers (IGN on YouTube)",
         "discover"),
    Tool("open-upnext-btn", "⏭️", "Up next", "Up Next and activity: your backlog, watch heatmap, genres", "you"),
    Tool("open-stats-btn", "📊", "Stats", "Your stats", "you"),
    Tool("open-library-btn", "📚", "Library", "Your library: search and filter everything you've added", "you"),
    Tool("open-diagnostics-btn", "🩺", "Health", "Diagnostics: service health, cache, status", "tools"),
)

#: Group accent colours (hover ring + label).
GROUP_COLOURS: Final[dict[str, str]] = {
    "home": "#64748B", "discover": "#8B5CF6", "you": "#0EA5E9", "tools": "#F59E0B",
}

WIDE_MIN_PX: Final[int] = 1520      # window width that fits the labels beside Today / Find (right panel = 78 %)
_START = 10


def _layout(width: int, gap: int, group_gap: int) -> tuple[dict[str, int], list[int], int]:
    """Left offsets for each button and each group line, and where the row ends."""
    x, lefts, seps = _START, {}, []
    prev = None
    for t in TOOLS:
        if prev is not None:
            if t.group != prev:
                seps.append(x + (group_gap - 1) // 2)
                x += group_gap
            else:
                x += gap
        lefts[t.id] = x
        x += width
        prev = t.group
    return lefts, seps, x


WIDE = _layout(58, 4, 15)
COMPACT = _layout(34, 4, 13)


def _icon(t: Tool):
    if t.icon == "youtube":
        return html.Img(src=branding.YOUTUBE, alt="", className="tvc-tb-img")
    return t.icon


def buttons() -> list:
    """The toolbar's buttons and group lines, for ``#right-panel``."""
    out: list = []
    for t in TOOLS:
        out.append(html.Button(
            [html.Span(_icon(t), className="tvc-tb-ico"), html.Span(t.label, className="tvc-tb-lbl")],
            id=t.id, n_clicks=0, className=f"tvc-tb tvc-tb--{t.group}",
            **{"aria-label": f"{t.label}: {t.tip}", "data-tip": t.tip, "data-label": t.label},
        ))
    out.extend(html.Div(id=f"tvc-tb-sep-{i}", className="tvc-tb-sep") for i in range(len(WIDE[1])))
    return out


def _positions(layout) -> str:
    lefts, seps, end = layout
    rules = [f"  #{bid} {{ left: {x}px; }}" for bid, x in lefts.items()]
    rules += [f"  #tvc-tb-sep-{i} {{ left: {x}px; }}" for i, x in enumerate(seps)]
    rules.append(f"  .tvc-cs {{ left: {end + 16}px !important; }}")
    return "\n".join(rules)


def _group_rules() -> str:
    return "\n".join(
        f"  .tvc-tb--{g} {{ --tvc-tb-tone: {c}; }}" for g, c in GROUP_COLOURS.items())


TOOLBAR_CSS: Final[str] = """
/* ======================================================================
   🧭 TOOLBAR (ui/toolbar.py): icon + label buttons in groups
   ====================================================================== */
@media (min-width: 821px) {
__GROUPS__
  #right-panel > button.tvc-tb[id$="-btn"] {
    position: absolute; top: 3px; z-index: 9999;
    width: 58px !important; height: 42px !important; padding: 3px 2px 2px !important;
    display: inline-flex !important; flex-direction: column; align-items: center; justify-content: center; gap: 2px;
    background: var(--tvc-surface) !important; border: 1px solid var(--tvc-border) !important;
    border-radius: 12px !important; color: var(--tvc-text) !important;
    box-shadow: 0 1px 2px rgba(15,23,42,.06), 0 3px 10px rgba(15,23,42,.07) !important;
    transition: border-color .15s ease, transform .15s ease, box-shadow .15s ease, background .15s ease !important;
  }
  #right-panel > button.tvc-tb[id$="-btn"]:hover {
    border-color: var(--tvc-tb-tone) !important; transform: translateY(-1px);
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--tvc-tb-tone) 18%, transparent),
                0 6px 16px rgba(15,23,42,.12) !important;
  }
  #right-panel > button.tvc-tb[id$="-btn"]:active { transform: translateY(0); }
  .tvc-tb-ico { display: flex; align-items: center; justify-content: center; height: 19px;
    font-size: 17px; line-height: 1; }
  .tvc-tb-img { width: 20px; height: 20px; display: block; }
  .tvc-tb-lbl { font-size: 10.5px; font-weight: 650; line-height: 1.1; letter-spacing: .1px; white-space: nowrap;
    color: var(--tvc-text-2); }
  .tvc-tb:hover .tvc-tb-lbl { color: var(--tvc-tb-tone); }
  .tvc-tb-sep { position: absolute; top: 12px; width: 1px; height: 24px; z-index: 9999;
    background: var(--tvc-border-strong, var(--tvc-border)); border-radius: 1px; }

  /* what it opens: a tip under the button */
  .tvc-tb::after {
    content: attr(data-tip); position: absolute; top: calc(100% + 8px); left: 0; z-index: 10001;
    width: max-content; max-width: 260px; padding: 6px 10px; border-radius: 8px;
    font-size: 12px; font-weight: 550; line-height: 1.35; text-align: left; white-space: normal;
    color: #F9FAFB; background: #111827; box-shadow: 0 8px 22px rgba(15,23,42,.28);
    opacity: 0; transform: translateY(-3px); pointer-events: none;
    transition: opacity .12s ease, transform .12s ease; transition-delay: 0s;
  }
  .tvc-tb:hover::after { opacity: 1; transform: none; transition-delay: .35s; }
  /* clicked: the window opens, the tip gets out of the way */
  .tvc-tb:active::after, .tvc-tb:focus:not(:focus-visible)::after { opacity: 0; transition-delay: 0s; }

__WIDE__
}
/* Not enough room for the labels: icons only, the label leads the tip */
@media (min-width: 821px) and (max-width: __WIDE_MAX__px) {
  #right-panel > button.tvc-tb[id$="-btn"] { width: 34px !important; height: 34px !important;
    padding: 0 !important; gap: 0; }
  .tvc-tb-lbl { display: none; }
  .tvc-tb-ico { font-size: 16px; }
  .tvc-tb-img { width: 19px; height: 19px; }
  .tvc-tb-sep { top: 11px; height: 20px; }
  .tvc-tb::after { content: attr(data-label) " \\2014  " attr(data-tip); }
__COMPACT__
}
@media (max-width: 820px) {
  .tvc-tb-lbl, .tvc-tb-sep { display: none !important; }
  .tvc-tb::after { display: none; }
  .tvc-tb-img { width: 18px; height: 18px; }
}
""".replace("__GROUPS__", _group_rules()).replace("__WIDE__", _positions(WIDE)) \
   .replace("__COMPACT__", _positions(COMPACT)).replace("__WIDE_MAX__", str(WIDE_MIN_PX - 1))
