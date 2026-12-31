from __future__ import annotations

"""Episode rating graph — one continuous line across the whole series.

``api/imdb_ratings.py`` already fetches a rating for every episode; this is
what draws them. Modelled on SeriesGraph's per-show rating charts: a single
line running through every episode in air order (not reset per season), with
season boundaries marked as dividers rather than as separate blocks, so the
overall shape of a series — the strong first season, the mid-run slump, the
finale climb — reads as one continuous silhouette instead of disconnected
per-season fragments.

Rendered as a hand-built SVG embedded as a data-URI image, the same technique
`branding.py` uses for icons — no charting library, no extra page weight
beyond the SVG markup itself, and it degrades to nothing (never a broken
image) if a show has no ratings at all.

Pure rendering — no I/O. Callers pass episodes that already carry ratings.
"""

from typing import Any, Iterable
from urllib.parse import quote

from dash import html

from ..api.imdb_ratings import best_rating
from ..domain.watchtime import split_hm

# Rating bands. IMDb episode scores cluster hard between 6 and 9, so the scale
# is anchored there rather than 0-10 — a full-range axis would flatten every
# show into an identical line.
SCALE_MIN = 5.0
SCALE_MAX = 10.0

GREAT = "#2ecc71"     # >= 8.5
GOOD = "#7bc96f"      # >= 7.5
FAIR = "#f0c419"      # >= 6.5
WEAK = "#e8834a"      # >= 5.5
POOR = "#e74c3c"      # below
MISSING = "#3a3d4d"   # no rating at all

# --- graph geometry ---------------------------------------------------------
CHART_HEIGHT = 130          # plot area, excluding the season-label strip
LABEL_STRIP = 20
TOP_PAD = 14                # room for the peak-episode callout
SIDE_PAD = 10
MAX_TOTAL_WIDTH = 900        # target width for a normal-length show
MIN_POINT_GAP = 2.2          # legibility floor — wins over MAX_TOTAL_WIDTH for
                             # a very long-running show, which is why the
                             # graph sits in a horizontally scrollable
                             # container rather than being force-squeezed
MAX_POINT_GAP = 15           # never larger than this for a short season


def band_colour(rating: float | None) -> str:
    if rating is None:
        return MISSING
    if rating >= 8.5:
        return GREAT
    if rating >= 7.5:
        return GOOD
    if rating >= 6.5:
        return FAIR
    if rating >= 5.5:
        return WEAK
    return POOR


def _y(rating: float) -> float:
    """Rating -> plot-area y-coordinate, inverted (SVG y grows downward)."""
    clamped = max(SCALE_MIN, min(SCALE_MAX, rating))
    fraction = (clamped - SCALE_MIN) / (SCALE_MAX - SCALE_MIN)
    return TOP_PAD + (1 - fraction) * (CHART_HEIGHT - TOP_PAD)


def group_by_season(episodes: Iterable[dict]) -> dict[int, list[dict]]:
    """Bucket episodes by season, each sorted by episode number."""
    seasons: dict[int, list[dict]] = {}
    for episode in episodes:
        try:
            season = int(episode.get("Season", 0) or 0)
        except (TypeError, ValueError):
            season = 0
        seasons.setdefault(season, []).append(episode)

    for bucket in seasons.values():
        bucket.sort(key=lambda e: (e.get("Episode") or 0))
    return dict(sorted(seasons.items()))


def season_average(episodes: Iterable[dict]) -> float | None:
    scores = [r for r in (best_rating(e) for e in episodes) if r is not None]
    return round(sum(scores) / len(scores), 2) if scores else None


def _escape(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))


