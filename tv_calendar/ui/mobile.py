"""📱 Phone layout: the same app, rearranged for a narrow screen.

Below ``PHONE_MAX_WIDTH`` (a phone, or the Android app's WebView):

* the widget column becomes a drawer, opened with the 🧩 toolbar button and
  closed by tapping outside it;
* the toolbar and the Today/filter/search row stay fixed at the top and are
  spread evenly across the width;
* the calendar becomes an agenda: one full-width row per day ("SAT 5" then
  its episodes), days with nothing on them fold to a thin line, and it scrolls
  to today when the current month opens;
* toolbar windows fill the screen under the toolbar; toasts span the width.

Desktop is untouched: every rule sits inside one media query, and the drawer
button is hidden outside it. The page already has the viewport meta tag
(Dash adds ``width=device-width, initial-scale=1``).
"""
from __future__ import annotations

from typing import Final

from dash import html

from .page_flip import CALENDAR_PAGE_ID, STAGE_CLASS

PHONE_MAX_WIDTH: Final[int] = 820
DRAWER_BUTTON_ID: Final[str] = "phone-drawer-btn"

#: Toolbar buttons left to right on a phone (the drawer button first).
TOOLBAR_ORDER: Final[tuple[str, ...]] = (
    DRAWER_BUTTON_ID,
    # the desktop toolbar's order (ui/toolbar.py)
    "collapse-right-header-btn",
    "edit-excel-btn",
    "open-mal-btn",
    "open-screen-radar-btn",
    "open-igdb-btn",
    "open-youtube-trailers-btn",
    "open-upnext-btn",
    "open-stats-btn",
    "open-library-btn",
    "open-diagnostics-btn",
)
_BAR = 42      # toolbar row height (px)
_ROW2 = 40     # Today / filter / search row
_TOP = _BAR + _ROW2


def drawer_button() -> html.Button:
    return html.Button("🧩", id=DRAWER_BUTTON_ID, n_clicks=0, title="Widgets",
                       className="tvc-drawer-btn")


def _toolbar_rules() -> str:
    n = len(TOOLBAR_ORDER) - 1
    return "\n".join(
        f"  #{bid} {{ left: calc(6px + {i} * ((100vw - 44px) / {n})) !important; }}"
        for i, bid in enumerate(TOOLBAR_ORDER)
    )


