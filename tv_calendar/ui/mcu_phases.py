from __future__ import annotations

"""MCU Phase-by-Phase widget — a phase progress banner with the movies and
shows underneath, matched against your own library.

Each phase gets its own accent gradient (Infinity Stone colours for Phases
1-3, a cosmic Multiverse Saga palette for 4-6 — see
``domain.mcu_phases.PHASE_ACCENTS``) and a slim SVG progress arc rather than
a plain bar, in keeping with the rest of the app's inline-SVG house style
(no charting library, embedded as a data-URI).
"""

from urllib.parse import quote

from dash import html

from ..domain.mcu_phases import EntryStatus, PhaseProgress

ARC_SIZE = 46
ARC_STROKE = 5


def _escape(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))


def _progress_arc(fraction: float, primary: str, track: str) -> str:
    """A circular progress ring as inline SVG — the phase's own "reactor
    core", styled after the arc-reactor motif this franchise is built on."""
    radius = (ARC_SIZE - ARC_STROKE) / 2
    circumference = 2 * 3.14159265 * radius
    offset = circumference * (1 - max(0.0, min(1.0, fraction)))
    centre = ARC_SIZE / 2
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ARC_SIZE} {ARC_SIZE}" '
        f'width="{ARC_SIZE}" height="{ARC_SIZE}">'
        f'<circle cx="{centre}" cy="{centre}" r="{radius}" fill="none" '
        f'stroke="{track}" stroke-width="{ARC_STROKE}"/>'
        f'<circle cx="{centre}" cy="{centre}" r="{radius}" fill="none" '
        f'stroke="{primary}" stroke-width="{ARC_STROKE}" stroke-linecap="round" '
        f'stroke-dasharray="{circumference:.1f}" stroke-dashoffset="{offset:.1f}" '
        f'transform="rotate(-90 {centre} {centre})"/>'
        f'</svg>'
    )
    return "data:image/svg+xml;utf8," + quote(svg, safe="")


def _entry_chip(status: EntryStatus, primary: str, is_dark: bool) -> html.Button:
    """One movie/show, as a small clickable pill.

    Every chip is a button, always — this widget is deliberately unrelated
    to the calendar (see ``domain.mcu_phases.EntryStatus``): click a title to
    mark it watched, click it again to undo. Nothing here checks whether the
    title is also a row on your Shows sheet.
    """
    entry = status.entry
    icon = "🎬" if entry.media_type == "movie" else "📺"

    base = {
        "fontSize": "11px", "padding": "5px 10px", "borderRadius": "999px",
        "whiteSpace": "nowrap", "display": "flex", "alignItems": "center",
        "gap": "5px", "fontWeight": "600", "border": "none", "cursor": "pointer",
    }

    if status.watched:
        style = {
            **base,
            "backgroundColor": primary, "color": "#0a0a0f",
            "boxShadow": f"0 0 10px {primary}55",
        }
        label = entry.name + " · watched"
        tooltip = f"{entry.name} — click to mark unwatched"
    else:
        style = {
            **base,
            "backgroundColor": "rgba(255,255,255,0.06)" if is_dark else "rgba(0,0,0,0.05)",
            "color": "#8a8f9c" if is_dark else "#888",
            "border": f"1px dashed {'rgba(255,255,255,0.14)' if is_dark else 'rgba(0,0,0,0.12)'}",
        }
        label = entry.name
        tooltip = f"{entry.name} — click to mark watched"

    if not entry.confirmed:
        label += " (TBA)"

    return html.Button(
        [html.Span(icon), html.Span(label)],
        id={"type": "mcu-watched-toggle", "name": entry.name,
           "tmdb_id": entry.tmdb_id or 0, "media_type": entry.media_type},
        n_clicks=0, title=tooltip, style=style,
    )


