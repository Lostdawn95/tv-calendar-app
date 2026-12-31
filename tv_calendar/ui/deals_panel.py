"""🎁 Free & Deals sidebar widget: Epic / Steam giveaways and Steam top sellers on sale."""
from __future__ import annotations

from datetime import datetime
from typing import Final

from dash import dcc, html

from ..api.game_deals import STEAM_DEALS_PAGE, EPIC_FREE_PAGE, local_time
from ..sync import time_to_beat
from . import game_rating

TOGGLE_ID: Final[str] = "toggle-deals"
COLLAPSE_ID: Final[str] = "collapse-deals"
BODY_ID: Final[str] = "deals-body"
MIN_ID: Final[str] = "deals-min"
REFRESH_ID: Final[str] = "deals-refresh"
VERSION_ID: Final[str] = "deals-version"
NOTE_ID: Final[str] = "deals-note"
TICK_ID: Final[str] = "deals-tick"
CLAIM_TYPE: Final[str] = "deals-claim"

DEALS_SHOWN = 30
_STORE = {"epic": ("EPIC", "tvc-deal-store--epic"), "steam": ("STEAM", "tvc-deal-store--steam")}


def controls(min_discount: int, discounts):
    return html.Div([
        html.Div([
            html.Span("🔥 Steam top sellers at", className="tvc-dl-muted"),
            dcc.Dropdown(id=MIN_ID, value=min_discount, clearable=False, searchable=False,
                         options=[{"label": f"{d}%+ off", "value": d} for d in discounts],
                         className="tvc-deal-min"),
            html.Button("🔄", id=REFRESH_ID, n_clicks=0, title="Check the stores now",
                        className="tvc-steam-mini-btn"),
        ], className="tvc-deal-controls"),
        html.Div(id=NOTE_ID, className="tvc-dl-note"),
        dcc.Interval(id=TICK_ID, interval=1500, n_intervals=0, disabled=True),
    ])


def _ago(when: datetime | None, now: datetime) -> str:
    from .downloads_panel import ago
    return ago(when, now)


def _left(ends: float, now: datetime) -> str:
    if not ends:
        return ""
    secs = int(ends - now.timestamp())
    if secs <= 0:
        return "ending"
    days, hours = secs // 86400, (secs % 86400) // 3600
    if days:
        return f"{days}d {hours}h left"
    return f"{hours}h {(secs % 3600) // 60}m left" if hours else f"{max(1, secs // 60)}m left"


def status_line(snap, now: datetime):
    if snap.running:
        return html.Div([html.Span("⏳", className="tvc-dl-spin"), " Checking Epic and Steam…"],
                        className="tvc-dl-status tvc-dl-status--busy")
    if snap.checked_at is None:
        return html.Div("Not checked yet: the first check runs shortly after start-up.",
                        className="tvc-dl-status")
    ping = ("📱 New finds are sent to Telegram" if snap.pings
            else "📱 Telegram pings off (only on the PC app, with the bot set up)")
    return html.Div([
        html.Div(f"Checked {_ago(snap.checked_at, now)}"),
        html.Div(ping, className="tvc-dl-muted"),
    ], className="tvc-dl-status")


def _store_tag(store: str):
    text, cls = _STORE.get(store, (store.upper(), ""))
    return html.Span(text, className=f"tvc-deal-store {cls}")