MOBILE_CSS: Final[str] = """
/* ======================================================================
   📱 PHONE LAYOUT (ui/mobile.py)
   ====================================================================== */
#right-panel > button#__BTN__ { display: none !important; }
@media (max-width: __MAX__px) {
  html, body { overflow: hidden; overscroll-behavior: none; }
  #themed-content, #themed-content > div { height: 100dvh !important; }

  /* ---- widget column -> drawer ---- */
  #left-panel {
    position: fixed !important; top: 0; left: 0; z-index: 30000;
    width: min(92vw, 420px) !important; height: 100dvh !important;
    overflow-y: auto !important; overscroll-behavior: contain;
    background: var(--tvc-page); padding: 8px !important; gap: 6px !important;
    box-shadow: 0 0 40px rgba(0,0,0,.35);
    transform: translateX(-105%); transition: transform .28s cubic-bezier(.3,.7,.2,1);
  }
  html.tvc-drawer-open #left-panel { transform: none; }
  html.tvc-drawer-open body::after {
    content: ""; position: fixed; inset: 0; z-index: 29999; background: rgba(15,23,42,.45);
  }
  #left-panel > .card { flex: 0 0 auto !important; height: auto !important; max-height: none !important; }
  #left-panel .card-header button { font-size: 15px !important; padding: 10px 12px !important; }

  /* ---- right panel = the whole screen ---- */
  #right-panel {
    width: 100% !important; height: 100dvh !important;
    overflow-y: auto !important; overflow-x: hidden !important;
    -webkit-overflow-scrolling: touch;
  }

  /* ---- fixed toolbar + search row ---- */
  #right-panel::before {
    content: ""; position: fixed; top: 0; left: 0; right: 0; height: __TOP__px; z-index: 9998;
    background: var(--tvc-page); border-bottom: 1px solid var(--tvc-border);
    box-shadow: 0 4px 14px rgba(15,23,42,.08);
  }
  #right-panel > button#__BTN__ { display: inline-flex !important; }
  #right-panel > button[id$="-btn"] {
    position: fixed !important; top: 6px !important; margin: 0 !important; z-index: 9999 !important;
    width: 31px !important; height: 31px !important; font-size: 15px !important;
  }
__TOOLBAR__
  .tvc-cs {
    position: fixed !important; top: __BAR__px !important; left: 6px !important; right: 6px !important;
    gap: 6px !important; z-index: 9999 !important;
  }
  .tvc-cs-input { width: auto !important; flex: 1 1 auto; min-width: 0; font-size: 16px !important; }
  .tvc-today-btn { padding: 0 10px !important; }
  .tvc-cs-results--open { position: fixed !important; top: __TOP__px !important; left: 6px !important;
    right: 6px !important; width: auto !important; max-height: 70dvh !important; }
  #calendar-focus-banner { position: fixed; top: __TOP__px; left: 6px; right: 6px; z-index: 9999; }

  /* ---- month header, compact ---- */
  #right-header-panel > div { padding: calc(__TOP__px + 6px) 8px 0 !important; gap: 6px 8px !important;
    justify-content: center !important; }
  #right-header-panel > div > div:first-child { width: 100% !important; justify-content: space-between; gap: 4px !important; }
  #month-title { font-size: 21px !important; margin: 0 !important; min-width: 0 !important; flex: 1 1 auto; }
  #previous-month, #next-month { font-size: 0 !important; padding: 0 !important; width: 40px; height: 36px; }
  #previous-month::before { content: "‹"; font-size: 24px; line-height: 1; }
  #next-month::before { content: "›"; font-size: 24px; line-height: 1; }
  #right-header-panel > div > div:last-child { width: 100%; justify-content: center; gap: 6px 8px !important; font-size: 12px; }
  #previous-days-input, #ahead-days-input { width: 58px !important; height: 30px !important; font-size: 14px !important; }
  #refresh-updatable-button { margin-left: 0 !important; font-size: 12px !important; padding: 5px 9px !important; }
  html.tvc-stage-busy #right-header-panel { visibility: hidden; }

  /* ---- calendar -> agenda ---- */
  #__PAGE__ { width: 100% !important; padding: 6px 6px 40px !important; overflow-x: hidden !important; }
  #calendar-grid, #calendar-grid > tbody, #calendar-grid tr { display: block !important; width: 100% !important; }
  #calendar-grid { border-spacing: 0 !important; }
  #calendar-grid tr.tvc-cal-head-row, #calendar-grid td.tvc-day--blank { display: none !important; }
  #calendar-grid td.tvc-day { display: block !important; width: auto !important; margin: 0 0 6px; border-radius: 12px; }
  .tvc-day-inner { display: flex; align-items: flex-start; gap: 10px; min-height: 0 !important; padding: 8px 10px !important; }
  .tvc-day-num {
    flex: 0 0 44px; flex-direction: column; height: auto !important; min-height: 40px;
    margin: 0 !important; padding: 3px 0 !important; border-radius: 10px !important;
    font-size: 17px !important; line-height: 1.05;
  }
  .tvc-day-num::before { content: attr(data-wd); font-size: 10px; font-weight: 700; letter-spacing: .08em;
    text-transform: uppercase; opacity: .75; }
  .tvc-day-events { flex: 1 1 auto; min-width: 0; gap: 5px !important; }
  #calendar-grid td.tvc-day--empty .tvc-day-inner { padding: 3px 10px !important; }
  #calendar-grid td.tvc-day--empty .tvc-day-num { min-height: 0; flex-direction: row; gap: 6px; flex-basis: auto;
    padding: 2px 8px !important; font-size: 13px !important; }
  #calendar-grid td.tvc-day--empty { box-shadow: none; opacity: .8; }
  .tvc-ev { font-size: 15px !important; line-height: 21px !important; padding: 6px 8px !important; }
  .tvc-ev-check input[type="checkbox"] { width: 20px !important; height: 20px !important; }
  #calendar-grid .tvc-ev--game .tvc-ev-name { font-size: 14px !important; }

  /* ---- windows fill the screen under the toolbar ---- */
  .modal.__STAGE__, #edit-modal {
    top: __TOP__px !important; left: 0 !important; width: 100vw !important;
    height: calc(100dvh - __TOP__px) !important;
  }
  .modal.__STAGE__ .modal-content { border-radius: 0 !important; border-left: 0; border-right: 0; }
  .modal.__STAGE__ .modal-body { overflow-x: auto; padding: 10px !important; }
  .modal.__STAGE__ .modal-title { font-size: 17px; }
  .modal:not(.tvc-stage) .modal-dialog { margin: 8px !important; max-width: none !important; }
  #date-releases-content { width: 92vw !important; }
  #edit-modal > div { width: min(360px, 94vw) !important; }

  /* ---- toasts across the bottom ---- */
  #toast-stack { left: 8px !important; right: 8px !important; bottom: 8px !important; }
  #toast-stack > .toast { width: auto !important; max-width: none !important; }

  /* no hover trailers / hover cards on touch */
  .tvc-tp { display: none !important; }
}
""".replace("__MAX__", str(PHONE_MAX_WIDTH)).replace("__BTN__", DRAWER_BUTTON_ID).replace("__TOOLBAR__", _toolbar_rules()) \
   .replace("__TOP__", str(_TOP)).replace("__BAR__", str(_BAR)) \
   .replace("__STAGE__", STAGE_CLASS).replace("__PAGE__", CALENDAR_PAGE_ID)

