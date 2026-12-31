"""📊 Ratings window: a Series Graph style episode grid.

One coloured square per episode (seasons across, episodes down), a legend of
seven bands from "Absolute Cinema" to "Garbage", a season-average row with a
colour bar under each average, and a hover card per episode (still, rating,
name, "Season X Episode Y · N votes", overview).

Switching IMDb ⇄ TMDB and the Inverted layout (seasons down, episodes across)
happen in the browser: both sources are in the page, and the grid swaps its
rows and columns with CSS. No server round trip, so no extra callbacks.
"""
from __future__ import annotations

from typing import Final

import dash_bootstrap_components as dbc
from dash import dcc, html

from ..domain import series_graph as sg

ROOT: Final[str] = "tvc-sg"
POPUP_ID: Final[str] = "tvc-sg-pop"
#: Window id, its content div, and the per-result 📊 button type.
MODAL_ID: Final[str] = "ratings-modal"
CONTENT_ID: Final[str] = "ratings-modal-content"
SHOW_BUTTON: Final[str] = "ratings-show-button"

_SOURCES = (("imdb", "i", "IMDb"), ("tmdb", "t", "TMDB"))


def _votes(n) -> str:
    return f"{int(n):,}" if n else ""


def _score_line(block: dict, short: str) -> list:
    rating, votes = block.get("rating"), block.get("votes")
    if rating is None:
        return [html.Span("No rating yet", className="tvc-sg-muted")]
    out = [html.Span("★", className="tvc-sg-star"), html.B(f" {rating:.1f}")]
    if votes:
        out.append(html.Span(f" ({_votes(votes)})", className="tvc-sg-muted"))
    out.append(html.Span(short, className="tvc-sg-tag"))
    return out


def _hero(card: dict, scores: list) -> html.Div:
    meta = [m for m in (card.get("years"), ", ".join(card.get("genres") or [])) if m]
    if card.get("runtime"):
        meta.append(f"🛋 {card['runtime']}")
    return html.Div(className="tvc-sg-hero", style=(
        {"backgroundImage": f"url('{card['backdrop']}')"} if card.get("backdrop") else {}
    ), children=[
        html.Div(className="tvc-sg-shade"),
        html.Img(src=card["poster"], className="tvc-sg-poster", alt="") if card.get("poster")
        else html.Div(className="tvc-sg-poster tvc-sg-poster--none"),
        html.Div(className="tvc-sg-info", children=[
            html.H2(card.get("title") or "", className="tvc-sg-title"),
            html.Div(" · ".join(meta), className="tvc-sg-meta"),
            html.Div(scores, className="tvc-sg-score"),
        ]),
    ])


def _legend() -> html.Div:
    return html.Div(className="tvc-sg-legend", children=[
        html.Span([html.I(style={"background": bg}), label], className="tvc-sg-chip")
        for label, _low, bg, _fg in sg.CATEGORIES
    ])


def _controls(has_imdb: bool) -> html.Div:
    return html.Div(className="tvc-sg-controls", children=[
        html.Div(className="tvc-sg-seg", children=[
            html.Span("Public Ratings", className="tvc-sg-seg-label"),
            html.Button("IMDb", className="tvc-sg-src", disabled=not has_imdb,
                        title="IMDb ratings" if has_imdb else "No IMDb ratings for this show",
                        **{"data-sg-src": "imdb"}),
            html.Button("TMDB", className="tvc-sg-src", title="TMDB ratings",
                        **{"data-sg-src": "tmdb"}),
        ]),
        html.Button([html.Span(className="tvc-sg-knob"), "Inverted"], className="tvc-sg-invert",
                    title="Seasons down, episodes across", **{"data-sg-invert": "1"}),
    ])


def _place(row: int, col: int, extra: dict | None = None) -> dict:
    style = {"--r": str(row), "--c": str(col)}
    if extra:
        style.update(extra)
    return style


def _colour_vars(rating, letter: str) -> dict:
    cat = sg.category(rating)
    return {f"--b{letter}": cat[1], f"--f{letter}": cat[2]} if cat else {}


