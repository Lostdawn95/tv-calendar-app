"""💾 Downloads sidebar widget: which folders to watch, and what's in them."""
from __future__ import annotations

from datetime import date, datetime
from typing import Final

from dash import dcc, html

TOGGLE_ID: Final[str] = "toggle-downloads"
COLLAPSE_ID: Final[str] = "collapse-downloads"
FOLDERS_ID: Final[str] = "downloads-folders"
SAVE_ID: Final[str] = "downloads-save"
SCAN_ID: Final[str] = "downloads-scan"
BODY_ID: Final[str] = "downloads-body"
VERSION_ID: Final[str] = "downloads-version"
TICK_ID: Final[str] = "downloads-tick"
NOTE_ID: Final[str] = "downloads-note"

WAITING_SHOWN = 12


def controls(folders: list[str]):
    return html.Div([
        dcc.Textarea(id=FOLDERS_ID, value="\n".join(folders), className="tvc-dl-folders",
                     placeholder="Your TV / movie folders, one per line, e.g.\nD:\\TV Shows\nE:\\Movies",
                     spellCheck=False),
        html.Div([
            html.Button("💾 Save & scan", id=SAVE_ID, n_clicks=0, className="tvc-dl-btn tvc-dl-btn--main"),
            html.Button("🔄 Scan now", id=SCAN_ID, n_clicks=0, className="tvc-dl-btn"),
        ], className="tvc-dl-row"),
        html.Div(id=NOTE_ID, className="tvc-dl-note"),
        dcc.Interval(id=TICK_ID, interval=1500, n_intervals=0, disabled=True),
    ])


