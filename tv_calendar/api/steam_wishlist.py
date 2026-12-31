"""Your own Steam wishlist — keyless.

Three public endpoints, none of which needs a Steam Web API key:

* ``steamcommunity.com/{id|profiles}/<x>/?xml=1`` — turns a profile link,
  custom URL name or SteamID64 into a SteamID64 + display name, and says
  whether the profile is public.
* ``IWishlistService/GetWishlist/v1?steamid=`` — the wishlist's app ids
  (only for a public wishlist; a private one simply comes back empty).
* ``IStoreBrowseService/GetItems/v1`` — name, art, release info and the
  current price/discount for up to 100 apps per call, including how precise
  Steam's date is ("date_full", "date_quarter", "text_tba" …), which decides
  what can go on the calendar. Prices are for ``STEAM_COUNTRY`` (default IL).
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timezone

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

PROFILE_XML = "https://steamcommunity.com/{kind}/{key}/?xml=1"
WISHLIST_URL = "https://api.steampowered.com/IWishlistService/GetWishlist/v1/"
ITEMS_URL = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/"
STORE_APP_URL = "https://store.steampowered.com/app/{appid}/"
ASSET_BASE = "https://shared.akamai.steamstatic.com/store_item_assets/"
HEADER_FALLBACK = "https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg"
WISHLIST_PAGE = "https://store.steampowered.com/wishlist/profiles/{steamid}/"

_STEAMID = re.compile(r"\b(7656119\d{10})\b")
_VANITY_IN_URL = re.compile(r"steamcommunity\.com/id/([^/?#\s]+)", re.I)
_VANITY = re.compile(r"^[A-Za-z0-9_-]{2,32}$")
_BATCH = 100

#: Steam's coming_soon_display -> our precision label.
_PRECISION = {
    "date_full": "full", "date_month": "month", "date_quarter": "quarter",
    "date_year": "year", "text_tba": "tba", "text_comingsoon": "comingsoon",
}


class SteamProfileError(ValueError):
    """A profile that can't be used; the message is shown to the user as-is."""


@dataclass(frozen=True)
class SteamProfile:
    steamid: str
    name: str
    public: bool


@dataclass(frozen=True)
class WishlistGame:
    appid: int
    name: str
    precision: str               # full | month | quarter | year | tba | comingsoon | released
    release_ts: int | None = None
    message: str = ""            # Steam's own wording for tba/comingsoon
    early_access: bool = False
    header_url: str = ""
    priority: int = 0            # your wishlist order (0 = top)
    added_ts: int = 0
    # Current Steam price (None = not purchasable yet)
    price_cents: int | None = None
    original_cents: int | None = None
    discount_pct: int = 0
    price_text: str = ""         # "₪74.70"
    original_text: str = ""      # "₪249.00"
    sale_end_ts: int | None = None
    # Steam user reviews (released / early-access games); 0 = no score yet
    review_label: str = ""       # "Very Positive"
    review_pct: int = 0
    review_count: int = 0

    @property
    def on_sale(self) -> bool:
        return self.discount_pct > 0 and self.price_cents is not None

    @property
    def sale_end(self) -> date | None:
        if not self.sale_end_ts:
            return None
        return datetime.fromtimestamp(self.sale_end_ts, tz=timezone.utc).date()

    @property
    def store_url(self) -> str:
        return STORE_APP_URL.format(appid=self.appid)

    @property
    def release_date(self) -> date | None:
        if not self.release_ts:
            return None
        return datetime.fromtimestamp(self.release_ts, tz=timezone.utc).date()

    @property
    def is_released(self) -> bool:
        return self.precision == "released"

    @property
    def exact_date(self) -> date | None:
        """The day it comes out, when Steam names one — what the calendar uses."""
        return self.release_date if self.precision == "full" else None

    @property
    def label(self) -> str:
        d = self.release_date
        if self.precision == "full" and d:
            return d.strftime("%b %d, %Y").replace(" 0", " ")
        if self.precision == "month" and d:
            return d.strftime("%B %Y")
        if self.precision == "quarter" and d:
            return f"Q{(d.month - 1) // 3 + 1} {d.year}"
        if self.precision == "year" and d:
            return str(d.year)
        if self.precision == "released":
            return f"Out since {d.strftime('%b %d, %Y').replace(' 0', ' ')}" if d else "Released"
        return self.message or "To be announced"


# ---------------------------------------------------------------- profile
def _profile_target(text: str) -> tuple[str, str]:
    raw = (text or "").strip()
    if not raw:
        raise SteamProfileError("Paste your Steam profile link, custom URL name or SteamID.")
    m = _STEAMID.search(raw)
    if m:
        return "profiles", m.group(1)
    m = _VANITY_IN_URL.search(raw)
    if m:
        return "id", m.group(1)
    if _VANITY.match(raw):
        return "id", raw
    raise SteamProfileError("That doesn't look like a Steam profile link, custom URL name or SteamID.")