def free_row(g, claimed: bool, now: datetime):
    when = _left(g.ends, now)
    return html.Div([
        _picture(g.image, g.url, "tvc-deal-img"),
        html.Div([
            html.Div([_store_tag(g.store),
                      html.A(g.title, href=g.url, target="_blank", rel="noopener",
                             className="tvc-deal-title", title=g.title)],
                     className="tvc-deal-line"),
            html.Div([html.Span(f"until {g.until}" if g.until else ""),
                      html.Span([game_rating.badge(g.review, g.review_pct, g.reviews, short=True),
                                 game_rating.ttb_badge(time_to_beat.get(**g.ttb_key))
                                 if g.kind == "game" else None], className="tvc-deal-badges")],
                     className="tvc-dl-muted tvc-deal-line tvc-deal-sub"),
            html.Div([
                html.Span(when, className="tvc-deal-left") if when else html.Span(),
                html.Div([
                    html.A("Claim ↗", href=g.url, target="_blank", rel="noopener",
                           className="tvc-deal-claim") if not claimed else None,
                    html.Button("✔" if claimed else "☐", n_clicks=0,
                                id={"type": CLAIM_TYPE, "key": g.key},
                                title="Claimed? Tick it off" if not claimed else "Claimed (click to undo)",
                                className="tvc-deal-tick" + (" is-done" if claimed else "")),
                ], className="tvc-deal-actions"),
            ], className="tvc-deal-line tvc-deal-foot"),
        ], className="tvc-deal-main"),
    ], className="tvc-deal-free" + (" is-claimed" if claimed else ""))


def _picture(src: str, href: str, cls: str):
    """The game's store art (links to the store); a 🎮 box when there's none."""
    inner = (html.Img(src=src, className=cls, alt="") if src
             else html.Div("🎮", className=f"{cls} tvc-deal-noimg"))
    return html.A(inner, href=href, target="_blank", rel="noopener", className="tvc-deal-pic")


def upcoming_row(g):
    starts = datetime.fromtimestamp(g.starts).astimezone() if g.starts else None
    return html.Div([
        _picture(g.image, g.url, "tvc-deal-img"),
        html.Div([
            html.Div([_store_tag(g.store),
                      html.A(g.title, href=g.url, target="_blank", rel="noopener",
                             className="tvc-deal-title", title=g.title)],
                     className="tvc-deal-line"),
            html.Div(f"free from {local_time(starts)}" if starts else "",
                     className="tvc-dl-muted tvc-deal-sub"),
        ], className="tvc-deal-main"),
    ], className="tvc-deal-free tvc-deal-next")


def low_tag(d):
    """🏆 when Steam's price right now is the lowest the game has ever cost."""
    when = ""
    if d.low_date:
        try:
            when = f" (set {datetime.fromisoformat(d.low_date):%b %d, %Y})"
        except ValueError:
            pass
    hint = (f"Lowest price ever{when}: {d.low_price} in USD, across Steam and the big stores "
            "(CheapShark price history)")
    if d.lowest == "new":
        return html.Span("🏆 New lowest price!", title=hint, className="tvc-low")
    if d.lowest == "match":
        return html.Span("🏆 Lowest price ever", title=hint, className="tvc-low tvc-low--match")
    return None


def deal_row(d):
    lowest = d.lowest in ("new", "match")       # 🏆 at its all-time low: red frame
    return html.A([
        html.Img(src=d.image, className="tvc-deal-cap", alt="") if d.image
        else html.Div("🎮", className="tvc-deal-cap tvc-deal-noimg"),
        html.Div([
            html.Div(d.title, className="tvc-deal-title tvc-deal-title--wrap", title=d.title),
            html.Div([
                html.Span(f"−{d.discount}%", className="tvc-deal-pct"),
                html.B(d.price, className="tvc-deal-now"),
                html.S(d.original, className="tvc-dl-muted") if d.original else None,
                low_tag(d),
            ], className="tvc-deal-line tvc-deal-wrap"),
            html.Div([html.Span(f"#{d.rank} top seller", className="tvc-dl-muted"),
                      game_rating.badge(d.review, d.review_pct, d.reviews),
                      game_rating.ttb_badge(time_to_beat.get(steam=d.appid)) if d.appid else None],
                     className="tvc-deal-line tvc-deal-sub"),
        ], className="tvc-deal-main"),
    ], href=d.url, target="_blank", rel="noopener",
        className="tvc-deal-row" + (" tvc-deal-row--lowest" if lowest else ""))


