"""🎮 Steam Wishlist panel rendering.

One compact card per wishlisted game: Steam's header art, the name (links to
the store page), a release pill whose colour says how sure the date is —
green for an exact day, amber for "March 2027" / "Q2 2027" / "2027", grey for
"To be announced" — and a ✓ when the game is already on your calendar. ➕
appears only on games with an exact day, since only those fit on a calendar.
"""
from __future__ import annotations

from datetime import date

from dash import html

from ..api.steam_wishlist import WISHLIST_PAGE, WishlistGame
from . import game_rating, tokens
from .upcoming_movies import _ADD_STYLE, _PILL_STYLE, _SOON_STYLE, pill_row, title_style

EXACT_PILL = ("#2E7D32", "white")
APPROX_PILL = ("#B26A00", "white")
TBA_PILL = ("#546E7A", "white")
OUT_PILL = ("#37474F", "white")
EARLY_ACCESS_PILL = ("EARLY ACCESS", "#1565C0", "white")

#: Most cards rendered at once; the rest are a click away on Steam.
LIMIT = 60

_ART_STYLE = {'width': '128px', 'height': '60px', 'objectFit': 'cover', 'borderRadius': '4px',
              'marginRight': '12px', 'flexShrink': '0', 'backgroundColor': tokens.SURFACE_3}

MUTED_MSG = {'color': tokens.TEXT_MUTED, 'textAlign': 'center', 'padding': '16px 10px',
             'fontSize': '14px', 'lineHeight': '1.45'}
ERROR_MSG = {**MUTED_MSG, 'color': '#e53935'}


def _sort_key(game: WishlistGame):
    """Exact dates first (soonest first), then month/quarter/year, then TBA,
    then games already out; your wishlist order breaks ties."""
    rank = {"full": 0, "month": 1, "quarter": 1, "year": 1, "released": 3}.get(game.precision, 2)
    when = game.release_date or date.max
    if game.precision == "released":
        when = date.max - (when - date.min) if game.release_date else date.max   # newest first
    return rank, when, game.priority


def select_games(games, show_released: bool, sale_only: bool = False) -> list[WishlistGame]:
    if sale_only:                         # sales are mostly on released games
        return sorted((g for g in games if g.on_sale), key=lambda g: (-g.discount_pct, g.priority))
    rows = [g for g in games if show_released or not g.is_released]
    return sorted(rows, key=_sort_key)


def price_pills(game: WishlistGame, lowest: int | None = None) -> list:
    """'−70% ₪74.70 ₪249.00' on sale, '₪249.00' otherwise, nothing if unpriced."""
    if game.price_cents is None or not game.price_text:
        return []
    if not game.on_sale:
        return [html.Span(game.price_text, title="Current Steam price", style={
            **_PILL_STYLE, 'backgroundColor': tokens.SURFACE_3, 'color': tokens.TEXT})]
    end = game.sale_end
    pills = [html.Span([
        html.B(f"−{game.discount_pct}% "), game.price_text, " ",
        html.S(game.original_text, style={'opacity': 0.75}),
    ], title=f"On sale{' until ' + end.strftime('%b %d') if end else ''}", style={
        **_PILL_STYLE, 'backgroundColor': '#4C1D95', 'color': '#F5F3FF'})]
    if lowest is not None and game.price_cents <= lowest:
        pills.append(html.Span("⬇ Lowest seen", title="The lowest price this app has seen for it",
                               style={**_PILL_STYLE, 'backgroundColor': '#16A34A', 'color': 'white'}))
    return pills


def _release_pill(game: WishlistGame) -> html.Span:
    if game.precision == "full":
        colours = EXACT_PILL
    elif game.precision in ("month", "quarter", "year"):
        colours = APPROX_PILL
    elif game.precision == "released":
        colours = OUT_PILL
    else:
        colours = TBA_PILL
    return html.Span(f"📅 {game.label}", title=_pill_hint(game),
                     style={**_PILL_STYLE, 'backgroundColor': colours[0], 'color': colours[1]})


def _pill_hint(game: WishlistGame) -> str:
    if game.precision == "full":
        return "Exact release date on Steam — can go on the calendar"
    if game.precision in ("month", "quarter", "year"):
        return "Steam only gives a rough date — it joins the calendar once Steam names the day"
    if game.precision == "released":
        return "Already released"
    return "No date on Steam yet"


def _countdown(game: WishlistGame, today: date):
    when = game.exact_date
    if when is None:
        return None
    days = (when - today).days
    if days > 1:
        text, colour = f"⏳ In {days} days", "#4CAF50"
    elif days == 1:
        text, colour = "⏳ Tomorrow", "#4CAF50"
    elif days == 0:
        text, colour = "⏳ Out today", "#4CAF50"
    else:
        return None
    return html.Span(text, style={'color': colour, 'fontSize': '13px', 'whiteSpace': 'nowrap'})


