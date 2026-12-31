"""Injected stylesheet.

Appended to ``app.index_string`` exactly as the original did. Tooltip rules, the
global top-gap reset and the empty-notification collapse are unchanged.
"""
from __future__ import annotations

from typing import Final

from .. import config
from ..domain.progress import PROGRESS_BAR_CSS
from .badges import BADGE_CSS
from .page_flip import PAGE_FLIP_CSS
from .window_skin import WINDOW_SKIN_CSS
from .trailer_hover import TRAILER_HOVER_CSS
from .series_graph import SERIES_GRAPH_CSS
from .calendar_extras import CALENDAR_EXTRAS_CSS
from .mobile import MOBILE_CSS
from .toolbar import TOOLBAR_CSS
from .israel import ISRAEL_CSS
from .watch_panels import WATCH_PANELS_CSS
from .filler_guide import FILLER_GUIDE_CSS
from .health_panel import HEALTH_CSS
from .downloads_panel import DOWNLOADS_CSS
from .recap_panel import RECAP_CSS
from .deals_panel import DEALS_CSS
from .game_rating import RATING_CSS

#: Rules for the "My Upcoming Releases" cards (callbacks/upcoming.py). Each
#: rule is the inline style dict it replaced, value for value — moved here so
#: ~80 cards stop each carrying full copies (see the PERF note in upcoming.py).
#: Card text colours come from config, exactly as the inline font_color did.
UPCOMING_CSS: Final[str] = f"""
.tvc-upc-card {{ padding: 10px 12px; border: 1px solid var(--tvc-border, #E3E7ED); margin-bottom: 8px; border-radius: 10px; }}
.tvc-upc-card-light {{ background-color: var(--tvc-surface-2, #F7F8FA); color: {config.COLOR_TEXT_LIGHT}; }}
.tvc-upc-card-dark {{ background-color: var(--tvc-surface-2, #171D2A); color: {config.COLOR_TEXT_DARK}; }}
.tvc-upc-name {{ font-weight: 700; font-size: 15px; letter-spacing: -0.005em; max-width: 80%; word-wrap: break-word; white-space: normal; overflow: hidden; }}
.tvc-upc-new {{ color: var(--tvc-new, #E11D48); font-weight: 800; letter-spacing: 0.05em; margin-left: 8px; font-size: 10px; }}
.tvc-upc-season {{ font-weight: 650; font-size: 12px; color: var(--tvc-accent, #4F46E5); }}
.tvc-flex-center {{ display: flex; align-items: center; }}
.tvc-row-between {{ display: flex; justify-content: space-between; }}
.tvc-upc-next {{ font-size: 12.5px; color: var(--tvc-success, #15803D); font-weight: 650; }}
.tvc-upc-epnum {{ color: var(--tvc-text, #111827); font-weight: 700; font-size: 12.5px; }}
.tvc-upc-ep {{ color: var(--tvc-text-2, #475467); font-weight: 650; font-size: 12.5px; }}
.tvc-upc-countdown {{ font-size: 12px; color: var(--tvc-success, #15803D); font-weight: 650; }}
.tvc-flex-gap6 {{ display: flex; gap: 6px; }}
.tvc-upc-starts {{ font-size: 12px; color: var(--tvc-text-2, #475467); font-weight: 600; }}
.tvc-upc-row3 {{ display: flex; justify-content: space-between; align-items: center; margin-top: 4px; gap: 10px; }}
"""

#: Visible "working on it" feedback. Dash marks a component being recomputed
#: with data-dash-is-loading="true"; before this, a slow month change or
#: Upcoming refresh looked like the click did nothing. The fade only starts
#: after 150 ms, so fast updates (most of them) don't flicker.
LOADING_CSS: Final[str] = """
#calendar-grid, #upcoming-releases-container { transition: opacity 0.12s ease; }
#calendar-grid[data-dash-is-loading="true"],
#upcoming-releases-container[data-dash-is-loading="true"] {
    opacity: 0.55;
    cursor: progress;
    transition: opacity 0.2s ease 0.15s;
}
"""

#: Everything above, as one block placed BEFORE the design layer (so deleting
#: the design layer, as its banner invites, never removes these structural
#: rules). Class names are all ``tvc-``-prefixed so nothing else matches them.
COMPONENT_CSS: Final[str] = (
    "\n/* ======================================================================\n"
    "   COMPONENT CLASSES — inline styles moved to classes for payload size.\n"
    "   Same values; see ui/badges.py, domain/progress.py, callbacks/upcoming.py.\n"
    "   ====================================================================== */\n"
    + BADGE_CSS + "\n" + PROGRESS_BAR_CSS + UPCOMING_CSS + LOADING_CSS
)

