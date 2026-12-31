"""🩺 List health tab of the 📊 My Stats window (domain/health.py)."""
from __future__ import annotations

from dash import dcc, html

from ..domain import health as hc

FIX_TYPE = "health-fix"          # one-click fixes
CONFIRM_TYPE = "health-confirm"  # Remove (asks first)
TAB_ID = "stats-tab-health"
CONTENT_ID = "health-content"
FEEDBACK_ID = "health-feedback"


def fix_index(action: str, show_id: str, key: str) -> str:
    return f"{action}|{show_id}|{key}"


def parse_index(index: str) -> tuple[str, str, str]:
    action, show_id, key = (str(index).split("|", 2) + ["", "", ""])[:3]
    return action, show_id, key


def tab_label(n: int) -> str:
    return f"🩺 List health ({n})" if n else "🩺 List health ✓"


def _button(fix: hc.Fix, key: str):
    index = fix_index(fix.action, fix.show_id, key)
    if fix.action == hc.REMOVE:
        return dcc.ConfirmDialogProvider(
            html.Button(fix.label, className="tvc-hc-btn tvc-hc-btn--bad"),
            id={"type": CONFIRM_TYPE, "index": index},
            message=f"{fix.label} from your list?\n\n"
                    "Its watched ticks go with it. (The last 3 versions of your list are kept "
                    "in Backup\\Data.)")
    return html.Button(fix.label, id={"type": FIX_TYPE, "index": index}, n_clicks=0,
                       className="tvc-hc-btn")


def _issue(issue: hc.Issue) -> html.Div:
    buttons = [_button(f, issue.key) for f in issue.fixes]
    buttons.append(html.Button("Ignore", id={"type": FIX_TYPE, "index": fix_index(hc.IGNORE, "", issue.key)},
                               n_clicks=0, className="tvc-hc-btn tvc-hc-btn--quiet",
                               title="Don't show this one again"))
    return html.Div([
        html.Div(issue.title, className="tvc-hc-title"),
        html.Div(issue.detail, className="tvc-hc-detail"),
        html.Div(buttons, className="tvc-hc-fixes"),
    ], className="tvc-hc-issue")


def body(issues: list[hc.Issue], ignored_count: int = 0) -> html.Div:
    if not issues:
        parts = [html.Div("✅ Your list looks healthy.", className="tvc-hc-ok")]
    else:
        parts = []
        for section, heading in hc.SECTIONS.items():
            group = [i for i in issues if i.section == section]
            if group:
                parts.append(html.Div([html.Span(heading), html.Span(str(len(group)), className="tvc-hc-n")],
                                      className="tvc-hc-head"))
                parts.extend(_issue(i) for i in group)
    if ignored_count:
        parts.append(html.Div(f"{ignored_count} ignored issue{'s' if ignored_count != 1 else ''} hidden.",
                              className="tvc-hc-note"))
    parts.append(html.Div("Checks: duplicates, finished shows still auto-updating, returning shows "
                          "with auto-update off, movies out 4+ months and never watched, missing "
                          "TMDB ids and links.", className="tvc-hc-note"))
    return html.Div(parts)


HEALTH_CSS = """
/* 🩺 List health (ui/health_panel.py) */
/* The Stats / List health tabs, in the theme's colours (Bootstrap's are white). */
.tvc-stats-tabs { border-bottom-color: var(--tvc-border) !important; }
.tvc-stats-tabs .nav-link { color: var(--tvc-text-2) !important; background: transparent !important;
  border: 1px solid transparent !important; border-radius: 10px 10px 0 0 !important; font-weight: 600; }
.tvc-stats-tabs .nav-link:hover { color: var(--tvc-text) !important; }
.tvc-stats-tabs .nav-link.active { color: var(--tvc-text) !important; background: var(--tvc-surface-2) !important;
  border-color: var(--tvc-border) var(--tvc-border) var(--tvc-surface-2) !important; }
.tvc-hc-feedback { font-size: 12px; color: #16a34a; min-height: 18px; margin: 6px 0 2px; }
.tvc-hc-head { display: flex; align-items: center; gap: 8px; margin: 14px 0 6px; font-size: 12px;
  font-weight: 700; letter-spacing: .3px; color: var(--tvc-text-2); text-transform: uppercase; }
.tvc-hc-n { font-size: 11px; padding: 0 7px; border-radius: 999px; background: var(--tvc-surface-3);
  color: var(--tvc-text-2); }
.tvc-hc-issue { padding: 8px 10px; border: 1px solid var(--tvc-border); border-radius: 10px;
  background: var(--tvc-surface-2); margin-bottom: 6px; }
.tvc-hc-title { font-weight: 700; font-size: 13px; color: var(--tvc-text); }
.tvc-hc-detail { font-size: 12px; color: var(--tvc-text-2); margin: 2px 0 6px; }
.tvc-hc-fixes { display: flex; flex-wrap: wrap; gap: 6px; }
.tvc-hc-btn { font-size: 12px; padding: 3px 10px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--tvc-border-strong); background: var(--tvc-surface); color: var(--tvc-text); }
.tvc-hc-btn:hover { border-color: var(--tvc-accent); color: var(--tvc-accent); }
.tvc-hc-btn--bad:hover { border-color: #dc2626; color: #dc2626; }
.tvc-hc-btn--quiet { border-color: transparent; background: transparent; color: var(--tvc-text-3); }
.tvc-hc-ok { font-size: 14px; padding: 18px 4px; color: var(--tvc-text); }
.tvc-hc-note { font-size: 11px; color: var(--tvc-text-3); margin-top: 10px; font-style: italic; }
"""
