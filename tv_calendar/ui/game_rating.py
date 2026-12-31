"""⭐ Steam rating badge, shared by the 🎮 wishlist cards and the 🎁 deals widget.

Steam's own colours: blue for positive (70%+), brown for mixed (40-69%), red
for negative. The words ("Very Positive") are Steam's label for the score.
"""
from __future__ import annotations

from typing import Final

from dash import html


def tone(pct: int) -> str:
    if pct >= 70:
        return "pos"
    if pct >= 40:
        return "mixed"
    return "neg"


def badge(label: str, pct: int, count: int = 0, short: bool = False):
    """'92% Very Positive' (or just '92%' when ``short``), None when unrated."""
    if not pct and not label:
        return None
    hint = f"{label or 'Steam reviews'}: {pct}% of {count:,} reviews are positive" if count else \
        f"{label}: {pct}% positive"
    text = [html.B(f"{pct}%")] + ([] if short or not label else [f" {label}"])
    return html.Span(["👍 ", *text], title=hint, className=f"tvc-rate tvc-rate--{tone(pct)}")


def ttb_badge(t, full: bool = False):
    """⏱ How long to beat: '⏱ 44 h' (main story), or with ``full`` all three
    ('⏱ 44 h · 115 h · 173 h'). The tooltip names them. None when unknown."""
    if t is None:
        return None
    from ..sync.time_to_beat import hours

    who = f" ({t.players} player{'s' if t.players != 1 else ''} on IGDB)" if t.players else " (IGDB)"
    tip = (f"How long to beat{who}:\nMain story ≈ {hours(t.main)}\nMain + extras ≈ {hours(t.extras)}\n"
           f"Completionist ≈ {hours(t.full)}")
    first = t.main or t.extras or t.full
    if full:
        parts = [html.Span(["Main ", html.B(hours(t.main))]) if t.main else None,
                 html.Span(["Extras ", html.B(hours(t.extras))]) if t.extras else None,
                 html.Span(["100% ", html.B(hours(t.full))]) if t.full else None]
        parts = [p for p in parts if p is not None]
        body = ["⏱ "]
        for i, p in enumerate(parts):
            body += ([" · "] if i else []) + [p]
        return html.Span(body, title=tip, className="tvc-ttb tvc-ttb--full")
    return html.Span(["⏱ ", html.B(hours(first))], title=tip, className="tvc-ttb")


RATING_CSS: Final[str] = """
/* ⭐ Steam rating badge (ui/game_rating.py) */
.tvc-rate { display: inline-flex; align-items: center; gap: 2px; font-size: 11px; font-weight: 600;
  padding: 1px 6px; border-radius: 6px; white-space: nowrap; line-height: 1.5; }
.tvc-rate--pos { background: rgba(102, 192, 244, .18); color: #1A6FA3; }
.tvc-rate--mixed { background: rgba(185, 160, 116, .25); color: #7C5F2A; }
.tvc-rate--neg { background: rgba(220, 38, 38, .14); color: #B91C1C; }
body:has(#theme-toggle input:checked) .tvc-rate--pos { background: rgba(102, 192, 244, .16); color: #66C0F4; }
body:has(#theme-toggle input:checked) .tvc-rate--mixed { background: rgba(185, 160, 116, .2); color: #D6BE8F; }
body:has(#theme-toggle input:checked) .tvc-rate--neg { background: rgba(248, 113, 113, .16); color: #FCA5A5; }
/* ⏱ how long to beat */
.tvc-ttb { display: inline-flex; align-items: center; gap: 2px; font-size: 11px; font-weight: 600;
  padding: 1px 6px; border-radius: 6px; white-space: nowrap; line-height: 1.5;
  background: rgba(16, 185, 129, .14); color: #047857; }
.tvc-ttb b { font-weight: 800; }
body:has(#theme-toggle input:checked) .tvc-ttb { background: rgba(52, 211, 153, .14); color: #6EE7B7; }
.tvc-ev .tvc-ttb { font-size: 9.5px; padding: 0 5px; line-height: 1.45; }
/* 🏆 lowest price ever tag (🎁 deals) */
.tvc-low { display: inline-flex; align-items: center; font-size: 10.5px; font-weight: 800; padding: 1px 6px;
  border-radius: 6px; white-space: nowrap; color: #fff; background: linear-gradient(90deg, #D97706, #DC2626); }
.tvc-low--match { background: #DC2626; font-weight: 700; }
/* the whole deal framed in red when it's at its all-time low */
.tvc-deal-row.tvc-deal-row--lowest { border: 2px solid #DC2626; border-radius: 10px;
  box-shadow: 0 0 0 3px rgba(220, 38, 38, .14); background: rgba(220, 38, 38, .04); }
.tvc-deal-row.tvc-deal-row--lowest:hover { background: rgba(220, 38, 38, .09); }
body:has(#theme-toggle input:checked) .tvc-deal-row.tvc-deal-row--lowest {
  border-color: #F87171; box-shadow: 0 0 0 3px rgba(248, 113, 113, .18); background: rgba(248, 113, 113, .07); }
"""
