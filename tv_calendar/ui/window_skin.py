"""One look for every toolbar window, matching the calendar.

The windows (🌸 🎮 📊 🔎 ⚙️ 📺 🕹️ ▶) used to each pick their own colours:
Games was a black table in light mode, the others were drawn for whichever
theme was on when they opened. Here they share the calendar's look, made of
the design tokens, so they follow the light/dark toggle at once:

* the page colour behind (``--tvc-page``), like the space between the day tiles;
* white (dark: slate) surfaces for the header, footer, tables and cards;
* tabs styled like the calendar's weekday header, with the accent on the
  selected tab;
* tables with a quiet uppercase header row and soft borders.

Every rule is scoped to ``.modal.tvc-stage-win`` (see ui/page_flip.py), so
other dialogs are left alone. The ``body:has(#theme-toggle)`` prefix carries
an id, so these rules outrank the older dark-mode rules in assets_css.py,
which also use one.
"""
from __future__ import annotations

from typing import Final

from .page_flip import STAGE_CLASS

W: Final[str] = f"body:has(#theme-toggle) .modal.{STAGE_CLASS}"

WINDOW_SKIN_CSS: Final[str] = f"""
/* ======================================================================
   WINDOW SKIN (ui/window_skin.py): every toolbar window looks like the calendar
   ====================================================================== */
:root {{
  --tvc-heat-0: #E3E7ED; --tvc-heat-1: #9BE9A8; --tvc-heat-2: #40C463;
  --tvc-heat-3: #30A14E; --tvc-heat-4: #216E39;
}}
body:has(#theme-toggle input:checked) {{
  --tvc-heat-0: #1D2433; --tvc-heat-1: #0E4429; --tvc-heat-2: #006D32;
  --tvc-heat-3: #26A641; --tvc-heat-4: #39D353;
}}
{W} .modal-content {{
  background: var(--tvc-page) !important;
  color: var(--tvc-text) !important;
  border: 1px solid var(--tvc-border) !important;
}}
{W} .modal-header {{
  background: var(--tvc-surface) !important;
  color: var(--tvc-text) !important;
  border-bottom: 1px solid var(--tvc-border) !important;
  padding: 12px 20px !important;
}}
{W} .modal-title {{
  color: var(--tvc-text) !important;
  font-size: 20px !important;
  font-weight: 750 !important;
  letter-spacing: -0.015em;
}}
{W} .modal-body {{
  background: var(--tvc-page) !important;
  color: var(--tvc-text) !important;
  max-height: none !important;
}}
{W} .modal-footer {{
  background: var(--tvc-surface) !important;
  border-top: 1px solid var(--tvc-border) !important;
  padding: 8px 16px !important;
}}
{W} .modal-footer .btn-secondary {{
  background: var(--tvc-surface) !important;
  color: var(--tvc-text) !important;
  border: 1px solid var(--tvc-border-strong) !important;
  border-radius: 9px;
}}
{W} .modal-footer .btn-secondary:hover {{ border-color: var(--tvc-accent) !important; color: var(--tvc-accent) !important; }}
{W} .modal-footer .btn-primary {{
  background: var(--tvc-accent-solid) !important; border-color: var(--tvc-accent-solid) !important; border-radius: 9px;
}}

/* dcc.Tabs: like the calendar's weekday header, accent underline on the open tab */
{W} .tab-container {{ border-bottom: 1px solid var(--tvc-border) !important; gap: 2px; }}
{W} .tab {{
  background: transparent !important;
  color: var(--tvc-text-2) !important;
  border: none !important;
  border-bottom: 2px solid transparent !important;
  font-weight: 650 !important;
  padding: 10px 14px !important;
}}
{W} .tab:hover {{ color: var(--tvc-text) !important; }}
{W} .tab--selected {{
  background: transparent !important;
  color: var(--tvc-accent) !important;
  border-bottom: 2px solid var(--tvc-accent) !important;
}}

/* Tables (dash_table.DataTable) */
{W} .dash-spreadsheet-container {{
  border: 1px solid var(--tvc-border); border-radius: 12px; overflow: hidden;
  box-shadow: var(--tvc-shadow-sm);
}}
{W} .dash-spreadsheet-inner th {{
  background-color: var(--tvc-surface-2) !important;
  color: var(--tvc-text-2) !important;
  border-color: var(--tvc-border) !important;
  font-size: 11px !important;
  font-weight: 700 !important;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}}
{W} .dash-spreadsheet-inner td {{
  background-color: var(--tvc-surface) !important;
  border-color: var(--tvc-border) !important;
}}
{W} .dash-spreadsheet-inner tr:hover td {{ background-color: var(--tvc-surface-3) !important; }}
{W} .dash-spreadsheet-container,
{W} .dash-spreadsheet-inner,
{W} .dash-spreadsheet-inner table,
{W} .dash-spreadsheet-inner td,
{W} .dash-spreadsheet-inner th,
{W} .dash-spreadsheet-inner .dash-cell-value {{ font-family: inherit !important; }}
{W} .dash-spreadsheet-inner td p {{ margin: 0 !important; }}
{W} .dash-spreadsheet-inner td,
{W} .dash-spreadsheet-inner th {{ padding: 8px 14px !important; }}
{W} .dash-spreadsheet-inner td a {{ color: var(--tvc-accent) !important; font-weight: 600; }}

/* Cards, text and rules */
{W} .card {{
  background: var(--tvc-surface) !important;
  color: var(--tvc-text) !important;
  border: 1px solid var(--tvc-border) !important;
  border-radius: 12px !important;
}}
{W} .text-muted {{ color: var(--tvc-text-2) !important; }}
{W} hr {{ border-color: var(--tvc-border); opacity: 1; }}

/* The ✏️ editor's dropdowns follow the theme as well. */
#edit-modal .Select-control, #edit-modal .Select-menu-outer {{
  background: var(--tvc-surface) !important; color: var(--tvc-text) !important;
  border-color: var(--tvc-border-strong) !important;
}}
#edit-modal .Select-value-label, #edit-modal .Select-placeholder {{ color: var(--tvc-text) !important; }}
"""