def _svg_line_graph(episodes: list[dict], is_dark: bool, background: str = "") -> tuple[str, float, float]:
    """Build the SVG markup. Returns ``(svg_string, width, height)``.

    ``background`` paints a full-size rect as the very first element when
    given. Needed once the graph moved from an <img> (which any browser
    strips interactivity out of) to an <iframe> (a genuinely separate
    document) — an iframe's own default canvas is opaque white regardless of
    the page around it, which would show through a transparent SVG as a
    jarring white box on a dark card. Matching it to the card background
    makes the two blend seamlessly instead.
    """
    n = len(episodes)
    gap = max(MIN_POINT_GAP, min(MAX_POINT_GAP, MAX_TOTAL_WIDTH / max(n - 1, 1)))
    width = SIDE_PAD * 2 + gap * max(n - 1, 0)
    height = CHART_HEIGHT + LABEL_STRIP

    grid_colour = "#2a2c3d" if is_dark else "#e4e6ec"
    baseline_colour = "#3a3d4d" if is_dark else "#d0d3da"
    divider_colour = "#4a4d63" if is_dark else "#c4c7d0"
    label_colour = "#8a8f9c" if is_dark else "#888"

    points: list[tuple[float, float, float | None, dict]] = []
    for i, ep in enumerate(episodes):
        x = SIDE_PAD + i * gap
        rating = best_rating(ep)
        y = _y(rating) if rating is not None else CHART_HEIGHT - 2
        points.append((x, y, rating, ep))

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}">',
        '<defs>',
        '<linearGradient id="fill" x1="0" y1="0" x2="0" y2="1">',
        f'<stop offset="0%" stop-color="{GREAT}" stop-opacity="0.22"/>',
        f'<stop offset="100%" stop-color="{GREAT}" stop-opacity="0"/>',
        '</linearGradient>',
        '</defs>',
    ]
    if background:
        parts.append(f'<rect x="0" y="0" width="{width:.0f}" height="{height:.0f}" fill="{background}"/>')

    # Horizontal gridlines at each full point (5, 6, 7, 8, 9, 10).
    for mark in range(int(SCALE_MIN), int(SCALE_MAX) + 1):
        gy = _y(mark)
        parts.append(f'<line x1="{SIDE_PAD}" y1="{gy:.1f}" x2="{width - SIDE_PAD:.1f}" '
                     f'y2="{gy:.1f}" stroke="{grid_colour}" stroke-width="0.5"/>')

    # Season dividers, drawn at the boundary between two seasons' points.
    last_season = None
    for i, (x, _, _, ep) in enumerate(points):
        season = ep.get("Season", 0)
        if last_season is not None and season != last_season:
            divider_x = (x + points[i - 1][0]) / 2
            parts.append(f'<line x1="{divider_x:.1f}" y1="{TOP_PAD - 6}" '
                         f'x2="{divider_x:.1f}" y2="{CHART_HEIGHT}" '
                         f'stroke="{divider_colour}" stroke-width="1" '
                         f'stroke-dasharray="2,2"/>')
        last_season = season

    # Season number labels, centred under each season's span of points.
    season_spans: dict[Any, list[float]] = {}
    for x, _, _, ep in points:
        season_spans.setdefault(ep.get("Season", 0), []).append(x)
    for season, xs in season_spans.items():
        centre = sum(xs) / len(xs)
        parts.append(
            f'<text x="{centre:.1f}" y="{CHART_HEIGHT + 14}" font-family="Helvetica,Arial,sans-serif" '
            f'font-size="9" fill="{label_colour}" text-anchor="middle">S{season}</text>')

    # Baseline.
    parts.append(f'<line x1="{SIDE_PAD}" y1="{CHART_HEIGHT}" x2="{width - SIDE_PAD:.1f}" '
                 f'y2="{CHART_HEIGHT}" stroke="{baseline_colour}" stroke-width="1"/>')

    # The line + fill, built from contiguous runs of *rated* episodes only —
    # a gap in the data breaks the line rather than faking an interpolation
    # across an episode with no score.
    run: list[tuple[float, float]] = []

    def flush_run():
        if len(run) < 2:
            return
        path_d = f'M {run[0][0]:.1f} {run[0][1]:.1f} ' + \
                 " ".join(f'L {x:.1f} {y:.1f}' for x, y in run[1:])
        fill_d = (path_d + f' L {run[-1][0]:.1f} {CHART_HEIGHT} '
                  f'L {run[0][0]:.1f} {CHART_HEIGHT} Z')
        parts.append(f'<path d="{fill_d}" fill="url(#fill)"/>')
        parts.append(f'<path d="{path_d}" fill="none" stroke="{GOOD}" '
                     f'stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>')

    for x, y, rating, _ in points:
        if rating is None:
            flush_run()
            run = []
        else:
            run.append((x, y))
    flush_run()

    # Points on top of the line, coloured and sized by band — a higher score
    # is a bigger, brighter dot, echoing SeriesGraph's "bold the good ones".
    #
    # The VISIBLE dot is deliberately small (down to ~3px radius for a good
    # rating) so it reads as a clean point, not a blob, on a dense graph. But
    # a 3px target is nearly impossible to hover precisely, which is exactly
    # what made the tooltips feel broken even after the iframe fix made them
    # technically reachable. Each point therefore gets a SECOND, invisible
    # circle sized to roughly half the point-to-point gap — generous, but not
    # so large it swallows a neighbour's hit area on a dense graph — carrying
    # the tooltip instead of the visible dot. `pointer-events="all"` is
    # required here: SVG's default hit-testing (`visiblePainted`) ignores a
    # fully transparent fill, so without it this invisible circle would be
    # exactly as unhoverable as nothing was there at all.
    hit_radius = max(4.0, min(gap / 2 - 0.4, 9.0))

    for x, y, rating, ep in points:
        colour = band_colour(rating)
        radius = 1.6 if rating is None else (2.0 + max(0.0, (rating - SCALE_MIN)) * 0.35)
        number = ep.get("Episode", "?")
        title = ep.get("Title") or ""
        label = f"S{ep.get('Season','?')}E{number}"
        if title:
            label += f" — {title}"
        label += f": {rating if rating is not None else 'no rating'}"
        escaped_label = _escape(label)
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" fill="{colour}" '
            f'stroke="{"#161822" if is_dark else "#fff"}" stroke-width="0.6"/>')
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{hit_radius:.1f}" fill="transparent" '
            f'pointer-events="all"><title>{escaped_label}</title></circle>')

    parts.append('</svg>')
    return "".join(parts), width, height