@ttl_cache(ttl=6 * 3600, copy_result=False)
def resolve_profile(text: str) -> SteamProfile:
    kind, key = _profile_target(text)
    try:
        r = http.get(PROFILE_XML.format(kind=kind, key=key), timeout=12)
        r.raise_for_status()
        root = ET.fromstring(r.content)
    except Exception as exc:
        log.warning("Steam profile lookup failed: %s", exc)
        raise SteamProfileError("Couldn't reach Steam to look that profile up — try again.") from exc
    if root.find("error") is not None or root.findtext("steamID64") is None:
        raise SteamProfileError("Steam couldn't find that profile.")
    return SteamProfile(steamid=root.findtext("steamID64").strip(),
                        name=(root.findtext("steamID") or "").strip() or key,
                        public=(root.findtext("privacyState") or "").strip() == "public")


# ---------------------------------------------------------------- wishlist
def _header(appid: int, assets: dict) -> str:
    fmt, header = assets.get("asset_url_format"), assets.get("header")
    if fmt and header:
        return ASSET_BASE + fmt.replace("${FILENAME}", header)
    return HEADER_FALLBACK.format(appid=appid)


def parse_store_item(item: dict, priority: int = 0, added_ts: int = 0) -> WishlistGame | None:
    appid, name = item.get("appid"), item.get("name")
    if not appid or not name:
        return None
    rel = item.get("release") or {}
    if rel.get("is_coming_soon"):
        precision = _PRECISION.get(rel.get("coming_soon_display"), "tba")
    else:
        precision = "released"
    bpo = item.get("best_purchase_option") or {}
    price = _cents(bpo.get("final_price_in_cents"))
    discounts = bpo.get("active_discounts") or []
    ends = [d.get("discount_end_date") for d in discounts if d.get("discount_end_date")]
    label, pct, count = parse_reviews(item)
    return WishlistGame(
        appid=int(appid), name=str(name).strip(), precision=precision,
        release_ts=rel.get("steam_release_date") or None,
        message=rel.get("custom_release_date_message") or "",
        early_access=bool(rel.get("is_early_access")),
        header_url=_header(int(appid), item.get("assets") or {}),
        priority=priority, added_ts=added_ts,
        price_cents=price, original_cents=_cents(bpo.get("original_price_in_cents")) or price,
        discount_pct=int(bpo.get("discount_pct") or 0) if price is not None else 0,
        price_text=bpo.get("formatted_final_price") or "",
        original_text=bpo.get("formatted_original_price") or bpo.get("formatted_final_price") or "",
        sale_end_ts=int(min(ends)) if ends else None,
        review_label=label, review_pct=pct, review_count=count,
    )


def parse_reviews(item: dict) -> tuple[str, int, int]:
    """``(label, % positive, review count)`` from a store item's reviews
    (all languages; Steam's own score), or ``("", 0, 0)`` with none yet."""
    reviews = (item or {}).get("reviews") or {}
    summary = reviews.get("summary_filtered") or reviews.get("summary_language_specific") or {}
    count = _cents(summary.get("review_count")) or 0
    if not count:
        return "", 0, 0
    return (str(summary.get("review_score_label") or ""), _cents(summary.get("percent_positive")) or 0,
            count)


def store_reviews(appids) -> dict[int, tuple[str, int, int]]:
    """Steam review scores for any apps (one request per 50); missing apps are left out."""
    ids = [int(a) for a in dict.fromkeys(appids) if str(a).isdigit()]
    out: dict[int, tuple[str, int, int]] = {}
    for appid, item in _store_items(ids, reviews_only=True).items():
        label, pct, count = parse_reviews(item)
        if count:
            out[appid] = (label, pct, count)
    return out


def _cents(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _store_items(appids: list[int], reviews_only: bool = False) -> dict[int, dict]:
    out: dict[int, dict] = {}
    wanted = ({"include_reviews": True} if reviews_only else
              {"include_release": True, "include_assets": True, "include_basic_info": True,
               "include_all_purchase_options": True, "include_reviews": True})
    for i in range(0, len(appids), _BATCH):
        chunk = appids[i:i + _BATCH]
        req = {"ids": [{"appid": a} for a in chunk],
               "context": {"language": "english",
                           "country_code": getattr(config, "STEAM_COUNTRY", "IL") or "IL"},
               "data_request": wanted}
        r = http.get(ITEMS_URL, params={"input_json": json.dumps(req)}, timeout=15)
        r.raise_for_status()
        for item in (r.json().get("response") or {}).get("store_items") or []:
            if item.get("appid"):
                out[int(item["appid"])] = item
    return out


@ttl_cache(ttl=30 * 60, copy_result=False, stale=24 * 3600)
def fetch_wishlist(steamid: str) -> tuple[WishlistGame, ...]:
    """Every game on a public wishlist, in your wishlist order.

    Raises on network failure (the widget says so); an empty tuple means the
    wishlist is empty or private.
    """
    r = http.get(WISHLIST_URL, params={"steamid": steamid}, timeout=15)
    r.raise_for_status()
    items = (r.json().get("response") or {}).get("items") or []
    if not items:
        return ()
    meta = _store_items([int(i["appid"]) for i in items if i.get("appid")])
    games = []
    for it in items:
        appid = int(it.get("appid") or 0)
        game = parse_store_item(meta.get(appid) or {}, int(it.get("priority") or 0),
                                int(it.get("date_added") or 0))
        if game:
            games.append(game)
    games.sort(key=lambda g: g.priority)
    log.info("Steam wishlist: %d games for %s", len(games), steamid)
    return tuple(games)


def clear_cache() -> None:
    for fn in (fetch_wishlist, resolve_profile):
        try:
            fn.cache_clear()
        except Exception:
            pass
