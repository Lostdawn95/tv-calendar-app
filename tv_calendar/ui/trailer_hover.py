"""Trailer on hover: rest the pointer on a calendar entry to watch its trailer.

After ``HOVER_TRAILER_DELAY_MS`` on an entry, a small popup opens beside it
and plays the trailer muted (click the video for sound, or "YouTube ↗" for
the full page). Moving onto the popup keeps it open; moving away closes it
and stops the video. Hovering another entry switches to its trailer.

Which trailer: each entry carries ``data-trailer="kind|tmdb id|season|title"``
(ui/calendar_view.py ``trailer_ref``). The popup asks ``/trailer-video``
(callbacks/trailer_links.py), which picks TMDB's trailer for that season,
film or show, or searches YouTube for games and anything TMDB lacks
(api/trailers.py ``trailer_video``). Each title is looked up once per page.

The ▶ Trailer buttons on the widget cards and the toolbar's ▶ IGN button are
separate and unchanged. ``HOVER_TRAILERS=0`` turns this off.
"""
from __future__ import annotations

import json
from typing import Final

from .. import config

POPUP_ID: Final[str] = "tvc-trailer-pop"

TRAILER_HOVER_CSS: Final[str] = """
/* ======================================================================
   TRAILER ON HOVER (ui/trailer_hover.py)
   ====================================================================== */
.tvc-tp {
  position: fixed; z-index: 12000; width: 420px; max-width: calc(100vw - 24px);
  border-radius: 14px; overflow: hidden;
  background: var(--tvc-surface); color: var(--tvc-text);
  border: 1px solid var(--tvc-border);
  box-shadow: 0 18px 50px rgba(15,23,42,.30);
  opacity: 0; transform: translateY(6px) scale(.97); pointer-events: none;
  transition: opacity .16s ease, transform .16s ease;
}
.tvc-tp--open { opacity: 1; transform: none; pointer-events: auto; }
.tvc-tp-head { display: flex; align-items: center; gap: 8px; padding: 7px 10px 7px 12px;
  font-size: 12.5px; border-bottom: 1px solid var(--tvc-border); }
.tvc-tp-badge { background: #FF0033; color: #fff; border-radius: 6px; padding: 1px 6px;
  font-size: 10.5px; font-weight: 800; letter-spacing: .02em; }
.tvc-tp-title { flex: 1; min-width: 0; font-weight: 700; overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap; }
.tvc-tp-open { font-weight: 650; white-space: nowrap; color: var(--tvc-accent) !important; }
.tvc-tp-frame { position: relative; aspect-ratio: 16 / 9; background: #000; }
.tvc-tp-frame iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; }
.tvc-tp-msg { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
  gap: 10px; padding: 0 18px; text-align: center; color: #CBD5E1; font-size: 13px; }
.tvc-tp-msg a { color: #A5B4FC !important; font-weight: 650; }
.tvc-tp-spin { width: 22px; height: 22px; border-radius: 50%; border: 3px solid rgba(255,255,255,.18);
  border-top-color: #fff; animation: tvc-tp-spin .8s linear infinite; }
@keyframes tvc-tp-spin { to { transform: rotate(360deg); } }
#calendar-grid .tvc-ev.tvc-ev--trailer { box-shadow: 0 0 0 2px var(--tvc-accent-ring); }
"""

_CONFIG = json.dumps({
    "delay": max(150, int(getattr(config, "HOVER_TRAILER_DELAY_MS", 650))),
    "popup": POPUP_ID,
})

