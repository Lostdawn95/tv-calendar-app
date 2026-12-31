"""🎁 Free games (Epic + Steam) and 🔥 deep discounts on Steam's top sellers.

Three public store reads, no keys and no login:

* **Epic** publishes its weekly (and holiday daily) giveaways as JSON at
  ``freeGamesPromotions``: the games free right now and the ones coming next.
* **Steam free to keep**: the store search with ``maxprice=free&specials=1``
  lists everything at 100% off for a limited time. Each hit's store page says
  until when ("Free to keep when you get it before Jan 4 @ 10:00am") and
  whether it is a game or a DLC.
* **Steam deep discounts**: the same search ordered by top sellers with
  ``specials=1``, read 100 rows at a time.

The readers raise on a network error; the service (sync/game_deals.py) keeps
the last good list and shows "couldn't reach Epic" instead. Parsing is split
from fetching so the tests run offline on saved samples.
"""
from __future__ import annotations

import html as _html
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from bs4 import BeautifulSoup

from ..infra import http
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

EPIC_URL = "https://store-site-backend-static-ipv4.ak.epicgames.com/freeGamesPromotions"
EPIC_FREE_PAGE = "https://store.epicgames.com/en-US/free-games"
EPIC_PRODUCT = "https://store.epicgames.com/en-US/p/{slug}"
STEAM_SEARCH = "https://store.steampowered.com/search/results/"
STEAM_APP = "https://store.steampowered.com/app/{appid}/"
STEAM_HEADER = "https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg"
STEAM_DEALS_PAGE ="https://store.steampowered.com/search/?filter=topsellers&specials=1"

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
    "Accept-Language": "en-US,en;q=0.9",
}
COOKIES = {"birthtime": "0", "lastagecheckage": "1-0-1990",
           "mature_content": "1", "wants_mature_content": "1"}


@dataclass(frozen=True)
class FreeGame:
    store: str              # "epic" | "steam"
    key: str                # stable id: store + item + end of the offer
    title: str
    url: str
    image: str = ""
    until: str = ""         # human end of the offer ("Dec 23, 18:00" / Steam's own words)
    ends: float = 0.0       # unix time the offer ends (0 = unknown)
    starts: float = 0.0     # unix time it starts (upcoming Epic offers)
    kind: str = "game"      # "game" | "dlc"
    review: str = ""        # Steam rating label (Steam freebies only)
    review_pct: int = 0
    reviews: int = 0

    def to_json(self) -> dict:
        return asdict(self)

    @property
    def ttb_key(self) -> dict:
        """How to find its ⏱ time to beat: the Steam app id, else the title."""
        m = re.search(r"store\.steampowered\.com/app/(\d+)", self.url or "")
        return {"steam": m.group(1)} if m else {"name": self.title}

    @classmethod
    def from_json(cls, raw: dict) -> "FreeGame":
        return cls(**{k: raw[k] for k in cls.__dataclass_fields__ if k in raw})


@dataclass(frozen=True)
class Deal:
    key: str                # Steam item key, e.g. "App_1174180"
    title: str
    url: str
    discount: int           # percent off
    price: str              # "$14.99"
    original: str           # "$59.99"
    image: str = ""
    review: str = ""        # "Very Positive"
    review_pct: int = 0     # share of positive reviews
    reviews: int = 0        # how many reviews
    rank: int = 0           # place in Steam's top sellers
    lowest: str = ""        # "new" = a new all-time low, "match" = equals it, "" = no
    low_price: str = ""     # the all-time low (USD, any big store), "$11.96"
    low_date: str = ""      # when it was set (ISO)

    @property
    def appid(self) -> str:
        m = re.match(r"App_(\d+)$", self.key)
        return m.group(1) if m else ""

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, raw: dict) -> "Deal":
        return cls(**{k: raw[k] for k in cls.__dataclass_fields__ if k in raw})