def _cell(ep: dict, row: int, col: int) -> html.Div:
    style = _place(row, col)
    data = {
        "data-s": str(ep["s"]), "data-e": str(ep["e"]),
        "data-name": ep.get("name") or "",
        "data-ov": (ep.get("overview") or "")[:600],
        "data-still": ep.get("still") or "",
        "data-air": ep.get("air") or "",
    }
    spans = []
    for source, letter, _label in _SOURCES:
        rating = ep.get(source)
        style.update(_colour_vars(rating, letter))
        cat = sg.category(rating)
        data[f"data-r{letter}"] = f"{rating:.1f}" if rating is not None else ""
        data[f"data-v{letter}"] = str(ep.get(f"{source}_votes") or "")
        data[f"data-b{letter}"] = cat[1] if cat else ""
        data[f"data-f{letter}"] = cat[2] if cat else ""
        spans.append(html.Span(f"{rating:.1f}" if rating is not None else "–",
                               className=f"tvc-sg-v{letter}"))
    return html.Div(spans, className="tvc-sg-cell", style=style, **data)


def _avg_cell(averages: dict, season: int, row: int, col: int) -> html.Div:
    style = _place(row, col)
    spans = []
    for source, letter, _label in _SOURCES:
        value = averages[source].get(season)
        style.update(_colour_vars(value, letter))
        spans.append(html.Span(f"{value:.1f}" if value is not None else "–",
                               className=f"tvc-sg-v{letter}"))
    return html.Div([html.Div(spans, className="tvc-sg-avg-num"), html.Div(className="tvc-sg-bar")],
                    className="tvc-sg-avg", style=style)


def grid(graph: dict) -> html.Div:
    """The episode grid: seasons across, episodes down (CSS swaps for Inverted)."""
    seasons = graph.get("seasons") or []
    by_key = {(ep["s"], ep["e"]): ep for ep in graph.get("episodes") or []}
    max_ep = max((ep["e"] for ep in graph.get("episodes") or []), default=0)
    averages = {source: sg.season_averages(graph, source) for source, _l, _x in _SOURCES}

    items = [html.Div(className="tvc-sg-corner", style=_place(1, 1))]
    for col, season in enumerate(seasons, start=2):
        items.append(html.Div(f"S{season}", className="tvc-sg-head", style=_place(1, col)))
    for e in range(1, max_ep + 1):
        items.append(html.Div(f"E{e}", className="tvc-sg-head", style=_place(e + 1, 1)))
        for col, season in enumerate(seasons, start=2):
            ep = by_key.get((season, e))
            if ep is not None:
                items.append(_cell(ep, e + 1, col))
    avg_row = max_ep + 2
    items.append(html.Div("AVG", className="tvc-sg-head tvc-sg-head--avg", style=_place(avg_row, 1)))
    for col, season in enumerate(seasons, start=2):
        items.append(_avg_cell(averages, season, avg_row, col))
    return html.Div(html.Div(items, className="tvc-sg-grid"), className="tvc-sg-scroll")


def _footnote(graph: dict, status: str) -> str:
    source = graph.get("imdb_source")
    if source == "dataset":
        return "IMDb ratings and vote counts from IMDb's daily dataset · TMDB from themoviedb.org."
    if source == "omdb":
        if status == "building":
            return ("IMDb ratings via OMDb. IMDb vote counts are on their way: the IMDb "
                    "index is being built in the background (a few minutes, once).")
        return "IMDb ratings via OMDb (no per-episode vote counts) · TMDB from themoviedb.org."
    return "No IMDb ratings found for this show, so these are TMDB's."


def show_view(graph: dict, status: str = "missing") -> html.Div:
    """The whole ratings view for a TV show."""
    has_imdb = sg.has_source(graph, "imdb")
    source = "imdb" if has_imdb else "tmdb"
    scores = [
        html.Span(_score_line(graph["imdb"], "IMDb"), className="tvc-sg-only-i"),
        html.Span(_score_line(graph["tmdb"], "TMDB"), className="tvc-sg-only-t"),
    ]
    body = (grid(graph) if graph.get("episodes")
            else html.Div("No aired episodes yet, so nothing to rate.", className="tvc-sg-empty"))
    return html.Div(className=f"{ROOT} {ROOT}--{source}", **{"data-has-imdb": "1" if has_imdb else "0"},
                    children=[
                        _hero(graph, scores),
                        html.Div(className="tvc-sg-bar-row", children=[_controls(has_imdb), _legend()]),
                        body,
                        html.Div(_footnote(graph, status), className="tvc-sg-foot"),
                    ])


