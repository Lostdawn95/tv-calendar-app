"""🔥 Hype meter: how much buzz an upcoming title has, on one 0–100 scale.

Each source measures popularity differently, so each gets its own log scale,
calibrated against real upcoming titles (Dec 2026):

* **TMDB popularity** (movies, TV): ~2 for an obscure release, ~25 for
  "LOTR: The Hunt for Gollum", ~100 for "Avengers: Secret Wars".
  2 → 0, 200 → 100.
* **AniList popularity** (members who added it): ~3k for a small show, ~50k
  for the season's biggest sequel. 2,000 → 0, 80,000 → 100.

Log scales because buzz is long-tailed: the gap between 2 and 20 matters as
much as the one between 20 and 200.
"""
from __future__ import annotations

import math

from dash import html

from . import tokens

SCALES = {
    "tmdb": (2.0, 200.0),
    "anilist": (2000.0, 80000.0),
}

#: (minimum score, label, colour)
TIERS = (
    (75, "Huge hype", "#EF4444"),
    (50, "Buzzing", "#F97316"),
    (25, "Warming up", "#EAB308"),
    (0, "Quiet", "#94A3B8"),
)


def hype_score(value, source: str = "tmdb") -> int | None:
    """0–100, or None when there is no figure to judge by."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if value <= 0 or math.isnan(value):
        return None
    low, high = SCALES[source]
    score = (math.log10(value) - math.log10(low)) / (math.log10(high) - math.log10(low)) * 100
    return int(round(min(100, max(0, score))))


def tier(score: int) -> tuple[str, str]:
    for minimum, label, colour in TIERS:
        if score >= minimum:
            return label, colour
    return TIERS[-1][1], TIERS[-1][2]


def hype_meter(value, source: str = "tmdb", compact: bool = False):
    """A small flame + bar + label, or nothing when there is no figure."""
    score = hype_score(value, source)
    if score is None:
        return None
    label, colour = tier(score)
    unit = "TMDB popularity" if source == "tmdb" else "AniList members"
    shown = f"{float(value):,.0f}" if source == "anilist" else f"{float(value):,.1f}"
    return html.Div([
        html.Span("🔥" if score >= 50 else "♨️" if score >= 25 else "·",
                  style={'fontSize': '12px', 'width': '14px', 'textAlign': 'center'}),
        html.Div(html.Div(style={'width': f'{max(score, 4)}%', 'height': '100%', 'borderRadius': '4px',
                                 'background': f'linear-gradient(90deg, #FACC15, {colour})'}),
                 style={'width': '56px' if compact else '70px', 'height': '6px', 'borderRadius': '4px',
                        'backgroundColor': tokens.SURFACE_3, 'overflow': 'hidden', 'flexShrink': '0'}),
        html.Span(label if not compact else f"{score}", style={
            'fontSize': '11px', 'fontWeight': 650, 'color': colour, 'whiteSpace': 'nowrap'}),
    ], className="tvc-hype", title=f"Hype {score}/100 · {label} ({unit}: {shown})",
        style={'display': 'inline-flex', 'alignItems': 'center', 'gap': '5px'})