def _card(game: WishlistGame, today: date, on_calendar: bool, lowest: int | None = None) -> html.Div:
    pills = [_release_pill(game), *price_pills(game, lowest)]
    rating = game_rating.badge(game.review_label, game.review_pct, game.review_count)
    if rating is not None and (game.is_released or game.early_access):
        pills.insert(1, rating)
    if game.is_released or game.early_access:
        from ..sync import time_to_beat
        ttb = game_rating.ttb_badge(time_to_beat.get(steam=game.appid), full=True)
        if ttb is not None:
            pills.append(ttb)
    if game.early_access:
        label, bg, fg = EARLY_ACCESS_PILL
        pills.append(html.Span(label, style={**_PILL_STYLE, 'backgroundColor': bg, 'color': fg}))
    when = game.exact_date
    if when and 0 <= (when - today).days <= 7:
        pills.append(html.Span("THIS WEEK", style=_SOON_STYLE))
    if on_calendar:
        pills.append(html.Span("✓ On your calendar", title="Already on your calendar", style={
            **_PILL_STYLE, 'backgroundColor': 'rgba(46,160,67,0.15)', 'color': '#2EA043',
            'border': '1px solid rgba(76,175,80,0.45)', 'fontWeight': 600}))

    add = None
    if when and when >= today and not on_calendar:
        # The date rides in the id, so ➕ adds exactly the day this card shows.
        add = html.Div("➕", id={'type': 'add-show-button',
                                'index': f"steam|{game.appid}@{when.isoformat()}|{game.name}"},
                       n_clicks=0, title=f"Add to the calendar on {when.strftime('%b %d, %Y')}",
                       style=_ADD_STYLE)

    return html.Div([
        add,
        html.A(html.Img(src=game.header_url, alt=game.name, style=_ART_STYLE),
               href=game.store_url, target="_blank", title="Open on Steam"),
        html.Div([
            html.A(game.name, href=game.store_url, target="_blank",
                   style={**title_style(tokens.TEXT), 'fontSize': '15px'}),
            pill_row(pills),
            html.Div(_countdown(game, today), style={'marginTop': '4px'}) if _countdown(game, today) else None,
        ], style={'flex': 1, 'display': 'flex', 'flexDirection': 'column', 'minWidth': 0}),
    ], className="tvc-steam-card", style={
        'padding': '10px 12px', 'marginBottom': '8px', 'backgroundColor': tokens.SURFACE,
        'color': tokens.TEXT, 'borderRadius': '8px', 'border': f'1px solid {tokens.BORDER}',
        'display': 'flex', 'alignItems': 'flex-start', 'position': 'relative',
        'boxShadow': '0 1px 3px rgba(0,0,0,0.08)'})


def is_on_calendar(game: WishlistGame, apps: set[int], names: set[str]) -> bool:
    return game.appid in apps or game.name.strip().lower() in names


def summary_line(games, apps: set[int], names: set[str]) -> str:
    upcoming = [g for g in games if not g.is_released]
    dated = [g for g in upcoming if g.precision == "full"]
    tracked = [g for g in upcoming if is_on_calendar(g, apps, names)]
    sale = sum(1 for g in games if g.on_sale)
    return (f"{len(upcoming)} upcoming · {len(dated)} with an exact date · "
            f"{len(tracked)} on your calendar" + (f" · 🏷️ {sale} on sale" if sale else ""))


def build_wishlist_cards(games, steamid: str, show_released: bool, apps: set[int],
                         names: set[str], today: date | None = None, sale_only: bool = False,
                         lows: dict[int, int] | None = None) -> html.Div:
    today = today or date.today()
    lows = lows or {}
    rows = select_games(games, show_released, sale_only)
    if not rows:
        msg = ("Nothing on your wishlist is on sale right now." if sale_only else
               "Nothing upcoming on your wishlist — tick “Show released” to see the rest."
               if games else "Your wishlist is empty.")
        return html.Div(msg, style=MUTED_MSG)
    shown, extra = rows[:LIMIT], rows[LIMIT:]
    children = [html.Div(summary_line(games, apps, names), style={
        'color': tokens.TEXT_MUTED, 'fontSize': '12px', 'textAlign': 'center', 'margin': '2px 0 8px'})]
    children += [_card(g, today, is_on_calendar(g, apps, names), lows.get(g.appid)) for g in shown]
    if extra:
        children.append(html.A(f"…and {len(extra)} more on Steam",
                               href=WISHLIST_PAGE.format(steamid=steamid), target="_blank",
                               style={'display': 'block', 'textAlign': 'center', 'fontSize': '13px',
                                      'color': tokens.ACCENT, 'padding': '6px'}))
    return html.Div(children)


def linked_status(link: dict) -> html.Div:
    """'Linked to <name>' with Unlink, or the how-to when nothing is linked."""
    if not link.get("steamid"):
        return html.Div([
            "Paste your Steam profile link (or custom URL name) and press Link. ",
            html.Span("Your profile and “Game details” must be Public in Steam's privacy settings.",
                      style={'color': tokens.TEXT_FAINT}),
        ], style={'fontSize': '12px', 'color': tokens.TEXT_MUTED, 'margin': '4px 2px 6px',
                  'lineHeight': '1.4'})
    return html.Div([
        html.Span("Linked to "),
        html.A(link.get("name") or link["steamid"], href=WISHLIST_PAGE.format(steamid=link["steamid"]),
               target="_blank", style={'color': tokens.ACCENT, 'fontWeight': 600}),
    ], style={'fontSize': '12px', 'color': tokens.TEXT_MUTED, 'margin': '4px 2px 6px'})