def _tile(label: str, value: str, sub: str = "", rating: float | None = None) -> html.Div:
    cat = sg.category(rating) if rating is not None else None
    style = {"background": cat[1], "color": cat[2]} if cat else {}
    return html.Div(className="tvc-sg-tile", children=[
        html.Div(label, className="tvc-sg-tile-label"),
        html.Div(value, className="tvc-sg-tile-value", style=style),
        html.Div(sub, className="tvc-sg-tile-sub"),
    ])


def movie_view(card: dict) -> html.Div:
    """A movie has one score per site, so it gets score tiles, not a grid."""
    tiles = []
    for key, label in (("imdb", "IMDb"), ("tmdb", "TMDB")):
        block = card.get(key) or {}
        if block.get("rating") is not None:
            tiles.append(_tile(label, f"{block['rating']:.1f}",
                               f"{_votes(block.get('votes'))} votes" if block.get("votes") else "",
                               block["rating"]))
    if card.get("rotten"):
        tiles.append(_tile("Rotten Tomatoes", f"🍅 {card['rotten']}", "critics"))
    if card.get("metacritic"):
        tiles.append(_tile("Metacritic", card["metacritic"].split("/")[0], "critics"))
    if not tiles:
        tiles.append(html.Div("No ratings yet.", className="tvc-sg-empty"))
    best = card["imdb"] if card["imdb"].get("rating") is not None else card["tmdb"]
    return html.Div(className=f"{ROOT} {ROOT}--movie", children=[
        _hero(card, _score_line(best, "IMDb" if best is card["imdb"] else "TMDB")),
        html.Div(tiles, className="tvc-sg-tiles"),
        html.P(card.get("overview") or "", className="tvc-sg-overview"),
        _legend(),
    ])


def message(text: str) -> html.Div:
    return html.Div(text, className=f"{ROOT} tvc-sg-empty")


def get_ratings_modal_layout() -> dbc.Modal:
    """The window shell; the callback fills the content on open."""
    return dbc.Modal([
        dbc.ModalHeader(dbc.ModalTitle("📊 Ratings"), close_button=True),
        dbc.ModalBody(dcc.Loading(html.Div(id=CONTENT_ID), color="#4caf50"),
                      style={"padding": "18px"}),
    ], id=MODAL_ID, is_open=False, scrollable=True, size="xl")