def phase_card(progress: PhaseProgress, is_dark: bool) -> html.Div:
    """One phase: gradient header with a progress ring, chips underneath."""
    phase = progress.phase
    primary, secondary = phase.accent
    card_bg = "#15131c" if is_dark else "#faf9fc"

    header = html.Div([
        html.Div([
            html.Img(src=_progress_arc(progress.fraction, primary,
                                       "rgba(255,255,255,0.18)" if is_dark else "rgba(255,255,255,0.35)"),
                     style={"width": f"{ARC_SIZE}px", "height": f"{ARC_SIZE}px", "flexShrink": "0"}),
            html.Div([
                html.Div(phase.title, style={
                    "fontSize": "17px", "fontWeight": "800", "color": "#fff",
                    "letterSpacing": "0.02em", "textShadow": "0 1px 3px rgba(0,0,0,0.4)",
                }),
                html.Div(phase.saga, style={
                    "fontSize": "10px", "color": "rgba(255,255,255,0.85)",
                    "fontWeight": "600", "letterSpacing": "0.06em", "textTransform": "uppercase",
                }),
            ], style={"marginLeft": "10px"}),
        ], style={"display": "flex", "alignItems": "center"}),
        html.Div(f"{progress.watched_count} / {progress.total_count} watched", style={
            "fontSize": "12px", "fontWeight": "700", "color": "#fff",
            "backgroundColor": "rgba(0,0,0,0.25)", "padding": "4px 10px",
            "borderRadius": "999px", "textShadow": "0 1px 2px rgba(0,0,0,0.3)",
        }),
    ], style={
        "display": "flex", "justifyContent": "space-between", "alignItems": "center",
        "padding": "14px 16px",
        "background": f"linear-gradient(120deg, {primary} 0%, {secondary} 100%)",
        "position": "relative", "overflow": "hidden",
    })

    all_watched = progress.total_count > 0 and progress.watched_count == progress.total_count
    toolbar = html.Div([
        html.Button(
            "↺ Unmark all" if all_watched else "✓ Mark all watched",
            id={"type": "mcu-phase-toggle-all", "phase": phase.number},
            n_clicks=0,
            title=(f"Unmark every title in {phase.title} as watched"
                  if all_watched else
                  f"Mark every title in {phase.title} as watched — one click"
                  " instead of clicking each one individually"),
            style={
                "fontSize": "10px", "fontWeight": "700", "padding": "4px 10px",
                "borderRadius": "999px", "cursor": "pointer",
                "backgroundColor": "transparent",
                "border": f"1px solid {'rgba(255,255,255,0.16)' if is_dark else 'rgba(0,0,0,0.14)'}",
                "color": "#8a8f9c" if is_dark else "#666",
            },
        ),
    ], style={"padding": "8px 16px 0", "display": "flex", "justifyContent": "flex-end"})

    chips = html.Div(
        [_entry_chip(s, primary, is_dark) for s in progress.statuses],
        style={"display": "flex", "flexWrap": "wrap", "gap": "6px",
              "padding": "10px 16px 14px"},
    )

    return html.Div([header, toolbar, chips], style={
        "borderRadius": "12px", "overflow": "hidden", "backgroundColor": card_bg,
        "marginBottom": "14px",
        "boxShadow": "0 1px 2px rgba(16,24,40,0.04), 0 6px 18px rgba(16,24,40,0.10)"
                     if not is_dark else "0 1px 2px rgba(0,0,0,0.35), 0 8px 24px rgba(0,0,0,0.35)",
        "border": f"1px solid {primary}22",
    })


def build(all_progress: tuple[PhaseProgress, ...], is_dark: bool) -> html.Div:
    """The whole widget: one card per phase, an overall summary on top."""
    if not all_progress:
        return html.Div()

    total_watched = sum(p.watched_count for p in all_progress)
    total_entries = sum(p.total_count for p in all_progress)
    overall_pct = round(total_watched / total_entries * 100) if total_entries else 0

    summary = html.Div([
        html.Span("🧤", style={"fontSize": "20px", "marginRight": "8px"}),
        html.Span(f"{total_watched} of {total_entries} MCU titles watched", style={
            "fontSize": "13px", "fontWeight": "700",
            "color": "#eceff4" if is_dark else "#222",
        }),
        html.Span(f"  ·  {overall_pct}%", style={
            "fontSize": "13px", "fontWeight": "700", "color": "#d500f9",
        }),
    ], style={"marginBottom": "12px"})

    return html.Div([summary, *[phase_card(p, is_dark) for p in all_progress]])