TRAILER_HOVER_SCRIPT: Final[str] = """<script>
(function () {
  var C = %s;
  var cache = {}, pop = null, frame = null, titleEl = null, openEl = null;
  var current = null, showTimer = 0, hideTimer = 0, seq = 0;

  function build() {
    if (pop) return;
    pop = document.createElement('div');
    pop.id = C.popup; pop.className = 'tvc-tp';
    var head = document.createElement('div'); head.className = 'tvc-tp-head';
    var badge = document.createElement('span'); badge.className = 'tvc-tp-badge'; badge.textContent = '\\u25B6 Trailer';
    titleEl = document.createElement('span'); titleEl.className = 'tvc-tp-title';
    openEl = document.createElement('a'); openEl.className = 'tvc-tp-open';
    openEl.target = '_blank'; openEl.rel = 'noopener noreferrer'; openEl.textContent = 'YouTube \\u2197';
    head.appendChild(badge); head.appendChild(titleEl); head.appendChild(openEl);
    frame = document.createElement('div'); frame.className = 'tvc-tp-frame';
    pop.appendChild(head); pop.appendChild(frame);
    pop.addEventListener('pointerenter', function () { clearTimeout(hideTimer); });
    pop.addEventListener('pointerleave', function () { scheduleHide(250); });
    document.body.appendChild(pop);
  }

  function parse(ref) {
    var p = (ref || '').split('|');
    return {kind: p[0] || '', id: p[1] || '', season: p[2] || '', title: p.slice(3).join('|')};
  }

  function lookup(ref) {
    if (!cache[ref]) {
      var r = parse(ref);
      var q = 'kind=' + encodeURIComponent(r.kind) + '&id=' + encodeURIComponent(r.id) +
              '&season=' + encodeURIComponent(r.season) + '&title=' + encodeURIComponent(r.title);
      cache[ref] = fetch('/trailer-video?' + q).then(function (res) { return res.json(); })
        .catch(function () { delete cache[ref]; return {video: null, url: ''}; });
    }
    return cache[ref];
  }

  function message(nodes) {
    frame.textContent = '';
    var m = document.createElement('div'); m.className = 'tvc-tp-msg';
    nodes.forEach(function (n) { m.appendChild(n); });
    frame.appendChild(m);
  }
  function text(t) { var s = document.createElement('span'); s.textContent = t; return s; }

  function place(chip) {
    var r = chip.getBoundingClientRect();
    var w = pop.offsetWidth || 420, h = pop.offsetHeight || 280, m = 12;
    var x = r.right + 10;
    if (x + w > window.innerWidth - m) x = r.left - w - 10;
    if (x < m) x = Math.min(Math.max(m, r.left), window.innerWidth - w - m);
    var y = Math.min(Math.max(m, r.top - 24), window.innerHeight - h - m);
    pop.style.left = x + 'px'; pop.style.top = y + 'px';
  }

  function show(chip) {
    build();
    var ref = chip.getAttribute('data-trailer'), r = parse(ref), mine = ++seq;
    if (current && current !== chip) current.classList.remove('tvc-ev--trailer');
    current = chip; chip.classList.add('tvc-ev--trailer');
    titleEl.textContent = r.title + (r.season && (r.kind === 'tv' || r.kind === 'anime') ? '  \\u00B7  Season ' + r.season : '');
    openEl.removeAttribute('href'); openEl.style.visibility = '';
    var spin = document.createElement('div'); spin.className = 'tvc-tp-spin';
    message([spin, text('Finding the trailer\\u2026')]);
    pop.classList.add('tvc-tp--open');
    place(chip);
    lookup(ref).then(function (res) {
      if (mine !== seq || !pop.classList.contains('tvc-tp--open')) return;
      if (res && res.url) openEl.href = res.url;
      if (res && res.video) {
        frame.textContent = '';
        var f = document.createElement('iframe');
        f.src = 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(res.video) +
                '?autoplay=1&mute=1&playsinline=1&rel=0&modestbranding=1';
        f.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen';
        f.allowFullscreen = true;
        f.referrerPolicy = 'strict-origin-when-cross-origin';
        f.title = r.title + ' trailer';
        frame.appendChild(f);
      } else if (!res || !res.url) {
        // A film / show with no official trailer: say so, offer nothing fake.
        openEl.style.visibility = 'hidden';
        message([text(((res && res.note) || 'No official trailer yet') + '.')]);
      } else {
        var a = document.createElement('a');
        a.href = (res && res.url) || '#'; a.target = '_blank'; a.rel = 'noopener noreferrer';
        a.textContent = 'Search YouTube \\u2197';
        message([text('No trailer found yet.'), a]);
      }
    });
  }

  function hide() {
    clearTimeout(showTimer); clearTimeout(hideTimer); seq++;
    if (current) current.classList.remove('tvc-ev--trailer');
    current = null;
    if (!pop) return;
    pop.classList.remove('tvc-tp--open');
    frame.textContent = '';                       // stops the video
  }
  function scheduleHide(ms) { clearTimeout(hideTimer); hideTimer = setTimeout(hide, ms); }

  function chipOf(node) {
    return node && node.closest ? node.closest('#calendar-grid .tvc-ev[data-trailer]') : null;
  }

  document.addEventListener('pointerover', function (e) {
    if (e.pointerType === 'touch') return;
    var chip = chipOf(e.target);
    if (!chip) return;
    clearTimeout(hideTimer);
    if (chip === current) return;
    if (document.documentElement.classList.contains('tvc-stage-busy')) return;
    clearTimeout(showTimer);
    // Already watching one: switch quickly. Otherwise wait for a real rest.
    var wait = pop && pop.classList.contains('tvc-tp--open') ? 220 : C.delay;
    showTimer = setTimeout(function () { show(chip); }, wait);
  });
  document.addEventListener('pointerout', function (e) {
    var chip = chipOf(e.target);
    if (!chip) return;
    var to = e.relatedTarget;
    if (to && (chip.contains(to) || (pop && pop.contains(to)))) return;
    clearTimeout(showTimer);
    if (chip === current) scheduleHide(300);
  });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') hide(); });
  // A click anywhere but the popup (a toolbar window, a month change, a tick) closes it.
  document.addEventListener('pointerdown', function (e) {
    if (pop && pop.contains(e.target)) return;
    if (current && current.contains(e.target)) return;
    hide();
  }, true);
  window.addEventListener('scroll', function (e) {
    if (pop && pop.contains(e.target)) return;
    if (current) hide();
  }, true);
  window.addEventListener('resize', function () { if (current) hide(); });
})();
</script>""" % _CONFIG


def head_html() -> str:
    """What goes in the page head: the script, unless turned off."""
    return TRAILER_HOVER_SCRIPT if getattr(config, "HOVER_TRAILERS", True) else ""