SERIES_GRAPH_CSS: Final[str] = """
/* ======================================================================
   📊 RATINGS WINDOW (ui/series_graph.py)
   ====================================================================== */
.tvc-sg { color: var(--tvc-text); }
.tvc-sg-hero {
  position: relative; display: flex; gap: 22px; align-items: flex-end;
  padding: 26px 26px 22px; border-radius: 14px; overflow: hidden;
  background: var(--tvc-surface-2) center 25% / cover no-repeat; min-height: 210px;
}
.tvc-sg-shade { position: absolute; inset: 0;
  background: linear-gradient(90deg, rgba(8,10,16,.92) 0%, rgba(8,10,16,.72) 45%, rgba(8,10,16,.35) 100%); }
.tvc-sg-poster { position: relative; width: 120px; aspect-ratio: 2/3; object-fit: cover;
  border-radius: 10px; box-shadow: 0 10px 30px rgba(0,0,0,.45); flex: 0 0 auto; }
.tvc-sg-poster--none { background: var(--tvc-surface-3); }
.tvc-sg-info { position: relative; color: #fff; min-width: 0; }
.tvc-sg-title { margin: 0 0 6px; font-size: 30px; font-weight: 800; letter-spacing: -.01em; color: #fff; }
.tvc-sg-meta { font-size: 14px; color: rgba(255,255,255,.82); margin-bottom: 10px; }
.tvc-sg-score { font-size: 18px; }
.tvc-sg-hero .tvc-sg-muted { color: rgba(255,255,255,.7); }
.tvc-sg-star { color: #f5c518; }
.tvc-sg-tag { margin-left: 8px; font-size: 11px; font-weight: 700; padding: 2px 6px; border-radius: 4px;
  background: rgba(255,255,255,.16); vertical-align: 2px; }
.tvc-sg-muted { color: var(--tvc-text-3); }

.tvc-sg-bar-row { display: flex; flex-wrap: wrap; align-items: center; gap: 14px 22px; margin: 18px 4px 16px; }
.tvc-sg-controls { display: flex; align-items: center; gap: 14px; }
.tvc-sg-seg { display: inline-flex; align-items: center; gap: 2px; padding: 3px;
  border: 1px solid var(--tvc-border); border-radius: 10px; background: var(--tvc-surface); }
.tvc-sg-seg-label { font-size: 12px; font-weight: 700; color: var(--tvc-text-2); padding: 0 8px 0 6px; }
.tvc-sg-src { border: 0; background: transparent; color: var(--tvc-text-2); font-size: 13px; font-weight: 650;
  padding: 4px 10px; border-radius: 7px; cursor: pointer; }
.tvc-sg-src:disabled { opacity: .4; cursor: not-allowed; }
.tvc-sg--imdb .tvc-sg-src[data-sg-src="imdb"], .tvc-sg--tmdb .tvc-sg-src[data-sg-src="tmdb"] {
  background: var(--tvc-accent-solid); color: #fff; }
.tvc-sg-invert { display: inline-flex; align-items: center; gap: 8px; border: 0; background: transparent;
  color: var(--tvc-text-2); font-size: 13px; font-weight: 650; cursor: pointer; padding: 0; }
.tvc-sg-knob { position: relative; width: 34px; height: 20px; border-radius: 999px;
  background: var(--tvc-surface-3); border: 1px solid var(--tvc-border); transition: background .15s; }
.tvc-sg-knob::after { content: ""; position: absolute; top: 2px; left: 2px; width: 14px; height: 14px;
  border-radius: 50%; background: #fff; box-shadow: 0 1px 3px rgba(0,0,0,.3); transition: transform .15s; }
.tvc-sg--inv .tvc-sg-knob { background: var(--tvc-accent-solid); }
.tvc-sg--inv .tvc-sg-knob::after { transform: translateX(14px); }

.tvc-sg-legend { display: flex; flex-wrap: wrap; gap: 6px 14px; }
.tvc-sg-chip { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; font-weight: 600;
  color: var(--tvc-text-2); }
.tvc-sg-chip i { width: 12px; height: 12px; border-radius: 4px; display: inline-block; }

.tvc-sg-scroll { overflow: auto; padding: 4px 4px 10px; }
.tvc-sg-grid { --sg-cell: 46px; display: grid; gap: 6px; width: max-content; margin: 0 auto;
  grid-auto-rows: var(--sg-cell); grid-auto-columns: var(--sg-cell); }
.tvc-sg-grid > * { grid-row: var(--r); grid-column: var(--c); }
.tvc-sg--inv .tvc-sg-grid > * { grid-row: var(--c); grid-column: var(--r); }
.tvc-sg-head { display: flex; align-items: center; justify-content: center;
  font-size: 13px; font-weight: 700; color: var(--tvc-text-2); }
.tvc-sg-head--avg { color: var(--tvc-text); }
.tvc-sg-cell { display: flex; align-items: center; justify-content: center; border-radius: 10px;
  font-size: 14px; font-weight: 750; cursor: default; user-select: none;
  background: var(--bi, var(--tvc-surface-3)); color: var(--fi, var(--tvc-text-3));
  transition: transform .12s ease, box-shadow .12s ease; }
.tvc-sg--tmdb .tvc-sg-cell { background: var(--bt, var(--tvc-surface-3)); color: var(--ft, var(--tvc-text-3)); }
.tvc-sg-cell:hover { transform: scale(1.1); box-shadow: 0 6px 18px rgba(0,0,0,.28); position: relative; z-index: 1; }
.tvc-sg-avg { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 5px;
  font-size: 13.5px; font-weight: 750; }
.tvc-sg-bar { width: 80%; height: 5px; border-radius: 3px; background: var(--bi, var(--tvc-surface-3)); }
.tvc-sg--tmdb .tvc-sg-bar { background: var(--bt, var(--tvc-surface-3)); }
.tvc-sg-vt, .tvc-sg-only-t { display: none; }
.tvc-sg--tmdb .tvc-sg-vi, .tvc-sg--tmdb .tvc-sg-only-i { display: none; }
.tvc-sg--tmdb .tvc-sg-vt, .tvc-sg--tmdb .tvc-sg-only-t { display: inline; }
.tvc-sg-foot { margin: 10px 4px 0; font-size: 12px; color: var(--tvc-text-3); text-align: center; }
.tvc-sg-empty { padding: 40px 20px; text-align: center; color: var(--tvc-text-2); font-size: 15px; }

.tvc-sg-tiles { display: flex; flex-wrap: wrap; gap: 14px; margin: 20px 4px; }
.tvc-sg-tile { min-width: 140px; padding: 14px 16px; border: 1px solid var(--tvc-border); border-radius: 12px;
  background: var(--tvc-surface); text-align: center; }
.tvc-sg-tile-label { font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em;
  color: var(--tvc-text-2); margin-bottom: 8px; }
.tvc-sg-tile-value { display: inline-block; min-width: 64px; padding: 6px 12px; border-radius: 10px;
  font-size: 24px; font-weight: 800; }
.tvc-sg-tile-sub { margin-top: 6px; font-size: 12px; color: var(--tvc-text-3); }
.tvc-sg-overview { margin: 0 6px 18px; line-height: 1.55; color: var(--tvc-text-2); max-width: 820px; }

/* The episode hover card (built by SERIES_GRAPH_SCRIPT). */
.tvc-sgp { position: fixed; z-index: 12000; width: 320px; border-radius: 12px; overflow: hidden;
  background: var(--tvc-surface); color: var(--tvc-text); border: 1px solid var(--tvc-border);
  box-shadow: 0 18px 48px rgba(0,0,0,.35); opacity: 0; transform: translateY(4px);
  transition: opacity .12s ease, transform .12s ease; pointer-events: none; }
.tvc-sgp--open { opacity: 1; transform: none; }
.tvc-sgp-img { position: relative; aspect-ratio: 16/9; background: var(--tvc-surface-3); }
.tvc-sgp-img img { width: 100%; height: 100%; object-fit: cover; display: block; }
.tvc-sgp-badge { position: absolute; left: 10px; bottom: -14px; min-width: 44px; height: 30px; padding: 0 8px;
  border-radius: 8px; display: flex; align-items: center; justify-content: center; font-weight: 800;
  font-size: 15px; box-shadow: 0 4px 12px rgba(0,0,0,.3); border: 2px solid var(--tvc-surface); }
.tvc-sgp-body { padding: 20px 14px 14px; }
.tvc-sgp-name { font-size: 15px; font-weight: 750; margin-bottom: 3px; }
.tvc-sgp-meta { font-size: 12.5px; color: var(--tvc-text-2); margin-bottom: 8px; }
.tvc-sgp-ov { font-size: 13px; line-height: 1.45; color: var(--tvc-text-2);
  display: -webkit-box; -webkit-line-clamp: 7; -webkit-box-orient: vertical; overflow: hidden; }

/* ➕ / 📊 on Search Media results. */
.tvc-result { position: relative; }
.tvc-result > .tvc-result-body { padding-right: 40px !important; }
.tvc-result-act { position: absolute; right: 10px; cursor: pointer; font-size: 20px; line-height: 1;
  transition: transform .15s ease; z-index: 2; user-select: none; }
.tvc-result-act:hover { transform: scale(1.18); }
.tvc-result-add { top: 8px; color: #4CAF50; }
.tvc-result-rate { bottom: 8px; font-size: 17px; }
"""


