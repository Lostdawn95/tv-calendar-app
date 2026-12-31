"""🎁 Free games (Epic + Steam) and 🔥 Steam top-seller deals — fully offline."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from tv_calendar.api import game_deals as api
from tv_calendar.api.game_deals import Deal, FreeGame

NOW = datetime(2026, 12, 22, 17, 0, tzinfo=timezone.utc)


def _offer(start, end, pct=0):
    return {"startDate": start, "endDate": end,
            "discountSetting": {"discountType": "PERCENTAGE", "discountPercentage": pct}}


def _epic_el(title, slug="", current=(), upcoming=(), **extra):
    el = {"title": title, "id": title.lower().replace(" ", "-"), "productSlug": slug,
          "keyImages": [{"type": "OfferImageWide", "url": f"https://img/{title}.jpg"}],
          "promotions": {"promotionalOffers": [{"promotionalOffers": list(current)}] if current else [],
                         "upcomingPromotionalOffers": [{"promotionalOffers": list(upcoming)}] if upcoming else []}}
    el.update(extra)
    return el


EPIC = {"data": {"Catalog": {"searchStore": {"elements": [
    _epic_el("Dungeon Clawler", "dungeon-clawler-e9f16f",
             current=[_offer("2026-12-22T16:00:00.000Z", "2026-12-23T16:00:00.000Z")]),
    _epic_el("Mystery Game 8", "[]",
             upcoming=[_offer("2026-12-23T16:00:00.000Z", "2026-12-24T16:00:00.000Z")],
             offerMappings=[]),
    _epic_el("Half Off Game", "half-off", current=[_offer("2026-12-20T00:00:00Z", "2026-12-30T00:00:00Z", 50)]),
    _epic_el("Old Freebie", "old", current=[_offer("2026-12-01T00:00:00Z", "2026-12-08T00:00:00Z")]),
    _epic_el("Mapped Game", "", current=[_offer("2026-12-21T00:00:00Z", "2026-12-28T00:00:00Z")],
             catalogNs={"mappings": [{"pageSlug": "mapped-game-1a2b"}]}),
    _epic_el("No Promo", "none", promotions=None),
]}}}}


def test_parse_epic_now_next_and_links():
    current, upcoming = api.parse_epic(EPIC, now=NOW)
    assert [g.title for g in current] == ["Dungeon Clawler", "Mapped Game"]   # ends soonest first
    dc = current[0]
    assert dc.store == "epic" and dc.kind == "game"
    assert dc.url == "https://store.epicgames.com/en-US/p/dungeon-clawler-e9f16f"
    assert dc.image == "https://img/Dungeon Clawler.jpg"
    assert dc.ends == datetime(2026, 12, 23, 16, tzinfo=timezone.utc).timestamp()
    assert dc.key.endswith("|2026-12-23") and dc.until                       # local time words
    assert current[1].url.endswith("/p/mapped-game-1a2b")
    # The mystery game has no page yet: it links to Epic's free games page.
    assert [g.title for g in upcoming] == ["Mystery Game 8"]
    assert upcoming[0].url == api.EPIC_FREE_PAGE and upcoming[0].starts > NOW.timestamp()
    # Listed as current but not started yet: it's really "next".
    early_current, early_next = api.parse_epic(EPIC, now=NOW - timedelta(hours=2))
    assert "Dungeon Clawler" not in [g.title for g in early_current]
    assert "Dungeon Clawler" in [g.title for g in early_next]


def test_parse_epic_survives_junk():
    assert api.parse_epic({}) == ([], [])
    assert api.parse_epic({"data": {"Catalog": None}}) == ([], [])


def _steam_row(appid, title, discount, final, orig="$59.99", price="$14.99",
               review="Very Positive&lt;br&gt;92% of the 332,910 user reviews for this game are positive."):
    return f"""
<a class="search_result_row" data-ds-appid="{appid}" data-ds-itemkey="App_{appid}"
   href="https://store.steampowered.com/app/{appid}/X/?snr=1_7">
 <div class="search_capsule"><img src="https://cdn/{appid}/capsule.jpg"/></div>
 <span class="title">{title}</span>
 <span class="search_review_summary positive" data-tooltip-html="{review}"></span>
 <div class="discount_block search_discount_block" data-discount="{discount}" data-price-final="{final}">
   <div class="discount_pct">-{discount}%</div>
   <div class="discount_prices"><div class="discount_original_price">{orig}</div>
   <div class="discount_final_price">{price}</div></div>
 </div>
