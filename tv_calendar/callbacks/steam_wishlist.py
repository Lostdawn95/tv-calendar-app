"""🎮 Steam Wishlist panel: link a profile, list its wishlist, sync the calendar.

* **Link** (or Enter) looks the profile up, saves it beside the data file and
  shows its wishlist. Unlink forgets it.
* The linked profile stays in the box (it is saved beside the data file) until
  you link a different one.
* With "📅 Auto-add dated games" on, every exact-dated game is put on the
  calendar (and moved when Steam moves it) — here, at every app start and
  every few hours while the app runs — and release-date news ("Q3 2027" →
  an exact day, a moved day, a delay) goes to the notification toast. The
  calendar and the toast update through ``steam-sync-trigger``; a sync done
  in the background reaches the page through the ``watch-poll`` interval.
* ➕ on a card adds just that game (handled with the other ➕ buttons in
  callbacks/search.py); this panel listens to ``refresh-trigger`` so its ✓
  badges follow.
"""
from __future__ import annotations

import time
from datetime import date

from dash import Dash, Input, Output, State, ctx, html, no_update
from dash.exceptions import PreventUpdate

from .. import config
from ..api import steam_wishlist as steam
from ..domain import steam_link
from ..infra.logging_setup import get_logger
from ..state import state
from ..ui import steam_wishlist as view

log = get_logger(__name__)

PRIVATE_HELP = ("Steam returned an empty wishlist. If it isn't empty, make it visible: "
                "Steam → your profile → Edit Profile → Privacy Settings → set “My profile” "
                "and “Game details” to Public.")


def _calendar_sets() -> tuple[set[int], set[str]]:
    try:
        frame = state.repository.read()
        records = frame.to_dict("records") if frame is not None and not frame.empty else []
    except Exception as exc:
        log.warning("Steam panel couldn't read the calendar: %s", exc)
        records = []
    return steam_link.on_calendar(records)


def render(link: dict, options, today: date | None = None, sync: bool = True):
    """(panel children, sync note or None, whether the calendar or the news changed)."""
    try:
        games = steam.fetch_wishlist(link["steamid"])
    except Exception as exc:
        log.warning("Steam wishlist fetch failed: %s", exc)
        return html.Div("Couldn't reach Steam for your wishlist — try 🔄 in a moment.",
                        style=view.ERROR_MSG), None, False
    if not games:
        return html.Div(PRIVATE_HELP, style=view.MUTED_MSG), None, False

    note, changed = None, False
    if sync:      # sync_now decides: Auto-add (saved in the link) and/or prices
        try:
            result = steam_link.sync_now(config.DATA_FILE, state.repository, today=today, games=games)
            if result.changed:
                changed = True
                note = f"📅 Calendar updated: {result.summary()}."
            if result.events:
                changed = True
                n = len(result.events)
                note = (note + " " if note else "") + f"🔔 {n} release date update{'s' if n != 1 else ''}."
        except Exception as exc:
            log.warning("Steam calendar sync failed: %s", exc)
            note = "Couldn't update the calendar just now."
    apps, names = _calendar_sets()
    from ..sync import time_to_beat       # ⏱ for the games that are out (cached after the first look)
    time_to_beat.ensure(steam=[g.appid for g in games if g.is_released or g.early_access])
    cards = view.build_wishlist_cards(games, link["steamid"], "released" in (options or []),
                                      apps, names, today=today, sale_only="sale" in (options or []),
                                      lows=steam_link.lowest_prices(config.DATA_FILE))
    return cards, note, changed


def register(app: Dash) -> None:
    @app.callback(
        Output('steam-wishlist-container', 'children'),
        Output('steam-link-status', 'children'),
        Output('steam-sync-trigger', 'data'),
        Output('steam-profile-input', 'value'),
        Input('collapse-steam-wishlist', 'is_open'),
        Input('steam-link-button', 'n_clicks'),
        Input('steam-profile-input', 'n_submit'),
        Input('steam-unlink-button', 'n_clicks'),
        Input('steam-refresh-button', 'n_clicks'),
        Input('steam-options', 'value'),
        Input('refresh-trigger', 'data'),
        Input('steam-background-trigger', 'data'),   # a background check changed things
        State('steam-profile-input', 'value'),
        prevent_initial_call=True,
    )
    def update_steam_wishlist(is_open, _link, _submit, _unlink, _refresh, options, _calendar,
                              _background, profile_text):
        trigger = ctx.triggered_id
        if not is_open:
            raise PreventUpdate
        options = options or []
        link = steam_link.load_link(config.DATA_FILE)
        # The box keeps showing the linked profile (filled on open if empty;
        # whatever you type stays until you press Link).
        box = no_update
        if not (profile_text or "").strip() and link.get("input"):
            box = link["input"]

        if trigger in ('steam-link-button', 'steam-profile-input'):
            try:
                profile = steam.resolve_profile((profile_text or "").strip())
            except steam.SteamProfileError as exc:
                return (no_update, html.Div(str(exc), style={**view.ERROR_MSG, 'padding': '4px 2px',
                                                              'textAlign': 'left', 'fontSize': '12px'}),
                        no_update, no_update)
            if not profile.public:
                return (no_update, html.Div(
                    f"Found {profile.name}, but the profile is private. " + PRIVATE_HELP.split(": ", 1)[1],
                    style={**view.ERROR_MSG, 'padding': '4px 2px', 'textAlign': 'left', 'fontSize': '12px'}),
                    no_update, no_update)
            link = {"input": profile_text.strip(), "steamid": profile.steamid,
                    "name": profile.name, "sync": "sync" in options}
            steam_link.save_link(config.DATA_FILE, link)
            steam.fetch_wishlist.cache_clear()
            box = link["input"]
        elif trigger == 'steam-unlink-button':
            steam_link.unlink(config.DATA_FILE)
            return (html.Div("Unlinked. Games already on your calendar stay there.", style=view.MUTED_MSG),
                    view.linked_status({}), no_update, "")
        elif trigger == 'steam-refresh-button':
            steam.fetch_wishlist.cache_clear()

        if link.get("steamid") and bool(link.get("sync", True)) != ("sync" in options):
            link["sync"] = "sync" in options
            steam_link.save_link(config.DATA_FILE, link)

        if not link.get("steamid"):
            return html.Div(), view.linked_status({}), no_update, box

        # Only a deliberate action syncs here; a calendar refresh just redraws
        # the ✓ badges (the start-up sync covers everything else).
        sync = trigger not in ('refresh-trigger', 'steam-background-trigger')
        cards, note, changed = render(link, options, sync=sync)
        status = view.linked_status(link)
        if note:
            status = html.Div([status, html.Div(note, style={'fontSize': '12px', 'color': '#2EA043',
                                                               'margin': '0 2px 6px'})])
        return cards, status, (time.time() if changed else no_update), box

    @app.callback(
        Output('steam-sync-trigger', 'data', allow_duplicate=True),
        Output('steam-background-trigger', 'data'),
        Input('watch-poll', 'n_intervals'),
        State('steam-background-trigger', 'data'),
        prevent_initial_call=True,
    )
    def pick_up_background_sync(_n, seen):
        """A background Steam check changed the calendar: redraw it and the panel."""
        stamp = steam_link.last_change["stamp"]
        if stamp and stamp > float(seen or 0):
            return stamp, stamp
        raise PreventUpdate