SERIES_GRAPH_SCRIPT: Final[str] = """<script>
(function () {
  var ROOT = '.tvc-sg', pop = null, parts = {}, cur = null, hideT = 0;

  function mk(tag, cls, parent) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  function build() {
    if (pop) return;
    pop = mk('div', 'tvc-sgp', document.body);
    pop.id = '%(popup)s';
    var imgBox = mk('div', 'tvc-sgp-img', pop);
    parts.img = mk('img', '', imgBox);
    parts.img.alt = '';
    parts.img.referrerPolicy = 'no-referrer';
    parts.badge = mk('div', 'tvc-sgp-badge', imgBox);
    var body = mk('div', 'tvc-sgp-body', pop);
    parts.name = mk('div', 'tvc-sgp-name', body);
    parts.meta = mk('div', 'tvc-sgp-meta', body);
    parts.ov = mk('div', 'tvc-sgp-ov', body);
  }
  function letter(root) { return root && root.classList.contains('tvc-sg--tmdb') ? 't' : 'i'; }
  function fmt(n) { var v = parseInt(n, 10); return isNaN(v) ? '' : v.toLocaleString('en-US'); }

  function show(cell) {
    build();
    var a = function (k) { return cell.getAttribute(k) || ''; };
    var L = letter(cell.closest(ROOT));
    var rating = a('data-r' + L);
    var still = a('data-still');
    if (still) { parts.img.src = still; parts.img.style.display = ''; }
    else { parts.img.removeAttribute('src'); parts.img.style.display = 'none'; }
    parts.badge.textContent = rating || '–';
    parts.badge.style.background = a('data-b' + L) || 'var(--tvc-surface-3)';
    parts.badge.style.color = a('data-f' + L) || 'var(--tvc-text-2)';
    parts.name.textContent = a('data-name');
    var meta = 'Season ' + a('data-s') + ' Episode ' + a('data-e');
    var votes = fmt(a('data-v' + L));
    if (votes) meta += ' \\u00b7 ' + votes + ' votes';
    parts.meta.textContent = meta;
    parts.ov.textContent = a('data-ov') || (a('data-air') ? 'Aired ' + a('data-air') + '.' : '');
    place(cell);
    pop.classList.add('tvc-sgp--open');
  }
  function place(cell) {
    var r = cell.getBoundingClientRect(), w = pop.offsetWidth || 320, h = pop.offsetHeight || 320;
    var x = r.right + 12;
    if (x + w > window.innerWidth - 8) x = r.left - w - 12;
    if (x < 8) x = Math.max(8, Math.min(window.innerWidth - w - 8, r.left));
    var y = r.top + r.height / 2 - h / 2;
    y = Math.max(8, Math.min(window.innerHeight - h - 8, y));
    pop.style.left = x + 'px';
    pop.style.top = y + 'px';
  }
  function hide() { cur = null; if (pop) pop.classList.remove('tvc-sgp--open'); }

  document.addEventListener('pointerover', function (e) {
    var c = e.target.closest && e.target.closest('.tvc-sg-cell');
    if (!c) return;
    clearTimeout(hideT);
    if (c !== cur) { cur = c; show(c); }
  });
  document.addEventListener('pointerout', function (e) {
    var c = e.target.closest && e.target.closest('.tvc-sg-cell');
    if (!c || (e.relatedTarget && c.contains(e.relatedTarget))) return;
    hideT = setTimeout(hide, 90);
  });
  window.addEventListener('scroll', hide, true);
  window.addEventListener('keydown', function (e) { if (e.key === 'Escape') hide(); }, true);

  // Remembered choices: IMDb/TMDB and Inverted.
  function store(k, v) { try { localStorage.setItem(k, v); } catch (err) {} }
  function load(k) { try { return localStorage.getItem(k); } catch (err) { return null; } }
  function setSource(root, src) {
    if (src === 'imdb' && root.getAttribute('data-has-imdb') !== '1') src = 'tmdb';
    root.classList.remove('tvc-sg--imdb', 'tvc-sg--tmdb');
    root.classList.add('tvc-sg--' + src);
  }
  function init(root) {
    if (root.getAttribute('data-sg-init') || root.classList.contains('tvc-sg--movie')) return;
    root.setAttribute('data-sg-init', '1');
    var src = load('tvc-sg-src');
    if (src === 'imdb' || src === 'tmdb') setSource(root, src);
    if (load('tvc-sg-inv') === '1') root.classList.add('tvc-sg--inv');
  }
  document.addEventListener('click', function (e) {
    if (!e.target.closest) return;
    var b = e.target.closest('[data-sg-src], [data-sg-invert]');
    var root = b && b.closest(ROOT);
    if (!root) return;
    if (b.hasAttribute('data-sg-src')) {
      if (b.disabled) return;
      var src = b.getAttribute('data-sg-src');
      setSource(root, src);
      store('tvc-sg-src', src);
    } else {
      var on = root.classList.toggle('tvc-sg--inv');
      store('tvc-sg-inv', on ? '1' : '0');
    }
    hide();
  });
  function scan() {
    var roots = document.querySelectorAll(ROOT + ':not([data-sg-init])');
    for (var i = 0; i < roots.length; i++) init(roots[i]);
    if (cur && !document.body.contains(cur)) hide();
  }
  function start() {
    new MutationObserver(scan).observe(document.body, {childList: true, subtree: true});
    scan();
  }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
})();
</script>""" % {"popup": POPUP_ID}