</a>"""


def test_parse_steam_rows():
    rows = api.parse_steam_rows(_steam_row(1174180, "Red Dead Redemption 2", 75, 1499)
                                + _steam_row(222621, "The Holiday Express", 100, 0, "$9.99", "Free"))
    rdr, free = rows
    assert rdr["key"] == "App_1174180" and rdr["appid"] == "1174180"
    assert rdr["url"] == "https://store.steampowered.com/app/1174180/X/"
    assert (rdr["discount"], rdr["final_cents"], rdr["price"], rdr["original"]) == (75, 1499, "$14.99", "$59.99")
    assert (rdr["review"], rdr["review_pct"], rdr["reviews"]) == ("Very Positive", 92, 332910)
    assert rdr["image"] == "https://cdn/1174180/capsule.jpg"
    assert (free["discount"], free["final_cents"]) == (100, 0)
    # A row without its own picture gets Steam's header art.
    bare = api.parse_steam_rows(_steam_row(42, "No Art", 80, 100).replace(
        '<div class="search_capsule"><img src="https://cdn/42/capsule.jpg"/></div>', ""))
    assert bare[0]["image"] == api.STEAM_HEADER.format(appid="42")


def test_parse_steam_app_page_and_until():
    page = ('<div class="game_area_dlc_bubble"></div><p class="game_purchase_discount_quantity">'
            'Free to keep when you get it before Jan 4, 2027 @ 10:00am.\t\t\tSome limitations apply.</p>')
    assert api.parse_steam_app_page(page) == ("Jan 4, 2027, 10:00am", True)
    assert api.parse_steam_app_page("<html>a game</html>") == ("", False)
    assert api._steam_until("Jan 4, 2027, 10:00am") == datetime(2027, 1, 4, 10).timestamp()
    assert api._steam_until("25 Dec, 10:00am") > 0
    assert api._steam_until("soon") == 0.0


def test_steam_deals_filters_and_ranks(monkeypatch):
    page = (_steam_row(1, "Elden Ring", 35, 3899) + _steam_row(2, "RDR2", 75, 1499)
            + _steam_row(3, "Icarus", 90, 374) + _steam_row(2, "RDR2", 75, 1499)
            + _steam_row(4, "Freebie", 100, 0))
    monkeypatch.setattr(api, "_search", lambda params, start=0, count=100, country="US":
                        (api.parse_steam_rows(page), 5))
    deals = api.steam_deals("US", top=200, min_discount=50)
    assert [(d.title, d.rank, d.discount) for d in deals] == [("RDR2", 2, 75), ("Icarus", 3, 90)]


# ---------------------------------------------------------------------------
# The service
# ---------------------------------------------------------------------------
@pytest.fixture
def svc(tmp_path, monkeypatch):
    from tv_calendar.sync import game_deals as s

    monkeypatch.setattr(s.config, "DATA_FILE", str(tmp_path / "shows.yaml"))
    monkeypatch.setattr(s.config, "GAME_DEALS_MIN_DISCOUNT", 75, raising=False)
    monkeypatch.setattr(s.config, "GAME_DEALS_FREE_DLC", False, raising=False)
    s.reset_for_tests()
    yield s
    s.reset_for_tests()


def _free(title, store="epic", kind="game", ends=None, key=None):
    ends = ends if ends is not None else (NOW + timedelta(days=1)).timestamp()
    return FreeGame(store=store, key=key or f"{store}|{title}|x", title=title,
                    url=f"https://store/{title}", image=f"https://img/{title}.jpg",
                    until="Wed, Dec 23, 18:00", ends=ends, kind=kind)


def _deal(key, pct, rank=1, title=None):
    return Deal(key=key, title=title or key, url=f"https://steam/{key}", discount=pct,
                price="$5.00", original="$20.00", image=f"https://img/{key}.jpg",
                review="Very Positive", review_pct=90, rank=rank)


class Fetch:
    def __init__(self):
        self.epic = ([_free("Dungeon Clawler")], [_free("Mystery", ends=0)])
        self.steam = [_free("Holiday Express", "steam", "dlc")]
        self.deals = [_deal("App_1", 80, 1), _deal("App_2", 60, 2), _deal("App_3", 90, 3)]
        self.fail = set()

    def fetchers(self):
        def wrap(name, value):
            def f():
                if name in self.fail:
                    raise RuntimeError(f"{name} down")
                return value()
            return f
        return {"epic": wrap("epic", lambda: self.epic),
                "steam_free": wrap("steam_free", lambda: self.steam),
                "steam_deals": wrap("steam_deals", lambda: self.deals)}


def test_check_announces_once_and_remembers(svc):
    f, sent = Fetch(), []
    new_free, new_deals = svc.check_now(f.fetchers(), today=date(2026, 12, 22),
                                        send=lambda t: sent.append(t) or True)
    # Games only (the free DLC is listed, not pinged); deals at 75%+.
    assert [g.title for g in new_free] == ["Dungeon Clawler"]
    assert [d.key for d in new_deals] == ["App_1", "App_3"]
    assert len(sent) == 1 and "Dungeon Clawler" in sent[0] and "Claim" in sent[0]
    assert "App_2" not in sent[0]

    # Same lists again (even after a restart): nothing new.
    svc.reset_for_tests()
    assert svc.check_now(f.fetchers(), today=date(2026, 12, 23),
                         send=lambda t: sent.append(t) or True) == ([], [])
    assert len(sent) == 1

    snap = svc.snapshot(now=NOW.timestamp())
    assert [g.title for g in snap.free_games] == ["Dungeon Clawler"]
    assert [g.title for g in snap.free_dlc] == ["Holiday Express"]
    assert [d.key for d in snap.deals] == ["App_1", "App_3"] and snap.min_discount == 75
    assert snap.checked_at is not None and not snap.errors


def test_deeper_discount_and_lower_threshold_announce_again(svc):
    f, sent = Fetch(), []
    send = lambda t: sent.append(t) or True   # noqa: E731
    svc.check_now(f.fetchers(), today=date(2026, 12, 22), send=send)
    f.deals = [_deal("App_1", 85, 1), _deal("App_2", 60, 2), _deal("App_3", 90, 3)]
    _, new_deals = svc.check_now(f.fetchers(), today=date(2026, 12, 22), send=send)
    assert [d.key for d in new_deals] == ["App_1"]                  # 80% → 85%
    assert svc.set_min_discount(55) == 55
    _, new_deals = svc.check_now(f.fetchers(), today=date(2026, 12, 22), send=send)
    assert [d.key for d in new_deals] == ["App_2"]                  # now qualifies
    assert svc.snapshot().min_discount == 55
    assert svc.set_min_discount(10) == svc.FLOOR                    # clamped


def test_deal_back_after_a_week_is_announced_again(svc):
    f, sent = Fetch(), []
    send = lambda t: sent.append(t) or True   # noqa: E731
    svc.check_now(f.fetchers(), today=date(2026, 12, 1), send=send)
    f.deals = []
    svc.check_now(f.fetchers(), today=date(2026, 12, 2), send=send)
    f.deals = [_deal("App_1", 80)]
    _, again = svc.check_now(f.fetchers(), today=date(2026, 12, 4), send=send)
    assert again == []                                              # only 2 days away
    f.deals = []
    svc.check_now(f.fetchers(), today=date(2026, 12, 5), send=send)
    f.deals = [_deal("App_1", 80)]
    _, again = svc.check_now(f.fetchers(), today=date(2026, 12, 20), send=send)
    assert [d.key for d in again] == ["App_1"]


def test_failed_send_is_retried_and_source_errors_keep_old_list(svc):
    f = Fetch()
    assert svc.check_now(f.fetchers(), today=date(2026, 12, 22), send=lambda t: False) == ([], [])
    sent = []
    new_free, _ = svc.check_now(f.fetchers(), today=date(2026, 12, 22),
                                send=lambda t: sent.append(t) or True)
    assert [g.title for g in new_free] == ["Dungeon Clawler"] and len(sent) == 1

    f.fail = {"epic", "steam_deals"}
    f.deals = []
    svc.check_now(f.fetchers(), today=date(2026, 12, 22), send=lambda t: True)
    snap = svc.snapshot(now=NOW.timestamp())
    assert set(snap.errors) == {"epic", "steam_deals"}
    assert [g.title for g in snap.free_games] == ["Dungeon Clawler"]  # last good list kept
    assert [d.key for d in snap.deals] == ["App_1", "App_3"]


def test_no_ping_unless_the_pc_app_started_the_loop(svc, monkeypatch):
    monkeypatch.setattr(svc, "_send", lambda t: pytest.fail("must not message anyone"))
    monkeypatch.setattr(svc.config, "TELEGRAM_BOT_TOKEN", "x", raising=False)
    monkeypatch.setattr(svc.config, "TELEGRAM_CHAT_ID", "1", raising=False)
    monkeypatch.setattr(svc.config, "GAME_DEALS_TELEGRAM", True, raising=False)
    new_free, _ = svc.check_now(Fetch().fetchers(), today=date(2026, 12, 22))
    assert new_free and not svc.pings_ready()


def test_expired_giveaways_and_claimed(svc):
    f = Fetch()
    f.epic = ([_free("Gone", ends=NOW.timestamp() - 60), _free("Here")], [])
    svc.check_now(f.fetchers(), today=date(2026, 12, 22), send=lambda t: True)
    snap = svc.snapshot(now=NOW.timestamp())
    assert [g.title for g in snap.free_games] == ["Here"]
    key = snap.free_games[0].key
    assert svc.toggle_claimed(key) is True
    svc.reset_for_tests()
    assert key in svc.snapshot().claimed
    assert svc.toggle_claimed(key) is False and key not in svc.snapshot().claimed


def test_message_escapes_and_caps():
    from tv_calendar.sync import game_deals as s
    deals = [_deal(f"App_{i}", 80, rank=i, title=f"Game <{i}> & co") for i in range(1, 21)]
    text = s.message([_free("A & B"), _free("Pack", "steam", "dlc")], deals, 75)
    assert "<b>A &amp; B</b>" in text and "Free DLC" in text
    assert "Game &lt;1&gt; &amp; co" in text and "Game &lt;16&gt;" not in text
    assert "5 more" in text and 'href="https://store/A &amp; B"' in text
    assert "−80% $5.00 (was $20.00) · 👍 90%" in text


def test_updates_feed_lists_announced_finds(svc):
    from tv_calendar.domain.updates_feed import collect
    svc.check_now(Fetch().fetchers(), today=date(2026, 12, 22), send=lambda t: True)
    items = [i for i in collect(svc.config.DATA_FILE, date(2026, 12, 22), 30) if i.key.startswith("g|")]
    assert {(i.icon, i.name) for i in items} == {("🎁", "Dungeon Clawler"), ("🔥", "App_1"), ("🔥", "App_3")}
    assert all(i.href for i in items)
    assert {i.image for i in items} == {"https://img/Dungeon Clawler.jpg", "https://img/App_1.jpg",
                                        "https://img/App_3.jpg"}
    assert svc.news_items(svc.config.DATA_FILE, date(2027, 3, 1), 30) == []

    # News saved before pictures were kept borrows one from the stored lists.
    path = svc.store_path()
    raw = json.loads(path.read_text(encoding="utf-8"))
    for n in raw["news"]:
        n.pop("image", None)
    path.write_text(json.dumps(raw), encoding="utf-8")
    news = svc.news_items(svc.config.DATA_FILE, date(2026, 12, 22), 30)
    assert all(n["image"].startswith("https://img/") for n in news)

    from tv_calendar.ui.watch_panels import updates_body
    out = str(updates_body(items, date(2026, 12, 22), set(), 30))
    assert "tvc-upd-art" in out and "https://img/App_1.jpg" in out


def test_a_free_offer_that_ended_says_so_in_updates(svc):
    """Sea of Stars: announced in the morning, free until 18:00 — by evening
    🔔 Updates must not still say 'Free to keep'."""
    from tv_calendar.domain.updates_feed import _deal_item
    from tv_calendar.ui.watch_panels import updates_body
    f = Fetch()
    ends = (NOW + timedelta(hours=1)).timestamp()
    f.epic = ([_free("Sea of Stars", ends=ends)], [])
    svc.check_now(f.fetchers(), today=date(2026, 12, 22), send=lambda t: True)
    path, day = svc.config.DATA_FILE, date(2026, 12, 22)

    before = [n for n in svc.news_items(path, day, 30, now=ends - 60) if n["kind"] == "free"]
    assert before[0]["ended"] is False and _deal_item(before[0]).headline == "Free to keep"

    after = [n for n in svc.news_items(path, day, 30, now=ends + 60) if n["kind"] == "free"]
    item = _deal_item(after[0])
    assert after[0]["ended"] is True and item.ended and item.headline == "Offer ended"
    assert item.tone == "muted" and item.detail.startswith("Was free on Epic until")
    out = str(updates_body([item], day, set(), 30))
    assert "tvc-upd-row--ended" in out and "tvc-upd-row--new" not in out and "tvc-upd-dot" not in out


def test_old_news_without_an_end_time_is_ended_once_dropped_from_the_lists(svc):
    svc.check_now(Fetch().fetchers(), today=date(2026, 12, 22), send=lambda t: True)
    path = svc.store_path()
    raw = json.loads(path.read_text(encoding="utf-8"))
    for n in raw["news"]:
        n.pop("ends", None)
    path.write_text(json.dumps(raw), encoding="utf-8")
    news = [n for n in svc.news_items(svc.config.DATA_FILE, date(2026, 12, 22), 30, now=NOW.timestamp())
            if n["kind"] == "free"]
    assert news and not any(n["ended"] for n in news)          # still listed and not over
    raw["free"] = []                                           # a later check dropped it: over
    path.write_text(json.dumps(raw), encoding="utf-8")
    news = [n for n in svc.news_items(svc.config.DATA_FILE, date(2026, 12, 22), 30, now=NOW.timestamp())
            if n["kind"] == "free"]
    assert all(n["ended"] for n in news)


def test_ended_offers_dont_count_as_new(svc, monkeypatch):
    from tv_calendar.domain.updates_feed import FeedItem
    from tv_calendar.callbacks import watch_panels as cb
    items = [FeedItem("a", "2026-12-22", "🎁", "Gone", "Offer ended", "", "muted", ended=True),
             FeedItem("b", "2026-12-22", "🎁", "Here", "Free to keep", "", "good")]
    assert [i.key for i in items if not i.ended] == ["b"]
    assert "not getattr(i, \"ended\", False)" in open(cb.__file__, encoding="utf-8").read()


# ---------------------------------------------------------------------------
# The widget
# ---------------------------------------------------------------------------
def _text(component) -> str:
    return json.dumps(component.to_plotly_json(), default=lambda o: o.to_plotly_json()
                      if hasattr(o, "to_plotly_json") else str(o), ensure_ascii=False)


def test_widget_body_states(svc):
    from tv_calendar.ui import deals_panel as view
    now = datetime(2026, 12, 22, 14, 0)
    empty = _text(view.body(svc.snapshot(), now))
    assert "Not checked yet" in empty

    svc.check_now(Fetch().fetchers(), today=date(2026, 12, 22), send=lambda t: True)
    snap = svc.snapshot(now=NOW.timestamp())
    snap.claimed = {snap.free_games[0].key}
    out = _text(view.body(snap, now))
    for bit in ("Free to keep now", "Dungeon Clawler", "Free next", "Mystery", "Free DLC",
                "Holiday Express", "Top sellers at 75%+ off (2)", "−90%", "Telegram pings off",
                "is-claimed", "EPIC", "STEAM", "https://img/Dungeon Clawler.jpg",
                "https://img/App_1.jpg", "https://img/Holiday Express.jpg"):
        assert bit in out, bit
    assert "App_2" not in out

    snap.errors = {"epic": "down"}
    snap.deals = []
    out = _text(view.body(snap, now))
    assert "Couldn't reach Epic" in out and "No top seller is 75% off" in out


def test_time_left_words():
    from tv_calendar.ui.deals_panel import _left
    now = datetime(2026, 12, 22, 12, 0)
    assert _left(now.timestamp() + 26 * 3600, now) == "1d 2h left"
    assert _left(now.timestamp() + 90 * 60, now) == "1h 30m left"
    assert _left(now.timestamp() - 5, now) == "ending"
    assert _left(0, now) == ""


def test_layout_has_the_widget():
    from tv_calendar.ui.layout import build_layout
    ids = json.dumps(build_layout(calendar_grid=None).to_plotly_json(),
                     default=lambda o: o.to_plotly_json() if hasattr(o, "to_plotly_json") else str(o))
    for cid in ("toggle-deals", "collapse-deals", "deals-body", "deals-min", "deals-refresh",
                "deals-version", "deals-tick"):
        assert f'"{cid}"' in ids, cid


def test_claim_tick_needs_a_real_click(svc, monkeypatch):
    import dash
    from dash._callback_context import context_value
    from dash._utils import AttributeDict
    from dash.exceptions import PreventUpdate

    from tv_calendar.callbacks import deals as cb
    app = dash.Dash(__name__)
    cb.register(app)
    fn = next(v for v in app.callback_map.values()
              if any("deals-claim" in str(i.get("id")) for i in v["inputs"]))["callback"]
    prop = json.dumps({"key": "epic|x|1", "type": "deals-claim"}, separators=(",", ":")) + ".n_clicks"

    def call(value):
        context_value.set(AttributeDict(triggered_inputs=[{"prop_id": prop, "value": value}]))
        return fn.__wrapped__([value], 0)

    with pytest.raises(PreventUpdate):
        call(0)
    assert call(1) == svc.version()
    assert "epic|x|1" in svc.snapshot().claimed
