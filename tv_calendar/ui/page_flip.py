"""Card-flip "stage": the toolbar windows are the other side of the calendar.

The bar at the top of the right panel (the round toolbar buttons, 📅 Today,
the search box, and the month header with ← Previous / Next →) always stays
on screen. Everything under it is the *stage*: one card that fills that whole
area. The calendar is on its front. A toolbar button flips the card over, 180°
around its vertical centre line, and that button's window is on the back:

* calendar → window: the card flips forward, and the window is on the back;
* window → another window: it flips forward again, onto the new window. The
  card waits until the new window has loaded, so it never lands on a blank
  side;
* window → calendar (the same button again, ☰, Close, Esc, ← / →, 📅 Today,
  or picking a search result): the card flips back.

Both sides have the same size and place (the whole stage), so it reads as one
card. None of this needs a server round trip. The windows are the existing
dbc.Modals, set up by :func:`stage_window` (no backdrop and no focus trap, so
the bar stays usable) and moved into the stage by CSS. A small script in the
page head measures the stage, marks the page while a window is open
(``html.tvc-stage-busy``), and handles the clicks. A second click on the open
window's button closes it instead of opening it again, and Dash's own handler
never sees that click.
"""
from __future__ import annotations

import json
from typing import Final

#: Toolbar button id → the window (the back of the card) it opens.
STAGE_WINDOWS: Final[dict[str, str]] = {
    "edit-excel-btn": "edit-modal",
    "open-mal-btn": "mal-season-modal",
    "open-screen-radar-btn": "screen-radar-modal",
    "open-stats-btn": "stats-modal",
    "open-library-btn": "library-modal",
    "open-diagnostics-btn": "diagnostics-modal",
    "open-upnext-btn": "upnext-modal",
    "open-igdb-btn": "igdb-modal",
    "open-youtube-trailers-btn": "youtube-trailers-modal",
}

#: Windows that flip in the same way but have no toolbar button: 📊 Ratings
#: opens from the 📊 on each Search Media result; 📼 Recap from the 📼 beside a
#: 🎬 Premiere badge on the calendar.
EXTRA_WINDOWS: Final[tuple[str, ...]] = ("ratings-modal", "recap-modal")

#: The ✏️ editor is a plain div (shown with display:flex), not a dbc.Modal.
#: Its Cancel button closes it without saving.
EDIT_WINDOW: Final[str] = "edit-modal"
EDIT_CANCEL: Final[str] = "edit-cancel-btn"

#: Bar buttons that bring the calendar back. ☰ used to fold the month header
#: away. The header now always shows, so ☰ is the "back to the calendar" button.
HOME_BUTTONS: Final[tuple[str, ...]] = (
    "collapse-right-header-btn", "previous-month", "next-month", "today-btn",
)
HOME_BUTTON: Final[str] = "collapse-right-header-btn"

#: The calendar side of the card (the div around the calendar table).
CALENDAR_PAGE_ID: Final[str] = "tvc-cal-page"

STAGE_CLASS: Final[str] = "tvc-stage-win"

#: Length of one flip, in seconds. The CSS and the script both use it.
FLIP_SECONDS: Final[float] = 0.7


def stage_window(modal):
    """Make a dbc.Modal one of the card's back sides, and return it.

    No backdrop, so the bar stays clickable. No focus trap, so you can type in
    the search box while a window is open. The class lets the CSS move the
    window into the stage.
    """
    modal.backdrop = False
    modal.enforceFocus = False
    existing = getattr(modal, "class_name", None) or ""
    if STAGE_CLASS not in existing.split():
        modal.class_name = (existing + " " + STAGE_CLASS).strip()
    return modal


_T = f"{FLIP_SECONDS}s"
_HALF = f"{FLIP_SECONDS / 2:.3f}s"
_EASE = "cubic-bezier(.45,.05,.25,1)"
_P = "perspective(3000px)"
#: Each side drops out (or comes in) exactly halfway, when the card is edge-on.
_FLIP_TRANSITION = f"transform {_T} {_EASE}, opacity 0s linear {_HALF}"
_STAGE_BOX = (
    "top: var(--tvc-stage-top, 120px) !important;\n"
    "  left: var(--tvc-stage-left, 0px) !important;\n"
    "  width: var(--tvc-stage-width, 100vw) !important;\n"
    "  height: var(--tvc-stage-height, calc(100vh - 130px)) !important;"
)
_FACE = (
    "border: 1px solid var(--tvc-border);\n"
    "  border-radius: 14px;\n"
    "  box-shadow: 0 14px 40px rgba(15,23,42,.16);"
)