def _errors(snap):
    names = {"epic": "Epic", "steam_free": "Steam giveaways", "steam_deals": "Steam deals",
             "lows": "the price history (🏆 tags)"}
    bad = [names.get(k, k) for k in snap.errors]
    if not bad:
        return None
    return html.Div(f"⚠️ Couldn't reach {', '.join(bad)} on the last check (showing the last list).",
                    className="tvc-dl-warn")


def body(snap, now: datetime):
    parts = [status_line(snap, now)]
    err = _errors(snap)
    if err is not None:
        parts.append(err)

    games = snap.free_games
    parts.append(html.H6("🎁 Free to keep now", className="tvc-dl-h"))
    if games:
        parts += [free_row(g, g.key in snap.claimed, now) for g in games]
    elif snap.checked_at is not None:
        parts.append(html.Div("No free games right now.", className="tvc-dl-muted"))

    if snap.upcoming:
        parts.append(html.H6("🔜 Free next", className="tvc-dl-h"))
        parts += [upcoming_row(g) for g in snap.upcoming]
        parts.append(html.A("Epic's free games page ↗", href=EPIC_FREE_PAGE, target="_blank",
                            rel="noopener", className="tvc-dl-muted"))

    dlc = snap.free_dlc
    if dlc:
        parts.append(html.Details([
            html.Summary(f"🧩 Free DLC / add-ons ({len(dlc)})"),
            html.Div([free_row(g, g.key in snap.claimed, now) for g in dlc]),
        ], className="tvc-dl-unmatched"))

    parts.append(html.H6(f"🔥 Top sellers at {snap.min_discount}%+ off ({len(snap.deals)})",
                         className="tvc-dl-h"))
    if snap.deals:
        parts += [deal_row(d) for d in snap.deals[:DEALS_SHOWN]]
        more = len(snap.deals) - DEALS_SHOWN
        parts.append(html.A(f"… {more} more on Steam ↗" if more > 0 else "All Steam specials ↗",
                            href=STEAM_DEALS_PAGE, target="_blank", rel="noopener",
                            className="tvc-dl-muted"))
    elif snap.checked_at is not None:
        parts.append(html.Div(f"No top seller is {snap.min_discount}% off or more right now.",
                              className="tvc-dl-muted"))
    return html.Div(parts)