def _svg_data_uri(svg: str) -> str:
    return "data:image/svg+xml;utf8," + quote(svg, safe="")


def legend(is_dark: bool) -> html.Div:
    muted = "#8a8f9c" if is_dark else "#666"
    entries = [("8.5+", GREAT), ("7.5+", GOOD), ("6.5+", FAIR), ("5.5+", WEAK), ("<5.5", POOR)]
    children: list[Any] = []
    for label, colour in entries:
        children.append(html.Span([
            html.Span(style={"display": "inline-block", "width": "8px", "height": "8px",
                             "backgroundColor": colour, "borderRadius": "50%",
                             "marginRight": "3px"}),
            label,
        ], style={"fontSize": "9px", "color": muted, "marginRight": "8px"}))
    return html.Div(children, style={"marginTop": "4px"})


def build(episodes: list[dict], is_dark: bool, source: str = "") -> html.Div:
    """The whole block: one continuous rating graph for the series.

    Returns an empty ``Div`` when nothing has a rating — an all-grey chart
    tells the user nothing and just takes up room.
    """
    if not episodes:
        return html.Div()

    ordered = sorted(episodes, key=lambda e: (e.get("Season", 0) or 0, e.get("Episode", 0) or 0))
    rated = [best_rating(e) for e in ordered if best_rating(e) is not None]
    if not rated:
        return html.Div()

    muted = "#8a8f9c" if is_dark else "#666"
    background = "#1e2030" if is_dark else "#f4f5f7"

    average = round(sum(rated) / len(rated), 2)
    best_ep = max((e for e in ordered if best_rating(e) is not None),
                  key=lambda e: best_rating(e))
    worst_ep = min((e for e in ordered if best_rating(e) is not None),
                   key=lambda e: best_rating(e))

    source_label = {"dataset": "IMDb dataset", "omdb": "OMDb", "tmdb": "TMDB"}.get(source, "")

    svg, width, height = _svg_line_graph(ordered, is_dark, background=background)

    # An <img> flattens SVG to a static picture — the browser strips out all
    # interactivity, so the <title> hover tooltips on each point would never
    # actually fire. An <iframe> loads the SVG as a genuinely separate
    # document instead, which keeps native hover working. No sandbox
    # attribute: this SVG has no scripts to restrict, and sandboxing was one
    # more unverified variable in a chain that turned out to need every
    # remaining variable removed to actually work (see the hit-radius fix
    # above, which was the real cause).
    graph_frame = html.Iframe(
        src=_svg_data_uri(svg),
        style={
            "width": f"{width:.0f}px", "height": f"{height:.0f}px",
            "border": "none", "display": "block",
            "backgroundColor": "transparent", "overflow": "hidden",
        },
    )

    header = html.Div([
        html.Div([
            html.Span(f"{average}", style={"fontSize": "26px", "fontWeight": "bold",
                                           "color": band_colour(average)}),
            html.Span(f" avg · {len(ordered)} episodes", style={
                "fontSize": "12px", "color": muted, "marginLeft": "6px"}),
        ]),
        html.Span(f"via {source_label}" if source_label else "", style={
            "fontSize": "9px", "color": muted}),
    ], style={"display": "flex", "justifyContent": "space-between",
             "alignItems": "baseline", "marginBottom": "6px"})

    peaks = html.Div([
        html.Span(f"▲ Best: S{best_ep.get('Season')}E{best_ep.get('Episode')} "
                 f"({best_rating(best_ep)})", style={
                     "fontSize": "10px", "color": GREAT, "marginRight": "12px"}),
        html.Span(f"▼ Weakest: S{worst_ep.get('Season')}E{worst_ep.get('Episode')} "
                 f"({best_rating(worst_ep)})", style={"fontSize": "10px", "color": POOR}),
    ], style={"marginTop": "4px"})

    return html.Div([
        header,
        html.Div(graph_frame, style={"overflowX": "auto", "overflowY": "hidden",
                                     "paddingBottom": "2px"}),
        peaks,
        legend(is_dark),
    ], style={
        "padding": "10px",
        "borderRadius": "8px",
        "backgroundColor": background,
        "marginBottom": "12px",
    })