PAGE_FLIP_CSS: Final[str] = f"""
/* ======================================================================
   CARD-FLIP STAGE (ui/page_flip.py)
   The bar (toolbar + month header) always stays. Under it, one card fills
   the area: the calendar on the front, the toolbar windows on the back.
   --tvc-stage-* are set by PAGE_FLIP_SCRIPT.
   ====================================================================== */
#right-header-panel {{ display: block !important; max-height: none !important; overflow: visible !important; }}
/* The bar stays on top while the card flips (its near edge swings toward you). */
html.tvc-stage-armed #right-header-panel {{ position: relative; z-index: 1070; background: var(--tvc-page); }}
#{CALENDAR_PAGE_ID} {{
  padding-top: 6px !important;
  transform-origin: 50% 50%;
  backface-visibility: hidden;
  transition: {_FLIP_TRANSITION}, visibility 0s;
}}
/* Armed: the calendar becomes a card exactly the size of the stage. */
html.tvc-stage-armed #{CALENDAR_PAGE_ID} {{
  position: relative;
  box-sizing: border-box;
  height: var(--tvc-stage-height, calc(100vh - 130px));
  overflow: hidden;
  background: var(--tvc-page);
  {_FACE}
  transform: {_P} rotateY(0deg);
}}
html.tvc-stage-busy #{CALENDAR_PAGE_ID} {{
  transform: {_P} rotateY(180deg);
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  transition: {_FLIP_TRANSITION}, visibility 0s linear {_T};
}}

.modal.{STAGE_CLASS} {{
  {_STAGE_BOX}
  max-width: none !important;
  padding: 0 !important;
  overflow: visible !important;
}}
/* react-bootstrap finishes opening/closing on a transitionend from the .modal
   itself. The flip runs on the dialog inside, whose transitionend bubbles up and
   cancels react-bootstrap's fallback timer, so the .modal needs a real
   transition of its own: an invisible 1 -> 0.999 opacity, the length of a flip.
   Without it, closed windows stayed in the page, invisible, and blocked clicks. */
.modal.{STAGE_CLASS}.fade {{ transition: opacity {_T} linear; }}
.modal.{STAGE_CLASS}.fade:not(.show) {{ opacity: 0.999; }}
.modal.{STAGE_CLASS}.fade.show {{ opacity: 1; }}
.modal.{STAGE_CLASS}:not(.show) {{ pointer-events: none; }}
.modal.{STAGE_CLASS} .modal-dialog {{
  max-width: none !important;
  width: 100% !important;
  height: 100% !important;
  min-height: 0 !important;
  margin: 0 !important;
  transform-origin: 50% 50%;
  backface-visibility: hidden;
  transition: {_FLIP_TRANSITION};
}}
.modal.{STAGE_CLASS} .modal-content {{
  height: 100%;
  max-height: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  {_FACE}
}}
.modal.{STAGE_CLASS} .modal-body {{ flex: 1 1 auto; min-height: 0; overflow-y: auto; }}
/* Face up. */
.modal.{STAGE_CLASS}.show .modal-dialog {{ transform: {_P} rotateY(0deg); opacity: 1; }}
/* Face down, before it flips in and after it flips back to the calendar. */
.modal.{STAGE_CLASS}:not(.show) .modal-dialog {{ transform: {_P} rotateY(-180deg); opacity: 0; }}
/* Flipped forward, onto the next window. */
.modal.{STAGE_CLASS}.tvc-turn:not(.show) .modal-dialog {{ transform: {_P} rotateY(180deg); opacity: 0; }}
/* No full-page backdrop or scrollbar padding: the bar stays usable. */
body.modal-open {{ padding-right: 0 !important; }}
html.tvc-stage-busy #toast-stack {{ visibility: hidden; }}

/* The ✏️ editor (a plain div, not a dbc.Modal). */
#{EDIT_WINDOW} {{
  {_STAGE_BOX}
  z-index: 1055 !important;
  align-items: center !important;
  justify-content: center !important;
  background: var(--tvc-page) !important;
  {_FACE}
  transform-origin: 50% 50%;
  backface-visibility: hidden;
  animation: tvc-card-in {_T} {_EASE} both;
}}
#{EDIT_WINDOW}.tvc-card-out {{ animation: tvc-card-out {_T} {_EASE} both; }}
#{EDIT_WINDOW}.tvc-card-back {{ animation: tvc-card-back {_T} {_EASE} both; }}
@keyframes tvc-card-in {{
  0%   {{ transform: {_P} rotateY(-180deg); opacity: 0; }}
  49.9% {{ opacity: 0; }}
  50%  {{ opacity: 1; }}
  100% {{ transform: {_P} rotateY(0deg); opacity: 1; }}
}}
@keyframes tvc-card-out {{
  0%   {{ transform: {_P} rotateY(0deg); opacity: 1; }}
  49.9% {{ opacity: 1; }}
  50%  {{ opacity: 0; }}
  100% {{ transform: {_P} rotateY(180deg); opacity: 0; }}
}}
@keyframes tvc-card-back {{
  0%   {{ transform: {_P} rotateY(0deg); opacity: 1; }}
  49.9% {{ opacity: 1; }}
  50%  {{ opacity: 0; }}
  100% {{ transform: {_P} rotateY(-180deg); opacity: 0; }}
}}

/* A button whose window is on its way (the card flips once it has loaded). */
button.tvc-stage-loading {{ animation: tvc-btn-wait 0.9s ease-in-out infinite; }}
@keyframes tvc-btn-wait {{
  0%, 100% {{ box-shadow: 0 0 0 0 var(--tvc-accent-ring), 0 3px 12px rgba(0,0,0,.3); }}
  50%      {{ box-shadow: 0 0 0 6px var(--tvc-accent-ring), 0 3px 12px rgba(0,0,0,.3); }}
}}
#{HOME_BUTTON} {{ transition: box-shadow .2s ease; }}
html.tvc-stage-busy #{HOME_BUTTON} {{ box-shadow: 0 0 0 3px var(--tvc-accent-ring), 0 3px 12px rgba(0,0,0,.3) !important; }}
@media (prefers-reduced-motion: reduce) {{
  #{CALENDAR_PAGE_ID}, .modal.{STAGE_CLASS} .modal-dialog {{ transition: none !important; }}
  #{EDIT_WINDOW}, #{EDIT_WINDOW}.tvc-card-out, #{EDIT_WINDOW}.tvc-card-back {{ animation: none !important; }}
}}
"""