_INDEX_CSS_TEMPLATE: Final[str] = """
<style>
.dash-tooltip-wrap {
    position: relative;
    display: inline-block;
    cursor: pointer;
}
.dash-tooltip-content {
    visibility: hidden;
    opacity: 0;
    background-color: #222;
    color: #fff;
    text-align: center;
    border-radius: 6px;
    padding: 3px 10px;
    position: absolute;
    z-index: 9999;
    bottom: 125%;
    left: 50%;
    transform: translateX(-50%);
    font-size: 14px;
    font-weight: bold;
    pointer-events: none;
    transition: opacity 0.18s;
    white-space: nowrap;
}
.dash-tooltip-wrap:hover .dash-tooltip-content {
    visibility: visible;
    opacity: 1;
    pointer-events: auto;
}

/* === GLOBAL RESET FOR TOP GAP === */
body, #right-panel, table, thead, tbody, tr, th, td, .dash-html-components, .dash-table {
    margin-top: 0 !important;
    padding-top: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
    border-spacing: 0 !important;
    border-collapse: collapse !important;
}
/* The Add / ➕ / 👁 message: a floating toast at the bottom centre, above
   every panel and pop-up, taking no room in the page (nothing jumps). */
#notification-output {
    position: fixed !important;
    left: 50% !important;
    bottom: 28px !important;
    transform: translateX(-50%);
    z-index: 200000 !important;
    width: max-content;
    max-width: min(640px, calc(100vw - 40px));
    height: auto !important;
    min-height: 0 !important;
    margin: 0 !important;
    padding: 12px 18px !important;
    border-radius: 12px;
    font-size: 14px;
    font-weight: 600;
    line-height: 1.4;
    text-align: center;
    box-shadow: 0 10px 34px rgba(0,0,0,.28), 0 0 0 1px rgba(0,0,0,.06);
    animation: tvc-toast-in .22s ease-out;
}
@keyframes tvc-toast-in { from { opacity: 0; transform: translate(-50%, 12px); } to { opacity: 1; transform: translate(-50%, 0); } }
#notification-output:empty {
    display: none !important;
    padding: 0 !important;
}

/* ======================================================================
   THEME TOGGLE — a proper sliding switch, driven purely by :has() on the
   real checkbox state so no extra callback/JS is needed. #theme-toggle is
   the div dcc.Checklist renders; it wraps a single <label><input></label>.
   ====================================================================== */
#theme-toggle {
    position: relative;
}
#theme-toggle label {
    position: absolute;
    inset: 0;
    display: block;
    margin: 0;
    border-radius: 999px;
    cursor: pointer;
    background: linear-gradient(180deg, #d7dbe0, #c6cbd1);
    box-shadow: inset 0 1px 2px rgba(0,0,0,0.15);
    transition: background 0.3s ease;
}
#theme-toggle input[type="checkbox"] {
    position: absolute;
    inset: 0;
    opacity: 0;
    margin: 0;
    width: 100%;
    height: 100%;
    cursor: pointer;
    z-index: 3;
}
#theme-toggle::before,
#theme-toggle::after {
    content: "";
    position: absolute;
    top: 50%;
    transform: translateY(-50%);
    font-size: 10px;
    line-height: 1;
    z-index: 1;
    pointer-events: none;
}
#theme-toggle::before {
    content: "☀";
    left: 6px;
    opacity: 0.75;
}
#theme-toggle::after {
    content: "🌙";
    right: 5px;
    opacity: 0.9;
}
#theme-toggle label::after {
    content: "";
    position: absolute;
    top: 3px;
    left: 3px;
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: #ffffff;
    box-shadow: 0 2px 4px rgba(0,0,0,0.35);
    transition: transform 0.3s cubic-bezier(.4,0,.2,1), background 0.3s ease;
    z-index: 2;
}
#theme-toggle label:has(input:checked) {
    background: linear-gradient(180deg, #565f95, #33395c);
    box-shadow: inset 0 1px 2px rgba(0,0,0,0.4);
}
#theme-toggle label:has(input:checked)::after {
    transform: translateX(22px);
    background: #1c1e26;
}

/* ======================================================================
   DARK MODE — cascades from the real toggle state via :has(), so every
   Bootstrap / Dash-core component gets themed without extra callbacks.
   ====================================================================== */
body:has(#theme-toggle input:checked) {
    background-color: #0B0E14;
    color-scheme: dark;
}

/* Cards (search / episodes / upcoming / genre / box office / tv shows) */
body:has(#theme-toggle input:checked) .card {
    background-color: #131823 !important;
    border-color: #252D3D !important;
    color: #E6E9EF;
}
body:has(#theme-toggle input:checked) .card-header {
    background-color: #1A2030 !important;
    border-color: #252D3D !important;
    color: #E6E9EF;
}
body:has(#theme-toggle input:checked) .card-header button {
    color: #E6E9EF !important;
}
body:has(#theme-toggle input:checked) .card-body {
    background-color: transparent;
    color: #E6E9EF;
}
.card-header button:hover {
    background-color: rgba(127,127,127,0.10);
    border-radius: 4px;
}

/* Plain text inputs / number inputs that don't already set an explicit
   background inline (search boxes, day-range inputs, etc.) */
body:has(#theme-toggle input:checked) input[type="text"],
body:has(#theme-toggle input:checked) input[type="number"],
body:has(#theme-toggle input:checked) input[type="search"] {
    background-color: rgba(255,255,255,0.06) !important;
    color: #E6E9EF !important;
    border-color: rgba(255,255,255,0.2) !important;
}
body:has(#theme-toggle input:checked) input[type="text"]::placeholder,
body:has(#theme-toggle input:checked) input[type="number"]::placeholder {
    color: rgba(239,233,225,0.45) !important;
}
body:has(#theme-toggle input:checked) input:focus,
body:has(#theme-toggle input:checked) .Select-control:focus-within {
    outline-color: #8B85FF;
}

/* Nav buttons, day-range inputs, results containers, toggle chip — these
   carry solid inline light-mode colors by default, so override explicitly
   by id when dark mode is on */
body:has(#theme-toggle input:checked) #previous-month,
body:has(#theme-toggle input:checked) #next-month {
    background-color: #1A2030 !important;
    border-color: #252D3D !important;
    color: #E6E9EF !important;
    box-shadow: none !important;
}
body:has(#theme-toggle input:checked) #previous-days-input,
body:has(#theme-toggle input:checked) #ahead-days-input {
    background-color: #1A2030 !important;
    border-color: #252D3D !important;
    color: #E6E9EF !important;
}
body:has(#theme-toggle input:checked) #movie-box-office-container,
body:has(#theme-toggle input:checked) #tvshow-results-container {
    background-color: #131823 !important;
    border-color: #252D3D !important;
}
body:has(#theme-toggle input:checked) #theme-toggle-wrap {
    background-color: rgba(255,255,255,0.08) !important;
    border-color: rgba(255,255,255,0.25) !important;
    box-shadow: 0 2px 10px rgba(0,0,0,0.3) !important;
}

/* react-select based dcc.Dropdown */
body:has(#theme-toggle input:checked) .Select-control {
    background-color: #1A2030 !important;
    border-color: #252D3D !important;
    color: #E6E9EF !important;
}
body:has(#theme-toggle input:checked) .Select-placeholder,
body:has(#theme-toggle input:checked) .Select--single > .Select-control .Select-value .Select-value-label,
body:has(#theme-toggle input:checked) .Select-input > input {
    color: #E6E9EF !important;
}
body:has(#theme-toggle input:checked) .Select-menu-outer {
    background-color: #1A2030 !important;
    border-color: #252D3D !important;
    color: #E6E9EF !important;
}
body:has(#theme-toggle input:checked) .Select-option {
    background-color: #1A2030 !important;
    color: #E6E9EF !important;
}
body:has(#theme-toggle input:checked) .Select-option.is-focused {
    background-color: #232B3C !important;
}
body:has(#theme-toggle input:checked) .Select-arrow {
    border-color: #E6E9EF transparent transparent !important;
}

/* dcc.Tabs */
body:has(#theme-toggle input:checked) .tab {
    background-color: #131823 !important;
    color: #A3ACBF !important;
    border-color: #252D3D !important;
}
body:has(#theme-toggle input:checked) .tab--selected {
    background-color: #1A2030 !important;
    color: #E6E9EF !important;
    border-color: #8B85FF !important;
}

/* Modals (dbc.Modal portals to <body>, so this still applies) */
body:has(#theme-toggle input:checked) .modal-content {
    background-color: #131823 !important;
    color: #E6E9EF;
    border-color: #252D3D;
}
body:has(#theme-toggle input:checked) .modal-header,
body:has(#theme-toggle input:checked) .modal-footer {
    border-color: #252D3D !important;
}
body:has(#theme-toggle input:checked) .modal-title {
    color: #E6E9EF;
}
body:has(#theme-toggle input:checked) .btn-close {
    filter: invert(1) grayscale(1) brightness(1.4);
}

/* Scrollbars */
body:has(#theme-toggle input:checked) ::-webkit-scrollbar {
    width: 10px;
    height: 10px;
}
body:has(#theme-toggle input:checked) ::-webkit-scrollbar-track {
    background: transparent;
}
body:has(#theme-toggle input:checked) ::-webkit-scrollbar-thumb {
    background-color: #33364a;
    border-radius: 999px;
}
body:has(#theme-toggle input:checked) ::-webkit-scrollbar-thumb:hover {
    background-color: #444867;
}

/* Misc chrome: horizontal rules, links */
body:has(#theme-toggle input:checked) hr {
    border-color: #252D3D;
}
body:has(#theme-toggle input:checked) a {
    color: #8B85FF;
}

/* dash_table.DataTable fallback (only applies where a cell doesn't already
   set its own inline background/color) */
body:has(#theme-toggle input:checked) .dash-spreadsheet-container,
body:has(#theme-toggle input:checked) .dash-spreadsheet-inner table {
    background-color: #131823;
    color: #E6E9EF;
}
body:has(#theme-toggle input:checked) .dash-spreadsheet-inner th {
    background-color: #1A2030 !important;
    color: #E6E9EF !important;
    border-color: #252D3D !important;
}
body:has(#theme-toggle input:checked) .dash-spreadsheet-inner td {
    border-color: #252D3D !important;
}

/* ======================================================================
   DESIGN LAYER
   ----------------------------------------------------------------------
   Appended last so it wins on the properties it restyles. Everything above
   (tooltips, the theme toggle, the dark-mode cascade) is untouched and
   still authoritative for colour.

   Why `!important` appears here at all: the Python layer sets many of these
   properties as INLINE styles (style={...} on a component), and inline
   always beats a stylesheet rule. It is scoped to only the specific
   properties being restyled — never a blanket override — so the dark-mode
   rules above continue to control background and text colour.

   To remove this entire redesign, delete from this banner to the end of
   this stylesheet. Nothing else depends on it.
   ====================================================================== */

/* --- Typography -------------------------------------------------------
   A real UI font stack instead of the browser default. This single change
   does more for "looks professional" than any amount of colour work —
   Bootstrap's default falls back to Times-ish serif in some browsers. */
body, button, input, select, textarea, .card, .card-header, .card-body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
                 "Helvetica Neue", Arial, sans-serif !important;
    -webkit-font-smoothing: antialiased;
    -moz-osx-font-smoothing: grayscale;
}
body {
    font-feature-settings: "tnum";   /* tabular numerals: dates/counts align */
}

/* --- Cards: depth and consistent geometry -----------------------------
   The panels read flat because every card used the same 1px border and no
   shadow. A soft two-layer shadow (tight contact + broad ambient) is what
   makes a surface look lifted rather than drawn on. */
.card {
    border-radius: 10px !important;
    border: 1px solid rgba(0,0,0,0.07) !important;
    box-shadow: 0 1px 2px rgba(16,24,40,0.04),
                0 4px 12px rgba(16,24,40,0.06) !important;
    overflow: hidden;                 /* keeps the header inside the radius */
    transition: box-shadow 0.2s ease, transform 0.2s ease;
}
.card:hover {
    box-shadow: 0 1px 2px rgba(16,24,40,0.06),
                0 8px 20px rgba(16,24,40,0.10) !important;
}
.card-header {
    border-bottom: 1px solid rgba(0,0,0,0.06) !important;
    /* Compact: with nine panels in the sidebar, tall headers ate the screen
       (was 2px 4px around a 10px-padded button, ~44px per header). */
    padding: 0 4px !important;
    background-clip: padding-box;
}
/* Panel titles: smaller, spaced, uppercase — the standard "section label"
   treatment that separates a header from body text at a glance. */
.card-header button {
    font-size: 13px !important;
    font-weight: 650 !important;
    letter-spacing: 0.02em !important;
    padding: 5px 10px !important;
    line-height: 18px !important;
    width: 100%;
    text-align: left;
    transition: background-color 0.15s ease;
}

/* --- Dark mode: shadows must invert -----------------------------------
   A dark-on-dark shadow is invisible; depth in dark UI comes from a
   lighter border plus a deeper shadow, not the same shadow reused. */
body:has(#theme-toggle input:checked) .card {
    border-color: rgba(255,255,255,0.07) !important;
    box-shadow: 0 1px 2px rgba(0,0,0,0.35),
                0 6px 18px rgba(0,0,0,0.30) !important;
}
body:has(#theme-toggle input:checked) .card:hover {
    box-shadow: 0 1px 2px rgba(0,0,0,0.40),
                0 10px 28px rgba(0,0,0,0.45) !important;
    border-color: rgba(255,255,255,0.11) !important;
}
body:has(#theme-toggle input:checked) .card-header {
    border-bottom-color: rgba(255,255,255,0.06) !important;
}

/* --- Buttons: consistent, tactile ------------------------------------- */
button {
    border-radius: 7px !important;
    font-weight: 600 !important;
    letter-spacing: 0.01em;
    transition: filter 0.15s ease, transform 0.08s ease, box-shadow 0.15s ease;
}
button:hover:not(:disabled) {
    filter: brightness(1.06);
}
button:active:not(:disabled) {
    transform: translateY(1px);      /* physical "press" feedback */
    filter: brightness(0.96);
}
button:focus-visible {
    outline: 2px solid #4c8dff;
    outline-offset: 2px;
}

/* --- Inputs ----------------------------------------------------------- */
input[type="text"], input[type="number"], input[type="search"], textarea {
    border-radius: 7px !important;
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
input[type="text"]:focus, input[type="number"]:focus,
input[type="search"]:focus, textarea:focus {
    outline: none;
    border-color: #4c8dff !important;
    box-shadow: 0 0 0 3px rgba(76,141,255,0.16) !important;
}
body:has(#theme-toggle input:checked) input[type="text"],
body:has(#theme-toggle input:checked) input[type="number"],
body:has(#theme-toggle input:checked) input[type="search"] {
    background-color: #0F131C !important;
    border-color: #252D3D !important;
    color: #E6E9EF !important;
}

/* --- Scrollbars -------------------------------------------------------
   Default chrome scrollbars are the single most "unfinished" looking part
   of a dense dashboard. */
* {
    scrollbar-width: thin;
    scrollbar-color: rgba(140,145,160,0.45) transparent;
}
*::-webkit-scrollbar { width: 9px; height: 9px; }
*::-webkit-scrollbar-track { background: transparent; }
*::-webkit-scrollbar-thumb {
    background-color: rgba(140,145,160,0.40);
    border-radius: 6px;
    border: 2px solid transparent;
    background-clip: content-box;
}
*::-webkit-scrollbar-thumb:hover {
    background-color: rgba(140,145,160,0.65);
    background-clip: content-box;
}

/* --- Modals ----------------------------------------------------------- */
.modal-content {
    border-radius: 12px !important;
    border: none !important;
    box-shadow: 0 20px 60px rgba(16,24,40,0.28) !important;
}
body:has(#theme-toggle input:checked) .modal-content {
    box-shadow: 0 20px 60px rgba(0,0,0,0.65) !important;
}

/* --- Links ------------------------------------------------------------ */
a { text-decoration: none; transition: opacity 0.15s ease; }
a:hover { opacity: 0.78; }

/* --- Motion: respect the OS setting ----------------------------------
   Anyone who has asked their system to reduce motion should not get
   hover-lifts and transitions. */
@media (prefers-reduced-motion: reduce) {
    *, *::before, *::after {
        animation-duration: 0.001ms !important;
        transition-duration: 0.001ms !important;
    }
    .card:hover { transform: none !important; }
}
</style>
"""