# ---------------------------------------------------------------------------
# Epic
# ---------------------------------------------------------------------------
def _iso(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None


def local_time(when: datetime | None) -> str:
    """'Wed, Dec 23, 18:00' in this PC's time zone."""
    if when is None:
        return ""
    t = when.astimezone()
    return f"{t:%a}, {t:%b} {t.day}, {t:%H:%M}"


def _epic_url(el: dict) -> str:
    slugs = [el.get("productSlug")]
    slugs += [m.get("pageSlug") for m in (el.get("offerMappings") or [])]
    slugs += [m.get("pageSlug") for m in ((el.get("catalogNs") or {}).get("mappings") or [])]
    for slug in slugs:
        slug = str(slug or "").strip().split("/")[0]
        if slug and slug != "[]":
            return EPIC_PRODUCT.format(slug=slug)
    return EPIC_FREE_PAGE


def _epic_image(el: dict) -> str:
    images = {k.get("type"): k.get("url") for k in el.get("keyImages") or []}
    for kind in ("OfferImageWide", "DieselStoreFrontWide", "Thumbnail", "OfferImageTall"):
        if images.get(kind):
            return images[kind]
    return ""


def _free_offers(groups) -> list[dict]:
    return [o for g in (groups or []) for o in (g.get("promotionalOffers") or [])
            if ((o.get("discountSetting") or {}).get("discountPercentage")) == 0]


def parse_epic(payload: dict, now: datetime | None = None) -> tuple[list[FreeGame], list[FreeGame]]:
    """``(free now, free next)`` from Epic's freeGamesPromotions JSON."""
    now = now or datetime.now(timezone.utc)
    try:
        elements = payload["data"]["Catalog"]["searchStore"]["elements"] or []
    except (KeyError, TypeError):
        return [], []
    current: list[FreeGame] = []
    upcoming: list[FreeGame] = []
    for el in elements:
        promos = el.get("promotions") or {}
        title = str(el.get("title") or "").strip()
        if not title:
            continue
        for offer in _free_offers(promos.get("promotionalOffers")):
            start, end = _iso(offer.get("startDate")), _iso(offer.get("endDate"))
            if end and end <= now:
                continue
            if start and start > now:          # listed early: it's really "next"
                upcoming.append(_epic_game(el, title, start, end))
                continue
            current.append(_epic_game(el, title, start, end))
        for offer in _free_offers(promos.get("upcomingPromotionalOffers")):
            start, end = _iso(offer.get("startDate")), _iso(offer.get("endDate"))
            if end and end <= now:
                continue
            upcoming.append(_epic_game(el, title, start, end))
    current.sort(key=lambda g: g.ends or 9e12)
    upcoming.sort(key=lambda g: g.starts or 9e12)
    return current, upcoming


def _epic_game(el: dict, title: str, start: datetime | None, end: datetime | None) -> FreeGame:
    item = el.get("id") or el.get("productSlug") or title
    return FreeGame(
        store="epic", key=f"epic|{item}|{end.date().isoformat() if end else ''}",
        title=title, url=_epic_url(el), image=_epic_image(el),
        until=local_time(end), ends=end.timestamp() if end else 0.0,
        starts=start.timestamp() if start else 0.0, kind="game")


def epic_free(country: str = "US") -> tuple[list[FreeGame], list[FreeGame]]:
    country = (country or "US").upper()
    try:
        r = http.get(EPIC_URL, params={"locale": "en-US", "country": country,
                                       "allowCountries": country},
                     headers=HEADERS, timeout=15)
        r.raise_for_status()
        return parse_epic(r.json())
    except Exception as exc:
        log.warning("🎁 Epic free games unavailable: %s", exc)
        raise


# ---------------------------------------------------------------------------
# Steam search rows
# ---------------------------------------------------------------------------
def _int(text) -> int:
    try:
        return int(re.sub(r"[^\d]", "", str(text)) or 0)
    except ValueError:
        return 0


def _row_url(row) -> str:
    href = str(row.get("href") or "")
    return href.split("?")[0] if href else ""


def _review(row) -> tuple[str, int, int]:
    el = row.select_one(".search_review_summary")
    if el is None:
        return "", 0, 0
    tip = _html.unescape(str(el.get("data-tooltip-html") or ""))
    label = tip.split("<br>")[0].strip()
    m = re.search(r"(\d+)% of the ([\d,.]+) user reviews", tip)
    return label, (int(m.group(1)) if m else 0), (_int(m.group(2)) if m else 0)


def parse_steam_rows(results_html: str) -> list[dict]:
    """Every row of a Steam search page as a plain dict."""
    soup = BeautifulSoup(results_html or "", "html.parser")
    out = []
    for row in soup.select("a.search_result_row"):
        title_el = row.select_one(".title")
        title = title_el.get_text(strip=True) if title_el else ""
        if not title:
            continue
        block = row.select_one(".discount_block")
        img = row.select_one(".search_capsule img") or row.select_one("img")
        label, pct, count = _review(row)
        appid = re.search(r"/app/(\d+)", str(row.get("href") or ""))
        out.append({
            "key": str(row.get("data-ds-itemkey") or (f"App_{appid.group(1)}" if appid else title)),
            "appid": appid.group(1) if appid else "",
            "title": title,
            "url": _row_url(row),
            # The row's own capsule (231×87); Steam's header art when a row has none.
            "image": ((img.get("src") or "") if img else "")
                     or (STEAM_HEADER.format(appid=appid.group(1)) if appid else ""),
            "discount": _int(block.get("data-discount")) if block else 0,
            "final_cents": _int(block.get("data-price-final")) if block else -1,
            "price": (block.select_one(".discount_final_price").get_text(strip=True)
                      if block and block.select_one(".discount_final_price") else ""),
            "original": (block.select_one(".discount_original_price").get_text(strip=True)
                         if block and block.select_one(".discount_original_price") else ""),
            "review": label, "review_pct": pct, "reviews": count,
        })
    return out


def _search(params: dict, start: int = 0, count: int = 100, country: str = "US") -> tuple[list[dict], int]:
    base = {"infinite": "1", "start": str(start), "count": str(count), "cc": country.lower(),
            "l": "english", "ndl": "1", "ignore_preferences": "1"}
    base.update(params)
    r = http.get(STEAM_SEARCH, params=base, headers=HEADERS, cookies=COOKIES, timeout=15)
    r.raise_for_status()
    body = r.json()
    return parse_steam_rows(body.get("results_html", "")), int(body.get("total_count") or 0)


# ---------------------------------------------------------------------------
# Steam: free to keep
# ---------------------------------------------------------------------------
_UNTIL = re.compile(r"Free to keep when you get it before\s+(.+?)\.\s", re.S)


def parse_steam_app_page(page_html: str) -> tuple[str, bool]:
    """``(until text, is_dlc)`` from a Steam store page."""
    m = _UNTIL.search(page_html or "")
    until = re.sub(r"\s+", " ", m.group(1)).replace(" @ ", ", ").strip() if m else ""
    return until, "game_area_dlc_bubble" in (page_html or "")


def _steam_until(when: str) -> float:
    """Steam's 'Jan 4, 2027, 10:00am' / 'Dec 25, 10:00am' as a rough unix time
    (only used to sort and to forget old offers; the words are what's shown)."""
    now = datetime.now()
    for fmt in ("%b %d, %Y, %I:%M%p", "%d %b, %Y, %I:%M%p", "%b %d, %I:%M%p", "%d %b, %I:%M%p"):
        try:
            t = datetime.strptime(when, fmt)
        except ValueError:
            continue
        if "%Y" not in fmt:
            t = t.replace(year=now.year if t.month >= now.month else now.year + 1)
        return t.timestamp()
    return 0.0


def _app_page(appid: str) -> str:
    r = http.get(STEAM_APP.format(appid=appid), params={"l": "english"},
                 headers=HEADERS, cookies=COOKIES, timeout=15)
    r.raise_for_status()
    return r.text


def steam_free(country: str = "US") -> list[FreeGame]:
    rows, _ = _search({"maxprice": "free", "specials": "1"}, count=50, country=country)
    rows = [r for r in rows if r["discount"] >= 100 and r["final_cents"] == 0]
    appids = list(dict.fromkeys(r["appid"] for r in rows if r["appid"]))
    pages: dict[str, str] = {}
    if appids:
        with ThreadPoolExecutor(max_workers=min(6, len(appids))) as pool:
            pages = dict(zip(appids, pool.map(_app_page_safe, appids)))
    games = []
    for r in rows:
        until, dlc = parse_steam_app_page(pages.get(r["appid"], ""))
        ends = _steam_until(until)
        games.append(FreeGame(
            store="steam", key=f"steam|{r['key']}|{until}", title=r["title"], url=r["url"],
            image=r["image"], until=until, ends=ends, kind="dlc" if dlc else "game",
            review=r["review"], review_pct=r["review_pct"], reviews=r["reviews"]))
    games.sort(key=lambda g: (g.kind != "game", g.ends or 9e12))
    return games


def _app_page_safe(appid: str) -> str:
    if not appid:
        return ""
    try:
        return _app_page(appid)
    except Exception as exc:
        log.debug("Steam page %s unavailable: %s", appid, exc)
        return ""


# ---------------------------------------------------------------------------
# Steam: deep discounts on the top sellers
# ---------------------------------------------------------------------------
def steam_deals(country: str = "US", top: int = 200, min_discount: int = 50) -> list[Deal]:
    """Top sellers on sale at ``min_discount``% off or more, best-selling first."""
    deals: list[Deal] = []
    seen: set[str] = set()
    rank = 0
    for start in range(0, max(1, top), 100):
        rows, total = _search({"filter": "topsellers", "specials": "1"},
                              start=start, count=min(100, top - start), country=country)
        for r in rows:
            rank += 1
            if r["key"] in seen or r["discount"] < min_discount or r["discount"] >= 100:
                continue
            seen.add(r["key"])
            deals.append(Deal(key=r["key"], title=r["title"], url=r["url"],
                              discount=r["discount"], price=r["price"], original=r["original"],
                              image=r["image"], review=r["review"], review_pct=r["review_pct"],
                              reviews=r["reviews"], rank=rank))
        if not rows or start + 100 >= total:
            break
    return deals


# ---------------------------------------------------------------------------
# 🏆 All-time low prices (CheapShark: free, no key; USD, Steam + big stores)
# ---------------------------------------------------------------------------
CHEAPSHARK = "https://www.cheapshark.com/api/1.0/games"
#: CheapShark asks clients to name themselves; a generic name, no personal details.
CHEAPSHARK_HEADERS = {"User-Agent": "TVCalendarTracker/1.0 (personal desktop app)"}
NEW_LOW_DAYS = 14       # an all-time low set this recently counts as "new"
STEAM_STORE_ID = "1"


#: New CheapShark ids looked up per check (the rest wait for the next one), and
#: the time those lookups may take: a rate-limited CheapShark must never hold
#: up the deals check.
ID_LOOKUPS_PER_CHECK = 40
ID_LOOKUP_BUDGET = 60.0
_cs_session = None


class RateLimited(RuntimeError):
    """CheapShark said 429: stop asking for this check."""


def _cs_get(params: dict, timeout: float = 15):
    """GET on CheapShark with a plain session: no automatic retries, so a
    429 with a long Retry-After fails fast instead of stalling the check."""
    global _cs_session
    if _cs_session is None:
        import requests
        _cs_session = requests.Session()
    r = _cs_session.get(CHEAPSHARK, params=params, headers=CHEAPSHARK_HEADERS, timeout=timeout)
    if r.status_code == 429:
        raise RateLimited("CheapShark rate limit (429)")
    r.raise_for_status()
    return r


def cheapshark_id(appid: str) -> str:
    """CheapShark's game id for a Steam app ('' when it doesn't track it)."""
    r = _cs_get({"steamAppID": appid})
    for game in r.json() or []:
        if str(game.get("steamAppID")) == str(appid):
            return str(game.get("gameID") or "")
    return ""


def low_status(info: dict, now: float | None = None) -> tuple[str, str, str]:
    """``(lowest, low_price, low_date)`` from a CheapShark game record: is
    Steam's price right now the lowest this game has ever cost?"""
    now = time.time() if now is None else now
    low = info.get("cheapestPriceEver") or {}
    try:
        low_price, low_ts = float(low.get("price")), int(low.get("date") or 0)
    except (TypeError, ValueError):
        return "", "", ""
    steam = [d for d in info.get("deals") or [] if str(d.get("storeID")) == STEAM_STORE_ID]
    when = datetime.fromtimestamp(low_ts).date().isoformat() if low_ts else ""
    text = f"${low_price:.2f}"
    if not steam:
        return "", text, when
    try:
        price = float(steam[0].get("price"))
    except (TypeError, ValueError):
        return "", text, when
    if price > low_price + 0.005:
        return "", text, when
    fresh = low_ts and (now - low_ts) <= NEW_LOW_DAYS * 86400
    return ("new" if fresh else "match"), text, when


def price_lows(appids, known_ids: dict) -> dict[str, tuple[str, str, str]]:
    """All-time-low status per Steam app. ``known_ids`` (appid -> CheapShark id)
    is filled in for apps looked up for the first time, so a later check costs
    one request per 25 games."""
    appids = [str(a) for a in dict.fromkeys(appids) if a]
    missing = [a for a in appids if a not in known_ids][:ID_LOOKUPS_PER_CHECK]
    started = time.monotonic()
    for appid in missing:             # one at a time: CheapShark rate-limits bursts
        if time.monotonic() - started > ID_LOOKUP_BUDGET:
            break
        try:
            known_ids[appid] = cheapshark_id(appid)
        except RateLimited:
            log.info("🏆 CheapShark is rate-limiting; the rest of the ids wait for the next check.")
            break
        except Exception as exc:
            log.debug("CheapShark lookup for %s failed: %s", appid, exc)   # tried again next check
        time.sleep(1.0)
    by_gid = {known_ids[a]: a for a in appids if known_ids.get(a)}
    out: dict[str, tuple[str, str, str]] = {}
    gids = list(by_gid)
    for i in range(0, len(gids), 25):
        r = _cs_get({"ids": ",".join(gids[i:i + 25])}, timeout=20)
        for gid, info in (r.json() or {}).items():
            if gid in by_gid and isinstance(info, dict):
                out[by_gid[gid]] = low_status(info)
    return out