_CONFIG = json.dumps({
    "windows": STAGE_WINDOWS,
    "extra": list(EXTRA_WINDOWS),
    "edit": EDIT_WINDOW,
    "editCancel": EDIT_CANCEL,
    "home": list(HOME_BUTTONS),
    "homeButton": HOME_BUTTON,
    "page": CALENDAR_PAGE_ID,
    "flipMs": int(FLIP_SECONDS * 1000),
})

PAGE_FLIP_SCRIPT: Final[str] = """<script>
(function () {
  var C = %s;
  var root = document.documentElement;
  var busy = false, editHiddenUntil = 0, turning = {}, swap = null, loading = null, settleTimer = 0;
  var seen = {};
  var winIds = [];
  for (var b in C.windows) { if (winIds.indexOf(C.windows[b]) < 0) winIds.push(C.windows[b]); }
  (C.extra || []).forEach(function (w) { if (winIds.indexOf(w) < 0) winIds.push(w); });

  function el(id) { return document.getElementById(id); }
  // dbc puts a Modal's id on its .modal-dialog; .show and our classes go on the .modal around it.
  function shell(id) {
    var n = el(id);
    if (!n || id === C.edit) return n;
    return n.closest('.modal');
  }
  function shown(id) {
    var n = shell(id);
    if (!n) return false;
    if (id === C.edit) return !!n.style.display && n.style.display !== 'none';
    return n.classList.contains('show');
  }
  function openWindows() { return winIds.filter(shown); }

  // The stage is where the calendar sits, down to the bottom of the right panel.
  // Offsets (not getBoundingClientRect) so a flipping calendar measures the same.
  function measure() {
    var rp = el('right-panel'), cal = el(C.page);
    if (!rp || !cal) return;
    var r = rp.getBoundingClientRect();
    var top = r.top + cal.offsetTop - rp.scrollTop;
    var left = r.left + cal.offsetLeft - rp.scrollLeft;
    var height = r.top + rp.clientHeight - 8 - top;
    var s = root.style;
    s.setProperty('--tvc-stage-top', top + 'px');
    s.setProperty('--tvc-stage-left', left + 'px');
    s.setProperty('--tvc-stage-width', Math.max(200, cal.offsetWidth) + 'px');
    s.setProperty('--tvc-stage-height', Math.max(200, height) + 'px');
  }

  function setLoading(btn, w) {
    clearLoading();
    btn.classList.add('tvc-stage-loading');
    loading = {btn: btn, w: w, until: Date.now() + 8000};
    setTimeout(sync, 8050);
  }
  function clearLoading() {
    if (loading) loading.btn.classList.remove('tvc-stage-loading');
    loading = null;
  }

  function setBusy(next) {
    if (next === busy) return;
    busy = next;
    clearTimeout(settleTimer);
    var cal = el(C.page);
    if (busy) {
      var rp = el('right-panel');
      if (rp && rp.scrollTop > 0) rp.scrollTop = 0;
      measure();
      if (!root.classList.contains('tvc-stage-armed')) {
        root.classList.add('tvc-stage-armed');
        if (cal) void cal.offsetWidth;          // start the flip from the armed card
      }
      root.classList.remove('tvc-stage-returning');
      root.classList.add('tvc-stage-busy');
      settled();
    } else {
      root.classList.add('tvc-stage-returning');
      root.classList.remove('tvc-stage-busy');
      settleTimer = setTimeout(function () {
        if (!busy) root.classList.remove('tvc-stage-returning', 'tvc-stage-armed');
      }, C.flipMs + 60);
    }
  }

  // Content that measured itself mid-flip (DataTables size their columns from the
  // rotated card) re-measures once the card lands.
  var settledTimer = 0;
  function settled() {
    clearTimeout(settledTimer);
    settledTimer = setTimeout(function () { window.dispatchEvent(new Event('resize')); }, C.flipMs + 40);
  }

  function sync() {
    var now = Date.now();
    winIds.forEach(function (w) {
      if (w === C.edit) { if (!shown(w)) delete turning[w]; return; }
      var n = shell(w);
      if (!n) { delete turning[w]; return; }
      if (!n.classList.contains('show')) {
        if (turning[w] && !n.classList.contains('tvc-turn')) n.classList.add('tvc-turn');
      } else if (!turning[w] && n.classList.contains('tvc-turn')) {
        n.classList.remove('tvc-turn');
      }
    });
    if (swap) {
      if (shown(swap.target)) {
        // The new window is ready (face down, behind): flip the card onto it.
        var from = swap.from; swap = null;
        from.forEach(function (o) { closeWindow(o, 'out'); });
        settled();
      } else if (now > swap.until) {
        swap = null;
      }
    }
    // A window that opened some other way (📊 on a search result, say) while
    // another was up: flip forward onto it, as a toolbar button would.
    if (!swap) {
      var up = openWindows(), fresh = up.filter(function (w) { return !seen[w]; });
      if (fresh.length) {
        var older = up.filter(function (w) { return seen[w] && !turning[w]; });
        if (older.length) { older.forEach(function (o) { closeWindow(o, 'out'); }); settled(); }
      }
    }
    seen = {};
    openWindows().forEach(function (w) { seen[w] = true; });
    if (loading && (shown(loading.w) || now > loading.until)) clearLoading();
    setBusy(winIds.some(function (w) {
      return shown(w) && !(w === C.edit && now < editHiddenUntil);
    }));
    if (busy) measure();
  }

  function clickCancel() { var c = el(C.editCancel); if (c) c.click(); }

  // mode 'out': flip forward onto another window; 'back': flip back to the calendar.
  function closeWindow(w, mode) {
    if (w === C.edit) {
      var n = el(C.edit);
      if (!n) return;
      turning[w] = true;
      n.classList.remove('tvc-card-out', 'tvc-card-back');
      n.classList.add(mode === 'out' ? 'tvc-card-out' : 'tvc-card-back');
      if (mode !== 'out') editHiddenUntil = Date.now() + C.flipMs + 400;
      setTimeout(clickCancel, C.flipMs);
      setTimeout(function () { n.classList.remove('tvc-card-out', 'tvc-card-back'); }, C.flipMs + 350);
      return;
    }
    if (mode === 'out') turning[w] = true;
    var ds = window.dash_clientside;
    if (ds && ds.set_props) ds.set_props(w, {is_open: false});
  }

  function home() {
    swap = null; clearLoading();
    openWindows().forEach(function (w) { closeWindow(w, 'back'); });
    sync();
  }

  window.addEventListener('click', function (e) {
    if (!e.target.closest) return;
    var btn = e.target.closest('button');
    var id = btn ? btn.id : '';
    var open = openWindows();
    if (id && C.windows[id]) {
      var w = C.windows[id];
      if (open.indexOf(w) >= 0) {
        // Its window is face up: flip back to the calendar.
        e.stopPropagation(); e.preventDefault();
        home();
        return;
      }
      // Dash opens the window face down; the card flips once it is there.
      setLoading(btn, w);
      if (open.length) { swap = {target: w, from: open, until: Date.now() + 8000}; }
      return;
    }
    if (id && C.home.indexOf(id) >= 0) {
      if (id === C.homeButton) { e.stopPropagation(); e.preventDefault(); }
      if (open.length) home();
      return;
    }
    if (open.length && e.target.closest('#calendar-search-results')) home();
  }, true);

  window.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && e.target && e.target.id === 'calendar-search' && openWindows().length) home();
  }, true);
  window.addEventListener('resize', function () { if (busy) measure(); });
  window.addEventListener('scroll', function () { if (busy) measure(); }, true);

  function start() {
    measure();
    new MutationObserver(sync).observe(document.body, {
      subtree: true, childList: true, attributes: true, attributeFilter: ['class', 'style']
    });
    sync();
  }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
  window.tvcStage = {sync: sync, measure: measure, home: home, isBusy: function () { return busy; }};
})();
</script>""" % _CONFIG