CANON_COLOUR = "#3fbf8f"    # distinct from the rating bands on purpose —
FILLER_COLOUR = "#e8834a"   # this is a content-type split, not a quality one


def _stat_tile(hours: int, minutes: int, caption: str, accent: str,
               is_dark: bool, emphasis: bool) -> html.Div:
    """One big number + caption, the building block of the watch-time card.

    ``emphasis`` makes the lone tile (a non-anime show, or an anime with no
    filler data) read as the headline stat rather than a half-sized fragment
    next to an empty second tile.
    """
    size = "30px" if emphasis else "22px"
    unit_size = "14px" if emphasis else "11px"
    return html.Div([
        html.Div([
            html.Span(str(hours), style={"fontSize": size, "fontWeight": "800",
                                         "color": accent, "lineHeight": "1"}),
            html.Span("h", style={"fontSize": unit_size, "fontWeight": "600",
                                  "color": accent, "marginLeft": "1px"}),
            html.Span(f" {minutes:02d}", style={"fontSize": size, "fontWeight": "800",
                                                 "color": accent, "lineHeight": "1",
                                                 "marginLeft": "3px"}),
            html.Span("m", style={"fontSize": unit_size, "fontWeight": "600",
                                  "color": accent, "marginLeft": "1px"}),
        ]),
        html.Div(caption, style={"fontSize": "10px",
                                 "color": "#8a8f9c" if is_dark else "#777",
                                 "marginTop": "2px", "fontWeight": "600",
                                 "textTransform": "uppercase", "letterSpacing": "0.3px"}),
    ], style={"flex": "1", "minWidth": "0"})