def ago(when: datetime | None, now: datetime) -> str:
    if when is None:
        return ""
    secs = max(0, int((now - when).total_seconds()))
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{secs // 60} min ago"
    if secs < 86400:
        return f"{secs // 3600} h ago"
    days = secs // 86400
    return "yesterday" if days == 1 else f"{days} days ago"


def _when(iso) -> datetime | None:
    try:
        return datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return None


def status_line(status: dict, lib, now: datetime):
    if status.get("running"):
        folders, files = status.get("progress") or (0, 0)
        return html.Div([html.Span("⏳", className="tvc-dl-spin"),
                         f" Scanning… {folders:,} folders, {files:,} video files so far"],
                        className="tvc-dl-status tvc-dl-status--busy")
    if not status.get("scanned_at"):
        return html.Div("Not scanned yet.", className="tvc-dl-status")
    n_roots = len(status.get("folders") or [])
    return html.Div([
        html.B(f"{lib.files:,}"), " video files · ", html.B(f"{lib.matched:,}"), " matched to your list",
        html.Div(f"{n_roots} folder{'s' if n_roots != 1 else ''} · {status.get('folders_listed', 0):,} "
                 f"sub-folders in {status.get('seconds', 0)} s · scanned {ago(_when(status.get('scanned_at')), now)}",
                 className="tvc-dl-muted"),
    ], className="tvc-dl-status")


def _day(d: date, today: date) -> str:
    delta = (today - d).days
    if delta == 0:
        return "today"
    if delta == 1:
        return "yesterday"
    return f"{delta} days ago"


def waiting_list(waiting, today: date):
    if not waiting:
        return html.Div("✅ Everything that came out lately is downloaded or watched.", className="tvc-dl-muted")
    rows = []
    for w in waiting[:WAITING_SHOWN]:
        rows.append(html.Div([
            html.Span("📺" if w.kind == "tv" else "🎬", className="tvc-dl-ico"),
            html.Span(w.name, className="tvc-dl-name"),
            html.Span(w.label, className="tvc-dl-code") if w.label else None,
            html.Span(_day(w.aired, today), className="tvc-dl-muted tvc-dl-right"),
        ], className="tvc-dl-item"))
    more = len(waiting) - WAITING_SHOWN
    if more > 0:
        rows.append(html.Div(f"… and {more} more", className="tvc-dl-muted"))
    return html.Div(rows)


def recent_list(lib, names: dict, now: datetime):
    items = lib.recent(6)
    if not items:
        return html.Div("Nothing from your list found yet.", className="tvc-dl-muted")
    rows = []
    for mtime, sid, code, path in items:
        label = ""
        if code:
            s, e = lib.shown(sid, code)[1:].split("E")
            label = f"S{int(s):02d}E{int(e):02d}"
        rows.append(html.Div([
            html.Span("💾", className="tvc-dl-ico"),
            html.Span(names.get(sid, sid), className="tvc-dl-name", title=path),
            html.Span(label, className="tvc-dl-code") if label else None,
            html.Span(ago(datetime.fromtimestamp(mtime), now), className="tvc-dl-muted tvc-dl-right"),
        ], className="tvc-dl-item"))
    return html.Div(rows)


def unmatched_list(lib):
    if not lib.unmatched:
        return None
    return html.Details([
        html.Summary(f"🤷 Not on your list ({sum(n for _, n in lib.unmatched):,} files, top {len(lib.unmatched)})"),
        html.Div([html.Div([html.Span(t, className="tvc-dl-name"),
                            html.Span(f"{n:,}", className="tvc-dl-muted tvc-dl-right")],
                           className="tvc-dl-item") for t, n in lib.unmatched]),
    ], className="tvc-dl-unmatched")


def body(status: dict, lib, names: dict, waiting, today: date, now: datetime):
    if not status.get("folders"):
        return html.Div([
            html.P("Add the folders where your shows and movies are downloaded. Every sub-folder "
                   "is searched, and each episode or movie it finds gets a 💾 on the calendar.",
                   className="tvc-dl-muted"),
        ])
    parts = [status_line(status, lib, now)]
    missing = status.get("missing") or []
    if missing:
        parts.append(html.Div("⚠️ Can't open: " + ", ".join(missing), className="tvc-dl-warn"))
    if status.get("errors"):
        parts.append(html.Div(f"⚠️ {status['errors']} folder(s) couldn't be read (permissions?).",
                              className="tvc-dl-muted"))
    parts += [
        html.H6("⬇️ Not downloaded yet", className="tvc-dl-h"),
        waiting_list(waiting, today),
        html.H6("🆕 Newest on disk", className="tvc-dl-h"),
        recent_list(lib, names, now),
    ]
    extra = unmatched_list(lib)
    if extra is not None:
        parts.append(extra)
    return html.Div(parts)


DOWNLOADS_CSS: Final[str] = """
/* ======================================================================
   💾 DOWNLOADS WIDGET (ui/downloads_panel.py)
   ====================================================================== */
.tvc-dl-folders { width: 100%; min-height: 58px; resize: vertical; font-size: 12px;
  font-family: ui-monospace, Consolas, monospace; padding: 6px 8px; border-radius: 8px;
  border: 1px solid var(--tvc-border); background: var(--tvc-surface); color: var(--tvc-text); }
.tvc-dl-row { display: flex; gap: 6px; margin: 6px 0; }
.tvc-dl-btn { flex: 1; border: 1px solid var(--tvc-border-strong, var(--tvc-border)); border-radius: 8px;
  background: var(--tvc-surface-2); color: var(--tvc-text); font-size: 12px; font-weight: 600; padding: 4px 6px; }
.tvc-dl-btn:hover { background: var(--tvc-surface-3); }
.tvc-dl-btn--main { background: var(--tvc-accent); border-color: var(--tvc-accent); color: #fff; }
.tvc-dl-btn--main:hover { filter: brightness(1.08); background: var(--tvc-accent); }
.tvc-dl-note { font-size: 11.5px; color: var(--tvc-text-2); min-height: 0; }
.tvc-dl-status { font-size: 12.5px; padding: 6px 8px; border-radius: 8px; background: var(--tvc-surface-2);
  color: var(--tvc-text); margin-bottom: 4px; }
.tvc-dl-status--busy { color: var(--tvc-accent); font-weight: 600; }
.tvc-dl-spin { display: inline-block; animation: tvc-dl-spin 1.2s linear infinite; }
@keyframes tvc-dl-spin { to { transform: rotate(360deg); } }
.tvc-dl-h { margin: 10px 0 4px; font-size: 12px; font-weight: 800; color: var(--tvc-text-2); }
.tvc-dl-item { display: flex; gap: 6px; align-items: baseline; font-size: 12.5px; padding: 2px 0;
  border-bottom: 1px dashed var(--tvc-border); }
.tvc-dl-item:last-child { border-bottom: 0; }
.tvc-dl-ico { flex: 0 0 auto; }
.tvc-dl-name { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  color: var(--tvc-text); }
.tvc-dl-code { font-family: ui-monospace, Consolas, monospace; font-size: 11px; color: var(--tvc-accent);
  flex: 0 0 auto; }
.tvc-dl-right { margin-left: auto; flex: 0 0 auto; }
.tvc-dl-muted { font-size: 11.5px; color: var(--tvc-text-3); }
.tvc-dl-warn { font-size: 12px; color: #D97706; margin: 4px 0; }
.tvc-dl-unmatched { margin-top: 10px; font-size: 12px; }
.tvc-dl-unmatched summary { cursor: pointer; color: var(--tvc-text-2); }
"""