DEALS_CSS: Final[str] = """
/* ======================================================================
   🎁 FREE & DEALS WIDGET (ui/deals_panel.py)
   ====================================================================== */
.tvc-deal-controls { display: flex; align-items: center; gap: 6px; margin: 0 0 6px; }
.tvc-deal-min { width: 112px; font-size: 12px; }
.tvc-deal-min .Select-control { min-height: 28px; height: 28px; }
.tvc-deal-free, .tvc-deal-row { display: flex; align-items: center; gap: 8px; padding: 6px;
  margin: 4px 0; border-radius: 10px; border: 1px solid var(--tvc-border); background: var(--tvc-surface);
  color: var(--tvc-text); text-decoration: none; }
.tvc-deal-row:hover { background: var(--tvc-surface-2); color: var(--tvc-text); text-decoration: none; }
.tvc-deal-free { border-color: rgba(16, 185, 129, .45); background: rgba(16, 185, 129, .07); }
.tvc-deal-free.is-claimed { opacity: .55; border-color: var(--tvc-border); background: var(--tvc-surface); }
.tvc-deal-free, .tvc-deal-row { align-items: stretch; }
.tvc-deal-pic { flex: 0 0 auto; display: block; line-height: 0; }
.tvc-deal-img { width: 136px; height: 64px; object-fit: cover; border-radius: 7px; display: block;
  box-shadow: 0 1px 4px rgba(0,0,0,.18); }
.tvc-deal-cap { width: 136px; height: 51px; object-fit: cover; border-radius: 6px; flex: 0 0 auto;
  align-self: center; box-shadow: 0 1px 4px rgba(0,0,0,.18); }
.tvc-deal-noimg { display: flex; align-items: center; justify-content: center; font-size: 22px;
  line-height: 1; background: var(--tvc-surface-3); }
.tvc-deal-main { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 2px;
  justify-content: center; }
.tvc-deal-line { display: flex; gap: 6px; align-items: center; min-width: 0; }
.tvc-deal-sub { font-size: 11px; justify-content: space-between; flex-wrap: wrap; row-gap: 2px; }
.tvc-deal-sub > .tvc-dl-muted { white-space: nowrap; }
.tvc-deal-sub { column-gap: 5px; }
.tvc-deal-badges { display: inline-flex; gap: 4px; flex-wrap: wrap; }
/* a long rating ("97% Overwhelmingly Positive") is cut with … instead of spilling out */
.tvc-deal-sub .tvc-rate { display: inline-block; max-width: 100%; overflow: hidden; text-overflow: ellipsis; }
.tvc-deal-foot { justify-content: space-between; }
.tvc-deal-wrap { flex-wrap: wrap; row-gap: 3px; }
.tvc-deal-title.tvc-deal-title--wrap { white-space: normal; display: -webkit-box; -webkit-line-clamp: 2;
  -webkit-box-orient: vertical; line-height: 1.2; }
.tvc-deal-now { font-size: 12.5px; color: var(--tvc-text); }
.tvc-deal-next { border-style: dashed; background: var(--tvc-surface); border-color: var(--tvc-border-strong, var(--tvc-border)); }
.tvc-deal-title { font-size: 12.5px; font-weight: 700; color: var(--tvc-text); overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap; min-width: 0; text-decoration: none; }
a.tvc-deal-title:hover { text-decoration: underline; color: var(--tvc-text); }
.tvc-deal-store { flex: 0 0 auto; font-size: 9.5px; font-weight: 800; letter-spacing: .04em;
  padding: 1px 5px; border-radius: 4px; color: #fff; background: #64748B; }
.tvc-deal-store--epic { background: #2A2A2A; }
.tvc-deal-store--steam { background: #1B6FA8; }
.tvc-deal-left { font-size: 11px; font-weight: 700; color: #059669; white-space: nowrap; }
.tvc-deal-actions { display: flex; align-items: center; gap: 6px; flex: 0 0 auto; }
.tvc-deal-claim { font-size: 11.5px; font-weight: 700; padding: 3px 8px; border-radius: 7px;
  background: #10B981; color: #fff !important; text-decoration: none !important; white-space: nowrap; }
.tvc-deal-claim:hover { filter: brightness(1.08); }
.tvc-deal-tick { width: 24px; height: 24px; padding: 0; border-radius: 6px; font-size: 13px; line-height: 1;
  border: 1px solid var(--tvc-border-strong, var(--tvc-border)); background: var(--tvc-surface-2);
  color: var(--tvc-text-2); }
.tvc-deal-tick.is-done { background: #10B981; border-color: #10B981; color: #fff; }
.tvc-deal-pct { font-size: 12px; font-weight: 800; color: #fff; background: #4C6B22; padding: 2px 6px;
  border-radius: 6px; }
.tvc-deal-row .tvc-deal-pct { background: #65A30D; }
.tvc-deal-price { display: flex; flex-direction: column; align-items: flex-end; font-size: 11.5px;
  line-height: 1.15; min-width: 44px; }
body:has(#theme-toggle input:checked) .tvc-deal-free { background: rgba(16, 185, 129, .12); }
body:has(#theme-toggle input:checked) .tvc-deal-free.is-claimed,
body:has(#theme-toggle input:checked) .tvc-deal-free.tvc-deal-next { background: var(--tvc-surface); }
body:has(#theme-toggle input:checked) .tvc-deal-store--epic { background: #475569; }
body:has(#theme-toggle input:checked) .tvc-deal-left { color: #34D399; }
"""