def _canon_filler_bar(watch_time, is_dark: bool) -> html.Div:
    """A thin segmented bar showing what share of the runtime is filler —
    the same information as the two tiles above, but as a shape you can
    read in half a second rather than a percentage you have to parse."""
    share = watch_time.filler_share or 0.0
    track = "#2a2c3d" if is_dark else "#e4e6ec"
    return html.Div([
        html.Div(style={"width": f"{(1 - share) * 100:.1f}%", "backgroundColor": CANON_COLOUR}),
        html.Div(style={"width": f"{share * 100:.1f}%", "backgroundColor": FILLER_COLOUR}),
    ], style={"display": "flex", "height": "5px", "borderRadius": "3px",
             "overflow": "hidden", "backgroundColor": track, "marginTop": "10px"})


def watch_time_card(watch_time, is_dark: bool, measured: bool = True) -> html.Div:
    """🕐 total runtime, and — for anime with a filler count — a second tile
    for filler time plus a canon/filler proportion bar underneath.

    Takes the structured :class:`~tv_calendar.domain.watchtime.WatchTime`
    rather than a pre-formatted string, so this can build a real two-stat
    layout instead of a single sentence.

    ``measured`` is False when the runtime is a flat per-episode guess rather
    than TMDB's own average for this specific show — same "estimated vs
    measured" honesty ``domain.stats`` already applies to the library total.
    """
    muted = "#8a8f9c" if is_dark else "#666"
    background = "#1e2030" if is_dark else "#f4f5f7"
    has_fillers = watch_time.has_filler_data and watch_time.filler_episodes

    header_children = [html.Span("🕐 WATCH TIME", style={
        "fontSize": "10px", "fontWeight": "bold", "color": muted,
        "letterSpacing": "0.4px",
    })]
    if not measured:
        header_children.append(html.Span("estimated", style={
            "fontSize": "9px", "color": muted, "backgroundColor":
            "#2a2c3d" if is_dark else "#e4e6ec", "borderRadius": "8px",
            "padding": "1px 7px",
        }))
    header = html.Div(header_children, style={
        "display": "flex", "justifyContent": "space-between",
        "alignItems": "center", "marginBottom": "8px",
    })

    total_h, total_m = split_hm(watch_time.total_minutes)
    episode_word = "episode" if watch_time.total_episodes == 1 else "episodes"
    tiles = [_stat_tile(total_h, total_m, f"Total · {watch_time.total_episodes} {episode_word}",
                        CANON_COLOUR if has_fillers else ("#eceff4" if is_dark else "#222"),
                        is_dark, emphasis=not has_fillers)]

    if has_fillers:
        filler_h, filler_m = split_hm(watch_time.filler_minutes or 0)
        pct = round((watch_time.filler_share or 0) * 100)
        filler_word = "ep" if watch_time.filler_episodes == 1 else "eps"
        tiles.append(_stat_tile(
            filler_h, filler_m, f"Filler · {watch_time.filler_episodes} {filler_word} · {pct}%",
            FILLER_COLOUR, is_dark, emphasis=False))

    body = [header, html.Div(tiles, style={"display": "flex", "gap": "18px",
                                           "alignItems": "flex-start"})]
    if has_fillers:
        body.append(_canon_filler_bar(watch_time, is_dark))

    return html.Div(body, style={
        "padding": "12px", "borderRadius": "8px", "backgroundColor": background,
        "marginBottom": "10px",
    })