#: The 2026-12 redesign: one token set (CSS variables) that flips with the
#: dark-mode toggle, and every surface — page, panels, calendar tiles,
#: toolbar, inputs — drawn from it. Python-side inline styles can use the same
#: variables (``var(--tvc-accent-solid)``) so they follow the theme with no
#: callback. Hex values mirror constants.py.
DESIGN_TOKENS_CSS: Final[str] = """
/* ======================================================================
   DESIGN TOKENS
   ====================================================================== */
:root {
    --tvc-page: #EEF1F5;
    --tvc-surface: #FFFFFF;
    --tvc-surface-2: #F7F8FA;
    --tvc-surface-3: #EEF1F5;
    --tvc-border: #E3E7ED;
    --tvc-border-strong: #CDD3DC;
    --tvc-text: #111827;
    --tvc-text-2: #475467;
    --tvc-text-3: #8A94A6;
    --tvc-accent: #4F46E5;
    --tvc-accent-solid: #4F46E5;
    --tvc-accent-hover: #4338CA;
    --tvc-accent-soft: #EEF0FF;
    --tvc-accent-ring: rgba(79,70,229,0.22);
    --tvc-success: #15803D;
    --tvc-new: #E11D48;
    --tvc-tv: #3B82F6;
    --tvc-movie: #F59E0B;
    --tvc-anime: #EC4899;
    --tvc-game: #8B5CF6;
    --tvc-tooltip-bg: #111827;
    --tvc-shadow-sm: 0 1px 2px rgba(16,24,40,0.05);
    --tvc-shadow-md: 0 1px 2px rgba(16,24,40,0.04), 0 4px 14px rgba(16,24,40,0.07);
}
body:has(#theme-toggle input:checked) {
    --tvc-page: #0B0E14;
    --tvc-surface: #131823;
    --tvc-surface-2: #171D2A;
    --tvc-surface-3: #1D2433;
    --tvc-border: #252D3D;
    --tvc-border-strong: #343F55;
    --tvc-text: #E6E9EF;
    --tvc-text-2: #A3ACBF;
    --tvc-text-3: #6B7489;
    --tvc-accent: #8B85FF;
    --tvc-accent-solid: #6366F1;
    --tvc-accent-hover: #7C7FF5;
    --tvc-accent-soft: rgba(99,102,241,0.14);
    --tvc-accent-ring: rgba(139,133,255,0.32);
    --tvc-success: #4ADE80;
    --tvc-new: #FB7185;
    --tvc-tv: #60A5FA;
    --tvc-movie: #FBBF24;
    --tvc-anime: #F472B6;
    --tvc-game: #A78BFA;
    --tvc-tooltip-bg: #2A3243;
    --tvc-shadow-sm: 0 1px 2px rgba(0,0,0,0.35);
    --tvc-shadow-md: 0 1px 2px rgba(0,0,0,0.35), 0 6px 18px rgba(0,0,0,0.30);
}
html, body { background-color: var(--tvc-page); color: var(--tvc-text); }

/* ======================================================================
   CALENDAR — rounded day tiles with gaps, type-coloured event chips
   ====================================================================== */
#calendar-grid {
    border-collapse: separate !important;
    border-spacing: 6px !important;
    table-layout: fixed !important;   /* seven equal columns */
}
/* The cells carry an inline name-length width (from the old auto layout);
   with a fixed layout that would force every column to it, so let the
   table split its width evenly instead. */
#calendar-grid th.tvc-cal-head,
#calendar-grid td.tvc-day { width: auto !important; }
#calendar-grid th.tvc-cal-head {
    padding: 0 10px 2px !important;
    text-align: left;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--tvc-text-3);
    background: transparent;
}
#calendar-grid td.tvc-day {
    padding: 0 !important;
    vertical-align: top;
    background-color: var(--tvc-surface);
    border: 1px solid var(--tvc-border);
    border-radius: 12px;
    box-shadow: var(--tvc-shadow-sm);
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
#calendar-grid td.tvc-day:hover {
    border-color: var(--tvc-border-strong);
    box-shadow: var(--tvc-shadow-md);
}
#calendar-grid td.tvc-day--weekend { background-color: var(--tvc-surface-2); }
#calendar-grid td.tvc-day--blank,
#calendar-grid td.tvc-day--blank:hover {
    background: transparent;
    border-color: transparent;
    box-shadow: none;
}
#calendar-grid td.tvc-day--today,
#calendar-grid td.tvc-day--today:hover {
    background-color: var(--tvc-accent-soft);
    border-color: var(--tvc-accent);
    box-shadow: 0 0 0 1px var(--tvc-accent), var(--tvc-shadow-md);
}
.tvc-day-inner {
    position: relative;
    min-height: 98px;
    padding: 6px 7px 8px;
}
.tvc-day-num {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 24px;
    height: 24px;
    padding: 0 6px;
    margin-bottom: 4px;
    border-radius: 999px;
    font-size: 13px;
    font-weight: 650;
    color: var(--tvc-text-2);
    cursor: pointer;
    user-select: none;
    transition: background-color 0.15s ease, color 0.15s ease;
}
.tvc-day-num:hover { background-color: var(--tvc-surface-3); color: var(--tvc-text); }
.tvc-day--past .tvc-day-num { color: var(--tvc-text-3); }
.tvc-day--today .tvc-day-num,
.tvc-day--today .tvc-day-num:hover {
    background-color: var(--tvc-accent-solid);
    color: #FFFFFF;
}
.tvc-day-events { display: flex; flex-direction: column; gap: 3px; }

.tvc-ev--tv    { --tvc-ev: var(--tvc-tv); }
.tvc-ev--movie { --tvc-ev: var(--tvc-movie); }
.tvc-ev--anime { --tvc-ev: var(--tvc-anime); }
.tvc-ev--game  { --tvc-ev: var(--tvc-game); }
.tvc-ev {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    padding: 3px 6px 3px 6px;
    border-left: 3px solid var(--tvc-ev);
    border-radius: 4px 7px 7px 4px;
    background-color: color-mix(in srgb, var(--tvc-ev) 11%, transparent);
    font-size: 13px;
    line-height: 18px;
    transition: background-color 0.15s ease;
}
.tvc-ev:hover { background-color: color-mix(in srgb, var(--tvc-ev) 19%, transparent); }
.tvc-ev-check { display: inline-flex; flex-shrink: 0; }
.tvc-ev-check label { display: inline-flex; margin: 0; }
.tvc-ev-check input[type="checkbox"] {
    width: 14px;
    height: 14px;
    margin: 0;
    cursor: pointer;
    accent-color: var(--tvc-accent-solid);
}
.tvc-ev-body {
    display: inline-flex !important;
    align-items: center;
    flex-wrap: wrap;
    gap: 2px 5px;
    min-width: 0;
}
#calendar-grid .tvc-ev-name,
#calendar-grid .tvc-ev-name:hover {
    color: var(--tvc-text) !important;
    font-weight: 550;
    text-decoration: none;
    overflow-wrap: anywhere;
}
#calendar-grid .tvc-ev-name:hover { text-decoration: underline; text-underline-offset: 2px; opacity: 1; }
#calendar-grid .tvc-ev--game .tvc-ev-name { font-size: 12px; font-weight: 650; }
/* Watched: fade the chip (live, straight from the checkbox state) */
.tvc-ev:has(.tvc-ev-check input:checked) { background-color: transparent; }
.tvc-ev:has(.tvc-ev-check input:checked) .tvc-ev-name { opacity: 0.55; }
.tvc-ev-new {
    display: inline-block;
    padding: 0 5px;
    border-radius: 999px;
    background-color: var(--tvc-new);
    color: #FFFFFF;
    font-size: 9.5px;
    font-weight: 800;
    letter-spacing: 0.07em;
    line-height: 15px;
}

/* Hover tooltips (episode labels etc.) */
.dash-tooltip-content {
    background-color: var(--tvc-tooltip-bg) !important;
    color: #F9FAFB !important;
    font-size: 12px !important;
    font-weight: 600 !important;
    padding: 4px 9px !important;
    border-radius: 7px !important;
    box-shadow: 0 6px 18px rgba(16,24,40,0.22);
}

/* ======================================================================
   TOOLBAR (floating icon buttons over the calendar)
   ====================================================================== */
#right-panel > button[id$="-btn"] {
    width: 32px !important;
    height: 32px !important;
    padding: 0 !important;
    display: inline-flex !important;
    align-items: center;
    justify-content: center;
    font-size: 15px !important;
    line-height: 1 !important;
    color: var(--tvc-text) !important;
    background: var(--tvc-surface) !important;
    border: 1px solid var(--tvc-border) !important;
    border-radius: 10px !important;
    box-shadow: var(--tvc-shadow-md) !important;
    transition: border-color 0.15s ease, transform 0.15s ease, box-shadow 0.15s ease !important;
}
#right-panel > button[id$="-btn"]:hover {
    border-color: var(--tvc-accent) !important;
    transform: translateY(-1px);
    filter: none;
}

/* ======================================================================
   MONTH NAV + HEADER CONTROLS
   ====================================================================== */
#previous-month, #next-month {
    padding: 6px 14px !important;
    font-size: 14px !important;
    color: var(--tvc-text) !important;
    background-color: var(--tvc-surface) !important;
    border: 1px solid var(--tvc-border) !important;
    border-radius: 9px !important;
    box-shadow: var(--tvc-shadow-sm) !important;
}
#previous-month:hover, #next-month:hover { border-color: var(--tvc-accent) !important; }
#month-title {
    font-size: 24px !important;
    font-weight: 750 !important;
    letter-spacing: -0.015em;
    color: var(--tvc-text);
}
#refresh-updatable-button {
    padding: 6px 12px !important;
    font-size: 13px !important;
    color: #FFFFFF !important;
    background-color: var(--tvc-accent-solid) !important;
    border: none !important;
    border-radius: 9px !important;
}
#refresh-updatable-button:hover { background-color: var(--tvc-accent-hover) !important; filter: none; }
#theme-toggle-wrap {
    background-color: var(--tvc-surface) !important;
    border: 1px solid var(--tvc-border) !important;
    box-shadow: var(--tvc-shadow-sm) !important;
}
#theme-toggle label:has(input:checked) { background: var(--tvc-accent-solid); }
/* The header always shows now; the calendar's top gap lives in page_flip.py. */

/* ======================================================================
   PANELS, INPUTS, BUTTONS
   ====================================================================== */
.card { background-color: var(--tvc-surface) !important; }
.card-header {
    background-color: var(--tvc-surface) !important;
    border-bottom-color: var(--tvc-border) !important;
}
.card-header button { color: var(--tvc-text) !important; }
.card-header button:hover { background-color: var(--tvc-surface-3) !important; filter: none; }
input[type="text"], input[type="number"], input[type="search"] {
    background-color: var(--tvc-surface) !important;
    color: var(--tvc-text) !important;
    border: 1px solid var(--tvc-border-strong) !important;
}
input::placeholder { color: var(--tvc-text-3) !important; }
input[type="text"]:focus, input[type="number"]:focus, input[type="search"]:focus {
    border-color: var(--tvc-accent) !important;
    box-shadow: 0 0 0 3px var(--tvc-accent-ring) !important;
}
input[type="checkbox"], input[type="radio"] { accent-color: var(--tvc-accent-solid); }

/* ======================================================================
   THEME-ADAPTIVE WIDGETS — rendered once (light classes), recoloured here,
   so switching theme never waits on a server callback.
   ====================================================================== */
.tvc-upc-card-light, .tvc-upc-card-dark { color: var(--tvc-text) !important; }
body:has(#theme-toggle input:checked) .tvc-pb-rail-light { background-color: #2A3243; }
body:has(#theme-toggle input:checked) .tvc-pb-ghost-light { background-color: #4A5568; }
body:has(#theme-toggle input:checked) .tvc-pb-label-light { color: #A3ACBF; }

/* Network wordmarks (HBO, TV TOKYO, AMC…) are often black on transparent and
   vanish on a dark card: give every logo a light chip in dark mode. Colour
   logos read fine on it too. */
body:has(#theme-toggle input:checked) .tvc-network-img {
    background-color: #F3F4F6;
    padding: 2px 5px;
    border-radius: 5px;
    box-sizing: content-box;
}
/* Filter tiles (networks, studios, franchises): several are black badges
   (HBO, AMC, FX, Netflix, Star Wars) that merge into a dark panel — a faint
   light outline keeps their shape visible. */
body:has(#theme-toggle input:checked) [id^="network-icon-"],
body:has(#theme-toggle input:checked) [id^="studio-icon-"],
body:has(#theme-toggle input:checked) [id$="-icon-genre"],
body:has(#theme-toggle input:checked) [id$="-icon-box-office"],
body:has(#theme-toggle input:checked) [id$="-icon-home"] {
    box-shadow: 0 0 0 1px rgba(255,255,255,0.22);
    border-radius: 6px;
}
button:focus-visible { outline-color: var(--tvc-accent) !important; }
body:has(#theme-toggle input:checked) a { color: var(--tvc-accent); }
/* Bottom-right toast stack (new seasons + moved dates): the column positions
   the toasts, so each toast's own fixed position is neutralised here. */
#toast-stack {
    position: fixed;
    right: 18px;
    bottom: 18px;
    z-index: 11000;
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 10px;
    pointer-events: none;           /* the empty column never blocks clicks */
}
#toast-stack > .toast {
    position: static !important;
    pointer-events: auto;
    margin: 0 !important;
}
#toast-stack .toast-header .btn-close { filter: invert(1) grayscale(1) brightness(2); }
/* A pop-up window (🌸, 🕹️, stats…) covers the corner where toasts sit: step
   them aside while one is open so they never hide its buttons. */
body.modal-open #toast-stack { visibility: hidden; }
/* Set for one frame by THEME_SWITCH_SCRIPT: hover/focus transitions would
   otherwise fade borders and backgrounds while the theme flips. */
html.tvc-theme-switching *:not(#theme-toggle label),
html.tvc-theme-switching *:not(#theme-toggle label)::before,
html.tvc-theme-switching *:not(#theme-toggle label)::after { transition: none !important; }

/* 🎮 Steam Wishlist panel */
.tvc-steam-options input[type="checkbox"] { accent-color: var(--tvc-accent-solid); margin: 0; }
.tvc-steam-options label { color: var(--tvc-text-2); }
.tvc-steam-mini-btn {
  border: 1px solid var(--tvc-border-strong); background: var(--tvc-surface);
  color: var(--tvc-text); border-radius: 7px; padding: 2px 9px; font-size: 12px;
  line-height: 1.6; cursor: pointer;
}
.tvc-steam-mini-btn:hover { background: var(--tvc-surface-2); }
.tvc-steam-card { transition: border-color .15s ease; }
.tvc-steam-card:hover { border-color: var(--tvc-border-strong) !important; }

/* 🌸 Anime Season Chart */
#mal-season-modal .modal-content { background: var(--tvc-surface); color: var(--tvc-text);
  border: 1px solid var(--tvc-border); border-radius: 14px; overflow: hidden; }
#mal-season-modal .modal-header, #mal-season-modal .modal-footer {
  background: var(--tvc-surface); border-color: var(--tvc-border) !important; }
#mal-season-modal .modal-body { background: var(--tvc-surface-2) !important; }
#mal-season-modal .modal-title { color: var(--tvc-text) !important; font-weight: 700; }
#mal-season-modal .btn-close { filter: var(--tvc-close-filter, none); }
#mal-season-modal .nav-tabs { border-color: var(--tvc-border) !important; }
#mal-season-modal .nav-tabs .nav-link { color: var(--tvc-text-2) !important; border: none;
  border-bottom: 2px solid transparent; background: transparent; }
#mal-season-modal .nav-tabs .nav-link.active { color: var(--tvc-accent) !important;
  border-bottom-color: var(--tvc-accent); }
/* 🎬 Movie & TV radar: the same window */
#screen-radar-modal .modal-content { background: var(--tvc-surface); color: var(--tvc-text);
  border: 1px solid var(--tvc-border); border-radius: 14px; overflow: hidden; }
#screen-radar-modal .modal-header, #screen-radar-modal .modal-footer {
  background: var(--tvc-surface); border-color: var(--tvc-border) !important; }
#screen-radar-modal .modal-body { background: var(--tvc-surface-2) !important; }
#screen-radar-modal .modal-title { color: var(--tvc-text) !important; font-weight: 700; }
#screen-radar-modal .btn-close { filter: var(--tvc-close-filter, none); }
body:has(#theme-toggle input:checked) #screen-radar-modal .btn-close { filter: invert(1); }
.tvc-anime-controls { display: flex; flex-wrap: wrap; gap: 8px 18px; align-items: center;
  margin-bottom: 4px; font-size: 13px; color: var(--tvc-text-2); }
.tvc-anime-controls label { display: inline-flex; align-items: center; gap: 4px; margin: 0 10px 0 0;
  cursor: pointer; color: var(--tvc-text); }
.tvc-anime-controls input { accent-color: var(--tvc-accent-solid); }
.tvc-anime-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
  gap: 12px; padding-top: 14px; }
.tvc-anime-card { position: relative; display: flex; gap: 12px; padding: 10px;
  background: var(--tvc-surface); border: 1px solid var(--tvc-border); border-radius: 12px;
  box-shadow: 0 1px 3px rgba(0,0,0,.08); transition: border-color .15s ease, transform .15s ease; }
.tvc-anime-card:hover { border-color: var(--tvc-border-strong); transform: translateY(-1px); }
.tvc-anime-card--tracked { border-color: rgba(46,160,67,.55); }
.tvc-anime-poster { width: 92px; height: 132px; object-fit: cover; border-radius: 8px; flex-shrink: 0;
  background: var(--tvc-surface-3); }
.tvc-anime-poster--empty { display: flex; align-items: center; justify-content: center; font-size: 32px; }
.tvc-anime-body { display: flex; flex-direction: column; gap: 3px; min-width: 0; flex: 1; }
.tvc-anime-title { font-weight: 700; font-size: 14.5px; line-height: 1.25; color: var(--tvc-text) !important;
  text-decoration: none; padding-right: 26px; display: -webkit-box; -webkit-line-clamp: 2;
  -webkit-box-orient: vertical; overflow: hidden; }
.tvc-anime-title:hover { color: var(--tvc-accent) !important; }
.tvc-anime-meta { font-size: 12px; color: var(--tvc-text-2); }
.tvc-anime-when { font-size: 12.5px; color: var(--tvc-accent); font-weight: 600; }
.tvc-anime-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 1px; }
.tvc-anime-score { font-size: 12px; color: var(--tvc-text-2); }
.tvc-anime-genres { display: flex; gap: 4px; flex-wrap: wrap; }
.tvc-anime-genre { font-size: 10.5px; padding: 1px 7px; border-radius: 999px;
  background: var(--tvc-surface-3); color: var(--tvc-text-2); }
.tvc-anime-synopsis { font-size: 12px; color: var(--tvc-text-2); line-height: 1.35;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.tvc-anime-add { position: absolute; top: 6px; right: 8px; cursor: pointer; font-size: 18px;
  color: #4CAF50; transition: transform .15s ease; }
.tvc-anime-add:hover { transform: scale(1.2); }
/* 🔜 countdown, 🔗 sequel and ▶ trailer pills; the Coming-up timeline */
.tvc-anime-soon { font-size: 11.5px; font-weight: 700; padding: 1px 8px; border-radius: 999px;
  background: rgba(139,133,255,.16); color: var(--tvc-accent); white-space: nowrap; }
.tvc-anime-sequel { font-size: 11px; font-weight: 600; padding: 1px 7px; border-radius: 999px;
  background: var(--tvc-surface-3); color: var(--tvc-text-2); max-width: 100%; overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap; }
.tvc-anime-sequel--yours { background: rgba(245,158,11,.18); color: #B45309; }
body:has(#theme-toggle input:checked) .tvc-anime-sequel--yours { color: #FBBF24; }
.tvc-anime-trailer { font-size: 11.5px; font-weight: 700; padding: 1px 8px; border-radius: 999px;
  background: #e5484d; color: #fff !important; text-decoration: none; white-space: nowrap; }
.tvc-anime-trailer:hover { filter: brightness(1.1); }
.tvc-anime-card--yours { border-color: rgba(245,158,11,.7); box-shadow: 0 0 0 2px rgba(245,158,11,.15); }
.tvc-anime-summary { margin-top: 12px; font-size: 13px; font-weight: 600; color: var(--tvc-text-2); }
.tvc-anime-week { display: flex; align-items: center; gap: 8px; margin-top: 16px; padding-bottom: 4px;
  font-size: 13px; font-weight: 800; letter-spacing: .3px; text-transform: uppercase; color: var(--tvc-text);
  border-bottom: 1px solid var(--tvc-border); }
.tvc-anime-week + .tvc-anime-grid { padding-top: 10px; }
.tvc-anime-n { font-size: 11px; font-weight: 700; padding: 0 7px; border-radius: 999px;
  background: var(--tvc-surface-3); color: var(--tvc-text-2); }
body:has(#theme-toggle input:checked) #mal-season-modal .btn-close { filter: invert(1); }

/* 📡 Anime radar (ui/anime_radar.py) */
.tvc-radar { padding-top: 4px; }
.tvc-radar-warn { margin-top: 10px; font-size: 12.5px; color: #B45309; background: rgba(245,158,11,.12);
  border-radius: 8px; padding: 6px 10px; }
.tvc-radar-section { margin-top: 20px; }
.tvc-radar-head { display: flex; align-items: baseline; gap: 8px; padding-bottom: 6px; margin-bottom: 10px;
  border-bottom: 1px solid var(--tvc-border); font-size: 13.5px; font-weight: 800; letter-spacing: .3px;
  text-transform: uppercase; color: var(--tvc-text); }
.tvc-radar-hint { font-size: 11.5px; font-weight: 500; letter-spacing: 0; text-transform: none;
  color: var(--tvc-text-faint, var(--tvc-text-2)); margin-left: auto; }
.tvc-radar-cols { display: grid; grid-template-columns: minmax(0, 1fr) 330px; gap: 22px; align-items: start; }
.tvc-radar-cols .tvc-radar-section { margin-top: 20px; }
@media (max-width: 1000px) { .tvc-radar-cols { grid-template-columns: 1fr; } }

/* ⭐ spotlight */
.tvc-spot { position: relative; display: flex; gap: 20px; margin-top: 12px; padding: 20px; border-radius: 16px;
  overflow: hidden; min-height: 250px; color: #fff; background: #111827; box-shadow: 0 8px 30px rgba(0,0,0,.25); }
.tvc-spot-bg { position: absolute; inset: 0; background-size: cover; background-position: center;
  filter: blur(2px) saturate(1.15); transform: scale(1.06); }
.tvc-spot-shade { position: absolute; inset: 0;
  background: linear-gradient(90deg, rgba(10,12,24,.94) 0%, rgba(10,12,24,.82) 45%, rgba(10,12,24,.45) 100%); }
.tvc-spot-poster { position: relative; width: 150px; height: 214px; object-fit: cover; border-radius: 12px;
  box-shadow: 0 10px 28px rgba(0,0,0,.5); flex-shrink: 0; transition: transform .2s ease; }
.tvc-spot-poster:hover { transform: translateY(-3px) rotate(-1deg); }
.tvc-spot-body { position: relative; display: flex; flex-direction: column; gap: 6px; min-width: 0; flex: 1; }
.tvc-spot-tags { display: flex; gap: 8px; flex-wrap: wrap; }
.tvc-spot-label { font-size: 11.5px; font-weight: 800; letter-spacing: .4px; text-transform: uppercase;
  padding: 2px 10px; border-radius: 999px; background: linear-gradient(90deg, #F59E0B, #EF4444); color: #fff; }
.tvc-spot-kind { font-size: 11.5px; font-weight: 700; padding: 2px 10px; border-radius: 999px;
  background: rgba(255,255,255,.16); color: #fff; }
.tvc-spot-title { font-size: 26px; font-weight: 850; line-height: 1.15; color: #fff !important; text-decoration: none;
  letter-spacing: -.01em; text-shadow: 0 2px 12px rgba(0,0,0,.4); }
.tvc-spot-title:hover { text-decoration: underline; }
.tvc-spot-alt { font-size: 12.5px; color: rgba(255,255,255,.65); margin-top: -4px; }
.tvc-spot-when { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; font-size: 13.5px;
  color: rgba(255,255,255,.9); }
.tvc-spot-when b { color: #FDE68A; }
.tvc-spot-after { font-size: 12.5px; color: #FCD34D; font-weight: 650; }
.tvc-spot-text { font-size: 13px; line-height: 1.45; color: rgba(255,255,255,.78); max-width: 760px;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.tvc-spot-actions { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-top: auto; padding-top: 6px; }
.tvc-spot-btn { font-size: 13px; font-weight: 700; padding: 6px 14px; border-radius: 999px; text-decoration: none;
  background: rgba(255,255,255,.14); color: #fff !important; border: 1px solid rgba(255,255,255,.22); }
.tvc-spot-btn:hover { background: rgba(255,255,255,.24); }
.tvc-spot-btn--red { background: #E5484D; border-color: #E5484D; }
.tvc-spot-btn--red:hover { background: #F2555A; }
/* No official trailer yet: a quiet label, not a button */
.tvc-spot-btn--none, .tvc-spot-btn--none:hover { background: transparent; border-style: dashed;
  color: rgba(255,255,255,.6) !important; font-weight: 600; cursor: help; }
.tvc-anime-trailer.tvc-trailer-none { background: transparent; color: var(--tvc-text-2) !important;
  border: 1px dashed var(--tvc-border); font-weight: 600; cursor: help; }
.tvc-anime-trailer.tvc-trailer-none:hover { filter: none; }
.tvc-spot .tvc-hype span { color: #fff; }

/* poster cards (🔗 for you, 🆕 just announced, ⏳ most awaited) */
.tvc-rc-strip { display: grid; grid-auto-flow: column; grid-auto-columns: 168px; gap: 14px; overflow-x: auto;
  padding: 2px 2px 10px; scroll-snap-type: x proximity; }
.tvc-rc-strip > .tvc-rc { scroll-snap-align: start; }
.tvc-rc-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(158px, 1fr)); gap: 14px; }
.tvc-rc { position: relative; display: flex; flex-direction: column; background: var(--tvc-surface);
  border: 1px solid var(--tvc-border); border-radius: 12px; overflow: hidden;
  box-shadow: 0 1px 3px rgba(0,0,0,.08); transition: transform .15s ease, box-shadow .15s ease, border-color .15s ease; }
.tvc-rc:hover { transform: translateY(-3px); box-shadow: 0 10px 24px rgba(0,0,0,.16); border-color: var(--tvc-border-strong); }
.tvc-rc--yours { border-color: rgba(245,158,11,.75); box-shadow: 0 0 0 2px rgba(245,158,11,.18); }
.tvc-rc--tracked { border-color: rgba(46,160,67,.55); }
.tvc-rc-art { position: relative; display: block; aspect-ratio: 2 / 3; background: var(--tvc-surface-3); }
.tvc-rc-img { width: 100%; height: 100%; object-fit: cover; display: block; }
.tvc-rc-img--empty { display: flex; align-items: center; justify-content: center; font-size: 40px; }
.tvc-rc-chips { position: absolute; top: 6px; left: 6px; right: 6px; display: flex; flex-direction: column;
  align-items: flex-start; gap: 4px; }
.tvc-rc-kind, .tvc-rc-change { font-size: 10.5px; font-weight: 800; padding: 2px 7px; border-radius: 999px;
  white-space: nowrap; backdrop-filter: blur(6px); }
.tvc-rc-kind { background: rgba(15,17,30,.72); color: #fff; }
.tvc-rc-change { color: #fff; box-shadow: 0 2px 8px rgba(0,0,0,.3); animation: tvc-rc-pulse 2.4s ease-in-out infinite; }
.tvc-rc-change--new { background: #E11D48; }
.tvc-rc-change--date { background: #2563EB; }
.tvc-rc-change--trailer { background: #E5484D; }
@keyframes tvc-rc-pulse { 50% { filter: brightness(1.25); } }
.tvc-rc-rank { position: absolute; top: 6px; right: 6px; font-size: 12px; font-weight: 900; padding: 1px 7px;
  border-radius: 8px; background: rgba(250,204,21,.92); color: #111; }
.tvc-rc-band { position: absolute; left: 0; right: 0; bottom: 0; display: flex; flex-direction: column; gap: 1px;
  padding: 18px 8px 6px; font-size: 11.5px; font-weight: 700; color: #fff;
  background: linear-gradient(180deg, transparent, rgba(0,0,0,.85)); }
.tvc-rc-band b { color: #FDE68A; font-size: 11px; }
.tvc-rc-add { position: absolute; top: 6px; right: 6px; width: 26px; height: 26px; display: flex; align-items: center;
  justify-content: center; border-radius: 50%; background: rgba(255,255,255,.92); color: #16A34A; font-size: 15px;
  cursor: pointer; box-shadow: 0 2px 8px rgba(0,0,0,.3); transition: transform .15s ease; }
.tvc-rc-add:hover { transform: scale(1.15); }
/* ➕ Add / 👁 Track / 👁 Tracking: one clear button under every radar poster */
.tvc-rc-act { margin-top: 6px; text-align: center; font-size: 12px; font-weight: 800; padding: 5px 8px;
  border-radius: 8px; cursor: pointer; user-select: none; transition: filter .15s ease, transform .1s ease; }
.tvc-rc-act:hover { filter: brightness(1.1); }
.tvc-rc-act:active { transform: scale(.97); }
.tvc-rc-act--add { background: #16A34A; color: #fff; }
.tvc-rc-act--track { background: rgba(37,99,235,.12); color: #2563EB; border: 1px dashed rgba(37,99,235,.6); }
.tvc-rc-act--on { background: #2563EB; color: #fff; }
.tvc-rc-act--have { background: rgba(22,163,74,.12); color: #15803D; cursor: default; }
.tvc-rc-act--have:hover { filter: none; }
.tvc-rc-act--have:active { transform: none; }
body:has(#theme-toggle input:checked) .tvc-rc-act--have { color: #4ADE80; }
body:has(#theme-toggle input:checked) .tvc-rc-act--track { color: #93C5FD; border-color: rgba(147,197,253,.6); }
.tvc-rc-add--track { color: #2563EB; font-size: 14px; }
.tvc-rc-add--on { width: auto; height: 22px; padding: 0 8px; border-radius: 999px; font-size: 10.5px; font-weight: 800;
  background: #2563EB; color: #fff; }
.tvc-rc--watch { border-color: rgba(37,99,235,.6); box-shadow: 0 0 0 2px rgba(37,99,235,.15); }
.tvc-rc-yours--watch { color: #2563EB; }
body:has(#theme-toggle input:checked) .tvc-rc-yours--watch { color: #93C5FD; }
.tvc-rc-change--added { background: #16A34A; }
.tvc-spot-act { cursor: pointer; }
.tvc-spot-act--add { background: #16A34A; border-color: #16A34A; }
.tvc-spot-act--track, .tvc-spot-act--on { background: #2563EB; border-color: #2563EB; }
/* 👁 tracking strip */
.tvc-tk-list { display: flex; gap: 10px; overflow-x: auto; padding-bottom: 6px; }
.tvc-tk { position: relative; display: flex; gap: 9px; align-items: center; min-width: 250px; max-width: 300px;
  padding: 7px 30px 7px 7px; border-radius: 10px; background: var(--tvc-surface);
  border: 1px solid rgba(37,99,235,.45); }
.tvc-tk--done { border-color: rgba(46,160,67,.55); opacity: .85; }
.tvc-tk-img { width: 40px; height: 56px; object-fit: cover; border-radius: 6px; flex-shrink: 0;
  background: var(--tvc-surface-3); display: flex; align-items: center; justify-content: center; }
.tvc-tk-body { min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.tvc-tk-title { font-size: 12.5px; font-weight: 750; color: var(--tvc-text) !important; text-decoration: none;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tvc-tk-title:hover { color: var(--tvc-accent) !important; }
.tvc-tk-when { font-size: 11px; color: var(--tvc-text-2); }
.tvc-tk-state { font-size: 10.5px; color: #2563EB; font-weight: 650; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tvc-tk--done .tvc-tk-state { color: #16A34A; }
.tvc-tk-stop { position: absolute; top: 5px; right: 8px; cursor: pointer; font-size: 12px; color: var(--tvc-text-2); }
.tvc-tk-stop:hover { color: #E11D48; }
.tvc-rc-art:has(.tvc-rc-rank) ~ .tvc-rc-add { top: 30px; }
.tvc-rc-body { display: flex; flex-direction: column; gap: 3px; padding: 8px 9px 9px; min-width: 0; flex: 1; }
.tvc-rc-title { font-weight: 750; font-size: 13px; line-height: 1.25; color: var(--tvc-text) !important;
  text-decoration: none; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.tvc-rc-title:hover { color: var(--tvc-accent) !important; }
.tvc-rc-meta { font-size: 11px; color: var(--tvc-text-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tvc-rc-yours { font-size: 11px; font-weight: 700; color: #B45309; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tvc-rc-yours--tracked { color: #15803D; }
body:has(#theme-toggle input:checked) .tvc-rc-yours { color: #FBBF24; }
body:has(#theme-toggle input:checked) .tvc-rc-yours--tracked { color: #4ADE80; }
.tvc-rc-after { font-size: 11px; color: var(--tvc-text-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tvc-rc-row { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; margin-top: auto; padding-top: 3px; }

/* 🔥 trending list */
.tvc-tr-list { display: flex; flex-direction: column; gap: 6px; }
.tvc-tr { display: flex; align-items: center; gap: 10px; padding: 6px 8px; border-radius: 10px; text-decoration: none;
  background: var(--tvc-surface); border: 1px solid var(--tvc-border); color: var(--tvc-text) !important;
  transition: border-color .15s ease, transform .15s ease; }
.tvc-tr:hover { border-color: var(--tvc-accent); transform: translateX(2px); }
.tvc-tr--yours { border-color: rgba(46,160,67,.5); }
.tvc-tr-rank { width: 22px; text-align: center; font-size: 15px; font-weight: 900; color: var(--tvc-text-2); flex-shrink: 0; }
.tvc-tr-rank--top { color: #F97316; }
.tvc-tr-img { width: 38px; height: 54px; object-fit: cover; border-radius: 6px; flex-shrink: 0; background: var(--tvc-surface-3);
  display: flex; align-items: center; justify-content: center; }
.tvc-tr-body { min-width: 0; flex: 1; }
.tvc-tr-title { font-size: 12.5px; font-weight: 700; line-height: 1.25; display: -webkit-box; -webkit-line-clamp: 2;
  -webkit-box-orient: vertical; overflow: hidden; }
.tvc-tr-status { font-size: 11px; color: var(--tvc-text-2); margin-top: 1px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tvc-tr-mark { font-size: 12px; font-weight: 800; color: #16A34A; }
.tvc-tr-heat { font-size: 11px; font-weight: 800; color: #EA580C; white-space: nowrap; }

/* 📰 headlines */
.tvc-nw-group { font-size: 12px; font-weight: 800; color: var(--tvc-text-2); margin: 6px 0 8px; }
.tvc-nw-group:not(:first-child) { margin-top: 16px; }
.tvc-nw-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(420px, 1fr)); gap: 8px; }
.tvc-nw { display: flex; gap: 10px; padding: 8px; border-radius: 10px; text-decoration: none; color: var(--tvc-text) !important;
  background: var(--tvc-surface); border: 1px solid var(--tvc-border); transition: border-color .15s ease; }
.tvc-nw:hover { border-color: var(--tvc-accent); }
.tvc-nw--big { border-left: 4px solid #F59E0B; }
.tvc-nw-img { width: 64px; height: 64px; object-fit: cover; border-radius: 8px; flex-shrink: 0; background: var(--tvc-surface-3); }
.tvc-nw-img--empty { display: flex; align-items: center; justify-content: center; font-size: 24px; }
.tvc-nw-list--more .tvc-nw-img { width: 44px; height: 44px; }
.tvc-nw-body { min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.tvc-nw-title { font-size: 13px; font-weight: 650; line-height: 1.3; display: -webkit-box; -webkit-line-clamp: 2;
  -webkit-box-orient: vertical; overflow: hidden; }
.tvc-nw-meta { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; font-size: 10.5px; }
.tvc-nw-who { font-weight: 750; padding: 1px 7px; border-radius: 999px; background: rgba(139,133,255,.16); color: var(--tvc-accent);
  max-width: 200px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tvc-nw-who--yours { background: rgba(245,158,11,.18); color: #B45309; }
body:has(#theme-toggle input:checked) .tvc-nw-who--yours { color: #FBBF24; }
.tvc-nw-tag { font-weight: 700; padding: 1px 7px; border-radius: 999px; background: var(--tvc-surface-3); color: var(--tvc-text-2); }
.tvc-nw-tag--new { background: rgba(225,29,72,.14); color: #E11D48; }
.tvc-nw-tag--season { background: rgba(37,99,235,.14); color: #2563EB; }
.tvc-nw-tag--film { background: rgba(124,58,237,.14); color: #7C3AED; }
.tvc-nw-tag--trailer { background: rgba(229,72,77,.14); color: #E5484D; }
.tvc-nw-tag--date { background: rgba(22,163,74,.14); color: #16A34A; }
.tvc-nw-src { color: var(--tvc-text-faint, var(--tvc-text-2)); margin-left: auto; white-space: nowrap; }

/* 🔎 Calendar search (toolbar row, after the round icon buttons) */
.tvc-cs { position: absolute; top: 5px; left: 452px; z-index: 9999; display: flex;
  align-items: flex-start; gap: 8px; }
.tvc-today-btn { height: 30px; padding: 0 12px; border-radius: 999px; border: 1px solid var(--tvc-border-strong);
  background: var(--tvc-surface); color: var(--tvc-text); font-size: 13px; font-weight: 650;
  white-space: nowrap; cursor: pointer; box-shadow: 0 3px 12px rgba(0,0,0,.12); }
.tvc-today-btn:hover { border-color: var(--tvc-accent); color: var(--tvc-accent); }
/* 📱 phone-sync chip + ⏻ Close (callbacks/app_control.py) */
.tvc-sync-chip, .tvc-close-btn { height: 30px; padding: 0 12px; border-radius: 999px; font-size: 13px;
  font-weight: 650; white-space: nowrap; cursor: pointer; border: 1px solid var(--tvc-border-strong);
  background: var(--tvc-surface); color: var(--tvc-text); box-shadow: 0 3px 12px rgba(0,0,0,.12); }
.tvc-sync-chip { display: inline-flex; align-items: center; box-sizing: border-box; cursor: default; }
.tvc-sync-chip--off { display: none; }
.tvc-sync-chip--wait { border-color: #d29922; }
.tvc-sync-chip--bad { border-color: #e5484d; color: #e5484d; }
.tvc-close-btn:hover { background: #e5484d; border-color: #e5484d; color: #fff; }
/* Power icon drawn in the text colour (the ⏻ character is missing from most fonts). */
.tvc-close-btn::before, .tvc-close-icon { content: ""; display: inline-block; background: currentColor;
  -webkit-mask: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2.6' stroke-linecap='round'%3E%3Cpath d='M12 3v8'/%3E%3Cpath d='M6.3 6.8a8 8 0 1 0 11.4 0'/%3E%3C/svg%3E") center / contain no-repeat;
  mask: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2.6' stroke-linecap='round'%3E%3Cpath d='M12 3v8'/%3E%3Cpath d='M6.3 6.8a8 8 0 1 0 11.4 0'/%3E%3C/svg%3E") center / contain no-repeat; }
.tvc-close-btn::before { width: 13px; height: 13px; margin-right: 6px; vertical-align: -2px; }
.tvc-close-overlay { display: none; }
.tvc-close-overlay--on { display: flex; position: fixed; inset: 0; z-index: 2147483000;
  align-items: center; justify-content: center; background: rgba(8,10,18,.72);
  backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px); }
.tvc-close-card { max-width: 440px; margin: 16px; padding: 28px 30px; border-radius: 18px; text-align: center;
  background: var(--tvc-surface); color: var(--tvc-text); border: 1px solid var(--tvc-border);
  box-shadow: 0 24px 60px rgba(0,0,0,.45); }
.tvc-close-card h3 { margin: 10px 0 8px; font-size: 20px; font-weight: 700; }
.tvc-close-card p { margin: 6px 0 0; font-size: 14px; opacity: .85; }
.tvc-close-icon { width: 34px; height: 34px; color: #e5484d; }
.tvc-cs-input { width: 250px; height: 30px; padding: 0 12px; border-radius: 999px;
  border: 1px solid var(--tvc-border-strong); background: var(--tvc-surface); color: var(--tvc-text);
  font-size: 13px; box-shadow: 0 3px 12px rgba(0,0,0,.12); outline: none; }
.tvc-cs-input:focus { border-color: var(--tvc-accent); box-shadow: 0 0 0 3px rgba(99,102,241,.25); }
.tvc-cs-results { display: none; }
.tvc-cs-results--open { display: block; position: absolute; top: 36px; left: 92px; width: 420px;
  max-height: 60vh; overflow-y: auto; background: var(--tvc-surface); border: 1px solid var(--tvc-border);
  border-radius: 12px; box-shadow: 0 14px 34px rgba(16,24,40,.25); padding: 6px; }
.tvc-cs-row { padding: 4px; border-radius: 9px; }
.tvc-cs-row:hover { background: var(--tvc-surface-2); }
.tvc-cs-title { display: flex; align-items: center; gap: 8px; width: 100%; border: none;
  background: transparent; color: var(--tvc-text); text-align: left; padding: 4px 6px;
  font-size: 13.5px; cursor: pointer; border-radius: 7px; }
.tvc-cs-name { flex: 1; font-weight: 650; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tvc-cs-date { font-size: 11.5px; color: var(--tvc-text-2); white-space: nowrap; }
.tvc-cs-chips { display: flex; flex-wrap: wrap; gap: 4px; padding: 2px 6px 4px 30px; }
.tvc-cs-chip { border: 1px solid var(--tvc-border-strong); background: var(--tvc-surface);
  color: var(--tvc-text); border-radius: 999px; padding: 1px 9px; font-size: 11.5px; font-weight: 650;
  cursor: pointer; }
.tvc-cs-chip:hover:not(:disabled) { border-color: var(--tvc-accent); color: var(--tvc-accent); }
.tvc-cs-chip:disabled { opacity: .45; cursor: default; }
.tvc-cs-chip--current { background: var(--tvc-accent-solid); border-color: var(--tvc-accent-solid); color: #fff; }
.tvc-cs-chip--current:hover:not(:disabled) { color: #fff; }
.tvc-cs-chip-date { font-weight: 400; opacity: .8; }
.tvc-cs-empty { padding: 10px; font-size: 13px; color: var(--tvc-text-2); text-align: center; }
.tvc-cs-focus { display: flex; align-items: center; gap: 6px; height: 30px; padding: 0 6px 0 10px;
  border-radius: 999px; background: var(--tvc-accent-solid); color: #fff; font-size: 12.5px;
  box-shadow: 0 3px 12px rgba(79,70,229,.35); max-width: 380px; }
.tvc-cs-focus-name { font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tvc-cs-focus-season { font-weight: 700; padding: 0 2px; }
.tvc-cs-step { border: none; background: rgba(255,255,255,.18); color: #fff; border-radius: 999px;
  width: 22px; height: 22px; font-size: 11px; line-height: 22px; padding: 0; cursor: pointer; }
.tvc-cs-step:hover:not(:disabled) { background: rgba(255,255,255,.32); }
.tvc-cs-step:disabled { opacity: .35; cursor: default; }
#calendar-grid .tvc-ev--dim { opacity: .28; filter: saturate(.4); }
#calendar-grid .tvc-ev--focus { box-shadow: 0 0 0 2px var(--tvc-accent), 0 4px 14px rgba(99,102,241,.35);
  opacity: 1; }
"""

