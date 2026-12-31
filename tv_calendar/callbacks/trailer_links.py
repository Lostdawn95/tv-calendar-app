"""``/trailer/<movie|tv>/<tmdb id>``: redirect to the title's YouTube trailer.

The ▶ buttons on Upcoming Movies / Upcoming TV Shows / Home Releases cards
link here, so the TMDB /videos lookup happens only for the card you click.
A film or show with no official trailer gets a short page saying so, not a
YouTube search full of fan-made "concept trailers".
"""
from __future__ import annotations

from html import escape

from dash import Dash
from flask import jsonify, redirect, request

from ..api.trailers import HOVER_KINDS, trailer_url, trailer_video, youtube_search_url

_NO_TRAILER_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>No trailer yet · {title}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; background: #0f1117;
         font-family: "Segoe UI", system-ui, sans-serif; color: #e8eaf0; }}
  .card {{ max-width: 460px; padding: 34px 38px; border-radius: 18px; background: #1a1d27;
          box-shadow: 0 18px 50px rgba(0,0,0,.45); text-align: center; }}
  .icon {{ font-size: 44px; }}
  h1 {{ font-size: 21px; margin: 10px 0 6px; }}
  p {{ color: #a3a8b8; line-height: 1.55; font-size: 14.5px; margin: 8px 0; }}
  .row {{ margin-top: 22px; display: flex; gap: 10px; justify-content: center; flex-wrap: wrap; }}
  a, button {{ font: inherit; font-size: 13.5px; padding: 8px 16px; border-radius: 999px; cursor: pointer;
              text-decoration: none; border: 1px solid #3a3f52; color: #c9cede; background: transparent; }}
  button {{ background: #5b6cff; border-color: #5b6cff; color: #fff; font-weight: 600; }}
</style></head>
<body><div class="card">
  <div class="icon">🎬</div>
  <h1>No official trailer for “{title}” yet</h1>
  <p>The studio, network or streamer hasn't released one. The "trailers" on YouTube right now are
     fan-made concept or AI videos, so none is shown.</p>
  <p>The ▶ link will start working once a real trailer is out.</p>
  <div class="row">
    <button onclick="window.close()">Close</button>
    <a href="{search}" rel="noopener noreferrer">Search YouTube anyway ↗</a>
  </div>
</div></body></html>"""


def no_trailer_page(title: str, season: int = 0) -> str:
    name = f"{title} season {season}" if season else title
    return _NO_TRAILER_PAGE.format(title=escape(name or "this title"),
                                   search=escape(youtube_search_url(name, official=True)))


def register(app: Dash) -> None:
    @app.server.route("/trailer/<kind>/<int:tmdb_id>")
    def trailer_redirect(kind: str, tmdb_id: int):
        title = request.args.get("title", "").strip()[:200]
        if kind not in ("movie", "tv"):
            return redirect(youtube_search_url(title))
        raw_season = request.args.get("season", "")
        season = int(raw_season) if raw_season.isdigit() and 1 < int(raw_season) < 100 else 0
        # Films and shows: the official trailer only (api/trailers.py).
        url = trailer_url(kind, tmdb_id, title, season) if season else trailer_url(kind, tmdb_id, title)
        if url:
            return redirect(url)
        return no_trailer_page(title, season), 200, {"Content-Type": "text/html; charset=utf-8"}

    @app.server.route("/trailer-video")
    def trailer_video_json():
        """The hover popup's lookup: ``?kind=&id=&season=&title=`` → JSON."""
        kind = request.args.get("kind", "")
        title = request.args.get("title", "").strip()[:200]
        raw_id = request.args.get("id", "")
        raw_season = request.args.get("season", "")
        if kind not in HOVER_KINDS or not title:
            return jsonify({"video": None, "url": youtube_search_url(title)}), 400
        tmdb_id = int(raw_id) if raw_id.isdigit() else 0
        season = int(raw_season) if raw_season.isdigit() and int(raw_season) < 100 else 0
        return jsonify(trailer_video(kind, tmdb_id, title, season))
