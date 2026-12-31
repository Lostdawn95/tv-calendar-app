"""Calendar extras: episode badges, the filter button, the month/year wheel.

* **Badges** (🎬 Premiere, 🏁 Finale, ⏸ Break) are rendered by
  ``calendar_view``; their look is here.
* **Filter** (button beside 📅 Today): show or hide TV / Movies / Anime /
  Games, and "Unwatched only". Pure CSS classes on <html>, remembered in the
  browser, so it costs no server round trip and survives month changes.
* **Month / year wheel**: click the month title for an iPhone-style pair of
  3D rolling wheels; "Go" jumps there (``month-jump`` store → calendar). The
  title itself rolls in 3D whenever the month changes.
* **Auto-add**: a Search Media card made from a pasted link has its ➕
  clicked once, so pasting a link adds the title in one step.
"""
from __future__ import annotations

import json
from typing import Final

from dash import dcc, html

MONTH_JUMP_ID: Final[str] = "month-jump"
FILTER_BUTTON_ID: Final[str] = "calendar-filter-btn"
FILTER_MENU_ID: Final[str] = "calendar-filter-menu"

#: (key, label) of the filter chips. Kinds match the entries' tvc-ev--<kind>.
FILTER_KINDS: Final[tuple[tuple[str, str], ...]] = (
    ("tv", "📺 TV"), ("movie", "🎬 Movies"), ("anime", "🍥 Anime"), ("game", "🎮 Games"),
)


def filter_controls() -> list:
    """The ⏷ Filter button and its menu (for the toolbar row)."""
    chips = [html.Button(label, className="tvc-filter-chip", **{"data-filter": key})
             for key, label in FILTER_KINDS]
    return [
        html.Button(["Filter", html.Span(className="tvc-filter-count")], id=FILTER_BUTTON_ID,
                    n_clicks=0, className="tvc-today-btn tvc-filter-btn",
                    title="Show or hide TV, movies, anime, games, or watched entries"),
        html.Div(id=FILTER_MENU_ID, className="tvc-filter-menu", children=[
            html.Div("Show on the calendar", className="tvc-filter-title"),
            html.Div(chips, className="tvc-filter-chips"),
            html.Button([html.Span(className="tvc-filter-knob"), "Unwatched only"],
                        className="tvc-filter-unwatched", **{"data-filter": "unwatched"}),
            html.Button("Show everything", className="tvc-filter-reset", **{"data-filter": "reset"}),
        ]),
    ]


def month_jump_store() -> dcc.Store:
    return dcc.Store(id=MONTH_JUMP_ID, data=None)


def parse_jump(data) -> tuple[int, int] | None:
    """``(year, month)`` from a month-jump store value, or None."""
    try:
        year, month = (int(x) for x in str((data or {}).get("month", "")).split("-"))
    except (ValueError, AttributeError):
        return None
    if 1 <= month <= 12 and 1900 <= year <= 2200:
        return year, month
    return None


_KIND_HIDE = "\n".join(
    f"html.tvc-hide-{k} #calendar-grid .tvc-ev--{k} {{ display: none !important; }}"
    for k, _ in FILTER_KINDS)