#: Makes the light/dark switch land in a single frame: while the toggle flips,
#: every CSS transition is suspended (see ``html.tvc-theme-switching`` above),
#: then restored two frames later so hovers animate as normal. The switch's own
#: knob is excluded so it still slides.
THEME_SWITCH_SCRIPT: Final[str] = """<script>
document.addEventListener('change', function (e) {
    if (!e.target.closest || !e.target.closest('#theme-toggle')) { return; }
    var root = document.documentElement;
    root.classList.add('tvc-theme-switching');
    requestAnimationFrame(function () {
        requestAnimationFrame(function () { root.classList.remove('tvc-theme-switching'); });
    });
}, true);
</script>"""

_DESIGN_BANNER: Final[str] = (
    "/* ======================================================================\n"
    "   DESIGN LAYER"
)
assert _INDEX_CSS_TEMPLATE.count(_DESIGN_BANNER) == 1, "design-layer banner moved"

INDEX_CSS: Final[str] = _INDEX_CSS_TEMPLATE.replace(
    _DESIGN_BANNER, COMPONENT_CSS + "\n" + _DESIGN_BANNER, 1
).replace("</style>", DESIGN_TOKENS_CSS + PAGE_FLIP_CSS + WINDOW_SKIN_CSS + TRAILER_HOVER_CSS + SERIES_GRAPH_CSS + CALENDAR_EXTRAS_CSS + WATCH_PANELS_CSS + FILLER_GUIDE_CSS + HEALTH_CSS + DOWNLOADS_CSS + RECAP_CSS + DEALS_CSS + RATING_CSS + TOOLBAR_CSS + ISRAEL_CSS + MOBILE_CSS + "</style>", 1)