MOBILE_SCRIPT: Final[str] = """<script>
(function () {
  var Q = window.matchMedia('(max-width: __MAX__px)');
  var root = document.documentElement;
  function setDrawer(open) { root.classList.toggle('tvc-drawer-open', !!open); }
  document.addEventListener('click', function (e) {
    var t = e.target;
    if (t.closest && t.closest('#__BTN__')) { setDrawer(!root.classList.contains('tvc-drawer-open')); return; }
    if (root.classList.contains('tvc-drawer-open') && !(t.closest && t.closest('#left-panel'))) {
      setDrawer(false); e.preventDefault(); e.stopPropagation();
    }
  }, true);
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') setDrawer(false); });
  // Any toolbar window closes the drawer.
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('#right-panel > button');
    if (b && b.id !== '__BTN__') setDrawer(false);
  });

  // Agenda: bring today to the top when the current month (re)opens.
  var lastTitle = null;
  function toToday() {
    if (!Q.matches) return;
    var title = document.getElementById('month-title');
    var t = (title ? title.textContent : '') + '|' + (document.querySelector('#calendar-grid .tvc-ev') ? 1 : 0);
    if (t === lastTitle) return;
    lastTitle = t;
    var rp = document.getElementById('right-panel');
    var today = document.querySelector('#calendar-grid td.tvc-day--today');
    if (!rp) return;
    if (!today) { rp.scrollTop = 0; return; }
    var y = today.getBoundingClientRect().top - rp.getBoundingClientRect().top + rp.scrollTop;
    rp.scrollTop = Math.max(0, y - __TOP__ - 8);
  }
  function align() {   // once now, once more after late renders settle
    var before = lastTitle; toToday();
    if (lastTitle !== before) setTimeout(function () { var k = lastTitle; lastTitle = null; toToday(); lastTitle = k; }, 700);
  }
  var timer = 0;
  new MutationObserver(function () { clearTimeout(timer); timer = setTimeout(align, 120); })
    .observe(document.documentElement, {childList: true, subtree: true});
})();
</script>""".replace("__MAX__", str(PHONE_MAX_WIDTH)).replace("__BTN__", DRAWER_BUTTON_ID) \
    .replace("__TOP__", str(_TOP))