CALENDAR_EXTRAS_CSS: Final[str] = """
/* ======================================================================
   CALENDAR EXTRAS (ui/calendar_extras.py)
   ====================================================================== */
/* 🎬 / 🏁 / ⏸ episode badges */
.tvc-ev-mark { display: inline-flex; align-items: center; gap: 2px; padding: 0 6px; border-radius: 999px;
  font-size: 9.5px; font-weight: 800; letter-spacing: .02em; line-height: 15px; white-space: nowrap;
  color: #fff; }
.tvc-ev-mark--premiere { background: #16A34A; }
.tvc-ev-mark--finale { background: #DC2626; }
.tvc-ev-mark--break { background: #D97706; }
/* 💾 on disk · 📼 recap */
.tvc-ev-disk { display: inline-flex; align-items: center; padding: 0 5px; border-radius: 999px;
  font-size: 9.5px; font-weight: 800; line-height: 15px; white-space: nowrap;
  background: rgba(37, 99, 235, .14); color: #2563EB; border: 1px solid rgba(37, 99, 235, .35); }
body:has(#theme-toggle input:checked) .tvc-ev-disk { color: #93C5FD; background: rgba(147, 197, 253, .12);
  border-color: rgba(147, 197, 253, .35); }
/* ⏰ anime drop time (sync/drop_times.py) */
.tvc-ev-drop { display: inline-flex; align-items: center; padding: 0 5px; border-radius: 999px;
  font-size: 9.5px; font-weight: 700; line-height: 15px; white-space: nowrap; cursor: help;
  background: rgba(124, 58, 237, .12); color: #6D28D9; border: 1px solid rgba(124, 58, 237, .3); }
body:has(#theme-toggle input:checked) .tvc-ev-drop { color: #C4B5FD; background: rgba(196, 181, 253, .12);
  border-color: rgba(196, 181, 253, .35); }
.tvc-ev-recap { display: inline-flex; align-items: center; justify-content: center; padding: 0 5px;
  height: 15px; border-radius: 999px; border: 1px solid rgba(22, 163, 74, .55); background: transparent;
  font-size: 10px; line-height: 13px; cursor: pointer; transition: background .15s, transform .15s; }
.tvc-ev-recap:hover { background: rgba(22, 163, 74, .18); transform: scale(1.08); }

/* Filter button + menu */
.tvc-filter-btn { display: inline-flex; align-items: center; gap: 6px; }
.tvc-filter-btn::before { content: "⏷"; font-size: 11px; opacity: .7; }
.tvc-filter-count:empty { display: none; }
.tvc-filter-count { min-width: 18px; height: 18px; padding: 0 5px; border-radius: 999px; font-size: 11px;
  line-height: 18px; background: var(--tvc-accent-solid); color: #fff; text-align: center; }
html.tvc-filtering .tvc-filter-btn { border-color: var(--tvc-accent); color: var(--tvc-accent); }
.tvc-filter-menu { display: none; position: absolute; top: 36px; left: 0; z-index: 10000; width: 300px;
  padding: 12px; border-radius: 14px; background: var(--tvc-surface); border: 1px solid var(--tvc-border);
  box-shadow: 0 14px 34px rgba(16,24,40,.25); }
.tvc-filter-menu.tvc-open { display: block; }
.tvc-filter-title { font-size: 11px; font-weight: 750; text-transform: uppercase; letter-spacing: .05em;
  color: var(--tvc-text-2); margin-bottom: 8px; }
.tvc-filter-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
.tvc-filter-chip { border: 1px solid var(--tvc-accent-solid); background: var(--tvc-accent-solid); color: #fff;
  border-radius: 999px; padding: 3px 11px; font-size: 12.5px; font-weight: 650; cursor: pointer; }
.tvc-filter-chip.tvc-off { background: var(--tvc-surface); color: var(--tvc-text-3);
  border-color: var(--tvc-border-strong); text-decoration: line-through; }
.tvc-filter-unwatched { display: flex; align-items: center; gap: 8px; width: 100%; border: 0; padding: 6px 2px;
  background: transparent; color: var(--tvc-text); font-size: 13px; font-weight: 650; cursor: pointer; }
.tvc-filter-knob { position: relative; width: 34px; height: 20px; border-radius: 999px; flex: 0 0 auto;
  background: var(--tvc-surface-3); border: 1px solid var(--tvc-border); transition: background .15s; }
.tvc-filter-knob::after { content: ""; position: absolute; top: 2px; left: 2px; width: 14px; height: 14px;
  border-radius: 50%; background: #fff; box-shadow: 0 1px 3px rgba(0,0,0,.3); transition: transform .15s; }
html.tvc-only-unwatched .tvc-filter-knob { background: var(--tvc-accent-solid); }
html.tvc-only-unwatched .tvc-filter-knob::after { transform: translateX(14px); }
.tvc-filter-reset { margin-top: 6px; border: 0; background: transparent; color: var(--tvc-accent);
  font-size: 12px; font-weight: 650; cursor: pointer; padding: 2px; }
__KIND_HIDE__
html.tvc-only-unwatched #calendar-grid .tvc-ev:has(.tvc-ev-check input:checked) { display: none !important; }

/* Month title: click for the wheel; it rolls in 3D when the month changes */
#month-title { cursor: pointer; perspective: 600px; user-select: none; }
#month-title::after { content: " ▾"; font-size: 14px; opacity: .45; }
#month-title:hover { color: var(--tvc-accent); }
#month-title.tvc-roll-up { animation: tvc-roll-up .45s cubic-bezier(.3,.7,.3,1); }
#month-title.tvc-roll-down { animation: tvc-roll-down .45s cubic-bezier(.3,.7,.3,1); }
@keyframes tvc-roll-up { from { transform: perspective(600px) rotateX(-80deg); opacity: 0; }
  to { transform: perspective(600px) rotateX(0); opacity: 1; } }
@keyframes tvc-roll-down { from { transform: perspective(600px) rotateX(80deg); opacity: 0; }
  to { transform: perspective(600px) rotateX(0); opacity: 1; } }

/* The iPhone-style wheel picker (built by CALENDAR_EXTRAS_SCRIPT) */
.tvc-wheel-pop { position: fixed; z-index: 12500; width: 320px; padding: 14px 14px 12px; border-radius: 18px;
  background: var(--tvc-surface); border: 1px solid var(--tvc-border); box-shadow: 0 24px 60px rgba(0,0,0,.35);
  transform-origin: 50% 0; animation: tvc-wheel-in .22s cubic-bezier(.2,.8,.2,1); }
@keyframes tvc-wheel-in { from { opacity: 0; transform: perspective(800px) rotateX(-25deg) translateY(-6px); }
  to { opacity: 1; transform: none; } }
.tvc-wheels { position: relative; display: flex; gap: 6px; height: 200px; }
.tvc-wheel { position: relative; flex: 1 1 0; height: 200px; overflow-y: scroll; scroll-snap-type: y mandatory;
  scrollbar-width: none; perspective: 420px; outline: none;
  -webkit-mask-image: linear-gradient(180deg, transparent 0%, #000 30%, #000 70%, transparent 100%);
          mask-image: linear-gradient(180deg, transparent 0%, #000 30%, #000 70%, transparent 100%); }
.tvc-wheel[data-w="y"] { flex: 0 0 96px; }
.tvc-wheel::-webkit-scrollbar { display: none; }
.tvc-wheel-pad { height: 80px; }
.tvc-wheel-item { height: 40px; line-height: 40px; text-align: center; scroll-snap-align: center;
  font-size: 19px; font-weight: 650; color: var(--tvc-text); cursor: pointer; backface-visibility: hidden;
  will-change: transform, opacity; }
.tvc-wheel-item.tvc-now { color: var(--tvc-accent); }
.tvc-wheel-band { position: absolute; left: 0; right: 0; top: 80px; height: 40px; border-radius: 10px;
  background: var(--tvc-surface-2); border: 1px solid var(--tvc-border); pointer-events: none; z-index: -1; }
.tvc-wheels { isolation: isolate; }
.tvc-wheel-actions { display: flex; justify-content: space-between; align-items: center; margin-top: 12px; gap: 8px; }
.tvc-wheel-actions button { border: 1px solid var(--tvc-border-strong); background: var(--tvc-surface);
  color: var(--tvc-text); border-radius: 999px; padding: 5px 14px; font-size: 13px; font-weight: 650; cursor: pointer; }
.tvc-wheel-actions .tvc-wheel-go { background: var(--tvc-accent-solid); border-color: var(--tvc-accent-solid); color: #fff; }
.tvc-wheel-actions .tvc-wheel-today { margin-right: auto; }
@media (prefers-reduced-motion: reduce) {
  #month-title.tvc-roll-up, #month-title.tvc-roll-down, .tvc-wheel-pop { animation: none !important; }
}

/* A note under Search Media when a pasted link is being added */
.tvc-link-note { font-size: 12.5px; color: var(--tvc-text-2); margin-top: 4px; }
.tvc-link-note--error { color: #DC2626; padding: 8px 4px; }
""".replace("__KIND_HIDE__", _KIND_HIDE)


