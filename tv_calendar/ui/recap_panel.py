"""📼 Recap window (opened from the 📼 beside a 🎬 Premiere on the calendar)."""
from __future__ import annotations

from typing import Final

import dash_bootstrap_components as dbc
from dash import dcc, html

from ..domain.recap import Recap

MODAL_ID: Final[str] = "recap-modal"
CONTENT_ID: Final[str] = "recap-content"
TITLE_ID: Final[str] = "recap-title"
BUTTON_TYPE: Final[str] = "recap-btn"


def modal() -> dbc.Modal:
    return dbc.Modal([
        dbc.ModalHeader(dbc.ModalTitle("📼 Recap", id=TITLE_ID), close_button=True),
        dbc.ModalBody(dcc.Loading(html.Div(id=CONTENT_ID), color="#16A34A"), style={"padding": "18px"}),
    ], id=MODAL_ID, is_open=False, scrollable=True, size="lg")


def message(text: str):
    return html.Div(text, className="tvc-recap-msg")


def _day(d) -> str:
    return d.strftime("%a, %b %d, %Y").replace(" 0", " ") if d else "date unknown"


def _episode(ep, finale: bool):
    return html.Div([
        html.Div([
            html.Span(f"S{ep.season:02d}E{ep.episode:02d}", className="tvc-recap-code"),
            html.Span(ep.title or "Untitled", className="tvc-recap-ep-title"),
            html.Span("🏁 Finale", className="tvc-ev-mark tvc-ev-mark--finale") if finale else None,
        ], className="tvc-recap-ep-head"),
        html.Div(_day(ep.aired), className="tvc-recap-muted"),
        html.P(ep.overview or "No summary on TMDB for this one.", className="tvc-recap-overview"),
    ], className="tvc-recap-ep" + (" tvc-recap-ep--finale" if finale else ""))


def _video(v):
    return html.A([
        html.Img(src=v.thumb, alt="", className="tvc-recap-thumb") if v.thumb else
        html.Div(className="tvc-recap-thumb"),
        html.Div(v.title, className="tvc-recap-vtitle"),
        html.Div(v.channel, className="tvc-recap-muted"),
    ], href=v.url, target="_blank", rel="noopener", className="tvc-recap-video")


def view(recap: Recap):
    head = [html.Div([
        html.Span(f"Season {recap.season}", className="tvc-ev-mark tvc-ev-mark--premiere"),
        html.Span(f" premieres {_day(recap.premiere)}" if recap.premiere else " premiere",
                  className="tvc-recap-muted"),
    ])]
    gap = recap.gap_text()
    if gap:
        head.append(html.Div("⏳ " + gap, className="tvc-recap-gap"))

    body = [html.Div(head, className="tvc-recap-head")]
    if recap.season_overview:
        body += [html.H6(f"Season {recap.previous} in short", className="tvc-recap-h"),
                 html.P(recap.season_overview, className="tvc-recap-overview")]
    if recap.last:
        body.append(html.H6("Where you left off", className="tvc-recap-h"))
        body += [_episode(ep, i == len(recap.last) - 1) for i, ep in enumerate(recap.last)]
    else:
        body.append(message("TMDB doesn't list the earlier episodes for this show."))

    body.append(html.H6(f"Recap videos · Season {recap.previous}", className="tvc-recap-h"))
    if recap.videos:
        body.append(html.Div([_video(v) for v in recap.videos], className="tvc-recap-videos"))
    body.append(html.A("🔎 More recaps on YouTube", href=recap.search_url, target="_blank",
                       rel="noopener", className="tvc-recap-more"))
    return html.Div(body, className="tvc-recap")


RECAP_CSS: Final[str] = """
/* ======================================================================
   📼 RECAP WINDOW (ui/recap_panel.py)
   ====================================================================== */
.tvc-recap { color: var(--tvc-text); }
.tvc-recap-head { display: flex; flex-direction: column; gap: 6px; padding: 12px 14px; border-radius: 12px;
  background: var(--tvc-surface-2); border: 1px solid var(--tvc-border); }
.tvc-recap-head .tvc-ev-mark { font-size: 11px; line-height: 18px; }
.tvc-recap-gap { font-size: 13px; color: var(--tvc-text-2); }
.tvc-recap-h { margin: 18px 0 8px; font-weight: 800; font-size: 13px; letter-spacing: .03em;
  text-transform: uppercase; color: var(--tvc-text-2); }
.tvc-recap-muted { font-size: 12px; color: var(--tvc-text-3); }
.tvc-recap-overview { margin: 6px 0 0; font-size: 13.5px; line-height: 1.5; color: var(--tvc-text); }
.tvc-recap-ep { padding: 10px 12px; border-radius: 10px; border: 1px solid var(--tvc-border);
  background: var(--tvc-surface); margin-bottom: 8px; }
.tvc-recap-ep--finale { border-color: rgba(220, 38, 38, .55); box-shadow: inset 3px 0 0 #DC2626; }
.tvc-recap-ep-head { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.tvc-recap-code { font-family: ui-monospace, Consolas, monospace; font-size: 12px; font-weight: 700;
  color: var(--tvc-accent); }
.tvc-recap-ep-title { font-weight: 700; }
.tvc-recap-videos { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 12px; }
.tvc-recap-video { display: flex; flex-direction: column; gap: 4px; text-decoration: none !important;
  color: var(--tvc-text) !important; border-radius: 10px; padding: 6px; transition: background .15s; }
.tvc-recap-video:hover { background: var(--tvc-surface-2); }
.tvc-recap-thumb { width: 100%; aspect-ratio: 16/9; object-fit: cover; border-radius: 8px;
  background: var(--tvc-surface-3); }
.tvc-recap-vtitle { font-size: 13px; font-weight: 600; line-height: 1.3; display: -webkit-box;
  -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.tvc-recap-more { display: inline-block; margin-top: 12px; font-weight: 600; }
.tvc-recap-msg { padding: 12px; color: var(--tvc-text-2); }
"""
