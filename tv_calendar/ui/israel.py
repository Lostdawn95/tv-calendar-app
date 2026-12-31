"""🇮🇱 The "in Israeli cinemas" chip: a small flag + the Planet date.

Shown on every film card that has a date at Planet (api/planet.py): My
Upcoming Releases, Upcoming Movies, Home Releases, search results, the genre
panels and the 🎬 / 🌸 radars. It links to the film's Planet page (showtimes,
tickets). No Planet date → nothing at all.

The flag is drawn (an inline SVG), because Windows shows the 🇮🇱 emoji as the
letters "IL".
"""
from __future__ import annotations

from typing import Final
from urllib.parse import quote

from dash import html

from ..api.planet import PlanetFilm, israel_release

_FLAG_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 22 16'>"
    "<rect width='22' height='16' rx='2' fill='#fff' stroke='#cbd5e1' stroke-width='.6'/>"
    "<rect y='1.8' width='22' height='2.3' fill='#0038b8'/><rect y='11.9' width='22' height='2.3' fill='#0038b8'/>"
    "<g fill='none' stroke='#0038b8' stroke-width='.9'>"
    "<path d='M11 4.9l2.75 4.75h-5.5z'/><path d='M11 11.1l-2.75-4.75h5.5z'/></g></svg>")
FLAG: Final[str] = "data:image/svg+xml;utf8," + quote(_FLAG_SVG)


def chip(film: PlanetFilm | None, prefix: str = "", big: bool = False):
    """The chip for ``film`` (``None`` → ``None``, so it can sit in any list)."""
    if film is None:
        return None
    body = [html.Img(src=FLAG, alt="Israel", className="tvc-il-flag"),
            html.Span(f"{prefix}{film.label}")]
    cls = "tvc-il" + (" tvc-il--big" if big else "")
    if film.url:
        return html.A(body, href=film.url, target="_blank", title=film.tip + " · showtimes", className=cls)
    return html.Span(body, title=film.tip, className=cls)


def chip_for(title: str, year: int | None = None, *alt_titles: str, prefix: str = "", big: bool = False):
    """Look the film up at Planet and return its chip (or ``None``)."""
    if not title:
        return None
    try:
        return chip(israel_release(title, year, *alt_titles), prefix=prefix, big=big)
    except Exception:
        return None


ISRAEL_CSS: Final[str] = """
/* 🇮🇱 Release in Israel (ui/israel.py) */
.tvc-il { display: inline-flex; align-items: center; gap: 4px; padding: 1px 7px 1px 4px; border-radius: 999px;
  font-size: 11px; font-weight: 700; line-height: 16px; white-space: nowrap; vertical-align: middle;
  color: #1E40AF !important; background: rgba(0,56,184,.09); border: 1px solid rgba(0,56,184,.22);
  text-decoration: none !important; }
a.tvc-il:hover { background: rgba(0,56,184,.16); }
.tvc-il-flag { width: 15px; height: 11px; display: block; border-radius: 2px; }
.tvc-il--big { font-size: 13px; padding: 4px 12px 4px 8px; line-height: 18px; }
.tvc-il--big .tvc-il-flag { width: 19px; height: 14px; }
body:has(#theme-toggle input:checked) .tvc-il { color: #BFDBFE !important; background: rgba(96,165,250,.14);
  border-color: rgba(147,197,253,.3); }
/* on the radar's dark spotlight */
.tvc-spot .tvc-il { color: #fff !important; background: rgba(255,255,255,.14); border-color: rgba(255,255,255,.28); }
.tvc-upc-il { margin-top: 3px; }
.tvc-rc-il { margin: 2px 0 1px; }
.tvc-il-flag--inline { display: inline-block; width: 13px; height: 10px; vertical-align: -1px; }
"""