_CONFIG = json.dumps({
    "jump": MONTH_JUMP_ID,
    "filterButton": FILTER_BUTTON_ID,
    "filterMenu": FILTER_MENU_ID,
    "kinds": [k for k, _ in FILTER_KINDS],
})

CALENDAR_EXTRAS_SCRIPT: Final[str] = """<script>
(function () {
  var C = %s;
  var root = document.documentElement;
  var MONTHS = ['January','February','March','April','May','June','July','August',
                'September','October','November','December'];
  function el(id) { return document.getElementById(id); }
  function store(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function load(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }

  // ---------------------------------------------------------------- filters
  var hidden = {}, unwatched = false;
  try { hidden = JSON.parse(load('tvc-filter-hidden') || '{}') || {}; } catch (e) { hidden = {}; }
  unwatched = load('tvc-filter-unwatched') === '1';
  function applyFilters() {
    var n = 0;
    C.kinds.forEach(function (k) {
      root.classList.toggle('tvc-hide-' + k, !!hidden[k]);
      if (hidden[k]) n++;
    });
    root.classList.toggle('tvc-only-unwatched', unwatched);
    if (unwatched) n++;
    root.classList.toggle('tvc-filtering', n > 0);
    var count = document.querySelector('#' + C.filterButton + ' .tvc-filter-count');
    if (count) count.textContent = n ? String(n) : '';
    var chips = document.querySelectorAll('.tvc-filter-chip[data-filter]');
    for (var i = 0; i < chips.length; i++) {
      chips[i].classList.toggle('tvc-off', !!hidden[chips[i].getAttribute('data-filter')]);
    }
    store('tvc-filter-hidden', JSON.stringify(hidden));
    store('tvc-filter-unwatched', unwatched ? '1' : '0');
  }
  function menu() { return el(C.filterMenu); }

  // ---------------------------------------------------------------- wheel picker
  var pop = null;
  function currentShown() {
    var t = el('month-title'), text = t ? t.textContent.trim() : '';
    var m = text.match(/([A-Za-z]+)\\s+(\\d{4})/);
    var now = new Date();
    if (!m || MONTHS.indexOf(m[1]) < 0) return {m: now.getMonth(), y: now.getFullYear()};
    return {m: MONTHS.indexOf(m[1]), y: parseInt(m[2], 10)};
  }
  function wheel(kind, values, labels, selected) {
    var w = document.createElement('div');
    w.className = 'tvc-wheel'; w.setAttribute('data-w', kind); w.tabIndex = 0;
    var pad = function () { var p = document.createElement('div'); p.className = 'tvc-wheel-pad'; return p; };
    w.appendChild(pad());
    var now = new Date();
    values.forEach(function (v, i) {
      var it = document.createElement('div');
      it.className = 'tvc-wheel-item';
      it.textContent = labels[i];
      it.setAttribute('data-v', v);
      if ((kind === 'm' && v === now.getMonth()) || (kind === 'y' && v === now.getFullYear())) it.classList.add('tvc-now');
      it.addEventListener('click', function () { w.scrollTo({top: i * 40, behavior: 'smooth'}); });
      w.appendChild(it);
    });
    w.appendChild(pad());
    var raf = 0;
    w.addEventListener('scroll', function () { cancelAnimationFrame(raf); raf = requestAnimationFrame(function () { roll(w); }); });
    w.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        w.scrollBy({top: e.key === 'ArrowDown' ? 40 : -40, behavior: 'smooth'});
      }
    });
    w._select = function (v, smooth) {
      var i = values.indexOf(v);
      if (i >= 0) w.scrollTo({top: i * 40, behavior: smooth ? 'smooth' : 'auto'});
    };
    w._value = function () {
      var i = Math.max(0, Math.min(values.length - 1, Math.round(w.scrollTop / 40)));
      return values[i];
    };
    setTimeout(function () { w._select(selected, false); roll(w); }, 0);
    return w;
  }
  // The 3D cylinder: every item tilts by its distance from the centre line.
  function roll(w) {
    var items = w.querySelectorAll('.tvc-wheel-item'), mid = w.scrollTop + 100;
    for (var i = 0; i < items.length; i++) {
      var d = (items[i].offsetTop + 20 - mid) / 40;
      var a = Math.max(-80, Math.min(80, d * 22));
      items[i].style.transform = 'rotateX(' + (-a) + 'deg) translateZ(' + (-Math.abs(d) * 6) + 'px)';
      items[i].style.opacity = String(Math.max(0.15, 1 - Math.abs(d) * 0.28));
    }
  }
  function closePicker() { if (pop) { pop.remove(); pop = null; } }
  function go(y, m) {
    closePicker();
    var ds = window.dash_clientside;
    if (window.tvcStage && window.tvcStage.isBusy()) window.tvcStage.home();
    var value = y + '-' + (m + 1 < 10 ? '0' : '') + (m + 1);
    if (ds && ds.set_props) ds.set_props(C.jump, {data: {month: value, t: Date.now()}});
  }
  function openPicker() {
    if (pop) { closePicker(); return; }
    var t = el('month-title'); if (!t) return;
    var cur = currentShown(), now = new Date();
    var y0 = Math.min(cur.y, now.getFullYear()) - 5, y1 = Math.max(cur.y, now.getFullYear()) + 6;
    var years = [], ylabels = [];
    for (var y = y0; y <= y1; y++) { years.push(y); ylabels.push(String(y)); }
    pop = document.createElement('div');
    pop.className = 'tvc-wheel-pop';
    pop.setAttribute('role', 'dialog');
    var box = document.createElement('div'); box.className = 'tvc-wheels';
    var band = document.createElement('div'); band.className = 'tvc-wheel-band';
    var mw = wheel('m', [0,1,2,3,4,5,6,7,8,9,10,11], MONTHS, cur.m);
    var yw = wheel('y', years, ylabels, cur.y);
    box.appendChild(band); box.appendChild(mw); box.appendChild(yw);
    pop.appendChild(box);
    var act = document.createElement('div'); act.className = 'tvc-wheel-actions';
    function btn(text, cls, fn) {
      var b = document.createElement('button'); b.type = 'button'; b.textContent = text; b.className = cls;
      b.addEventListener('click', fn); act.appendChild(b); return b;
    }
    btn('This month', 'tvc-wheel-today', function () { mw._select(now.getMonth(), true); yw._select(now.getFullYear(), true); });
    btn('Cancel', 'tvc-wheel-cancel', closePicker);
    btn('Go', 'tvc-wheel-go', function () { go(yw._value(), mw._value()); });
    pop.appendChild(act);
    document.body.appendChild(pop);
    var r = t.getBoundingClientRect();
    var left = Math.max(8, Math.min(window.innerWidth - 328, r.left + r.width / 2 - 160));
    pop.style.left = left + 'px';
    pop.style.top = (r.bottom + 8) + 'px';
    pop.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); go(yw._value(), mw._value()); }
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closePicker(); }
    });
    mw.focus();
  }

  // Roll the title when the month changes (up = forward, down = back).
  var lastKey = null;
  function watchTitle() {
    var t = el('month-title'); if (!t || t._tvcRoll) return;
    t._tvcRoll = true;
    var c = currentShown(); lastKey = c.y * 12 + c.m;
    new MutationObserver(function () {
      var s = currentShown(), key = s.y * 12 + s.m;
      if (key === lastKey) return;
      var cls = key > lastKey ? 'tvc-roll-up' : 'tvc-roll-down';
      lastKey = key;
      t.classList.remove('tvc-roll-up', 'tvc-roll-down');
      void t.offsetWidth;
      t.classList.add(cls);
    }).observe(t, {childList: true, characterData: true, subtree: true});
    t.addEventListener('animationend', function () { t.classList.remove('tvc-roll-up', 'tvc-roll-down'); });
  }

  // ---------------------------------------------------------------- clicks
  document.addEventListener('click', function (e) {
    if (!e.target.closest) return;
    if (e.target.closest('#month-title')) { openPicker(); return; }
    if (pop && !e.target.closest('.tvc-wheel-pop')) closePicker();

    var f = e.target.closest('[data-filter]');
    if (f && f.closest('#' + C.filterMenu)) {
      var k = f.getAttribute('data-filter');
      if (k === 'unwatched') unwatched = !unwatched;
      else if (k === 'reset') { hidden = {}; unwatched = false; }
      else hidden[k] = !hidden[k];
      applyFilters();
      return;
    }
    var m = menu();
    if (e.target.closest('#' + C.filterButton)) { if (m) m.classList.toggle('tvc-open'); return; }
    if (m && m.classList.contains('tvc-open') && !e.target.closest('#' + C.filterMenu)) m.classList.remove('tvc-open');
  });
  window.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    var m = menu(); if (m) m.classList.remove('tvc-open');
  });
  window.addEventListener('resize', closePicker);

  // ---------------------------------------------------------------- auto-add + setup
  function scan() {
    var adds = document.querySelectorAll('.tvc-autoadd:not([data-done])');
    for (var i = 0; i < adds.length; i++) {
      (function (b) { b.setAttribute('data-done', '1'); setTimeout(function () { b.click(); }, 60); })(adds[i]);
    }
    watchTitle();
    if (el(C.filterButton) && !el(C.filterButton)._tvcInit) { el(C.filterButton)._tvcInit = true; applyFilters(); }
  }
  function start() {
    applyFilters();
    new MutationObserver(scan).observe(document.body, {childList: true, subtree: true});
    scan();
  }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
  window.tvcCalendarExtras = {applyFilters: applyFilters, openPicker: openPicker, go: go};
})();
</script>""" % _CONFIG
