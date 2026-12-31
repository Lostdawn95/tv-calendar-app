from __future__ import annotations

"""Steam's most-wishlisted upcoming games.

The 🕹️ browser's first tab. Where the IGDB Top 50 ranks by IGDB hypes, this is
Steam's own "Popular Upcoming" ordering — a wishlist ranking taken straight
from the store, which is the number publishers actually watch.

Steam publishes no documented API for this. The store's search page accepts
``filter=popularwishlist`` and returns the ranked list as HTML, which is what
this parses. As with every scraped source in this project it fails quietly:
any error returns an empty list and the tab shows its "nothing found" message
rather than breaking the modal.

Results are returned as :class:`~tv_calendar.api.igdb.GameRelease` objects, the
same type the IGDB tabs produce, so the existing renderer draws them with
identical dates, posters and layout — one row template for all three tabs.
"""

import re
from datetime import datetime

from bs4 import BeautifulSoup

from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger
from ..infra.prefetch import prefetch
from .igdb import GameRelease

log = get_logger(__name__)

SEARCH_URL = "https://store.steampowered.com/search/"
STORE_APP_URL = "https://store.steampowered.com/app/{appid}/"

#: Steam publishes two shapes of store art per app. The portrait "library"
#: art matches the modal's cover box exactly, so it's preferred; the wide
#: header capsule is the fallback, since it exists for practically every app
#: while the portrait art does not.
PORTRAIT_URL = "https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_600x900.jpg"
HEADER_URL = "https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg"

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
    "Accept-Language": "en-US,en;q=0.9",
}

#: Steam shows an age gate / region prompt without these.
COOKIES = {"birthtime": "0", "mature_content": "1", "wants_mature_content": "1"}

_DATE_FORMATS = ("%d %b, %Y", "%b %d, %Y", "%d %B, %Y", "%B %d, %Y", "%b %Y", "%B %Y")


def _parse_release(text: str) -> tuple[str, int]:
    """Turn Steam's release string into ``(human, unix_timestamp)``.

    Steam is loose here: exact dates, quarters ("Q1 2026"), bare years, and
    free text ("Coming soon", "To be announced"). Anything unparseable keeps
    its original wording and gets a timestamp of 0, which the renderer treats
    as "date unknown" rather than 1970.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return "TBA", 0

    for fmt in _DATE_FORMATS:
        try:
            parsed = datetime.strptime(cleaned, fmt)
            return parsed.strftime("%d %b %Y"), int(parsed.timestamp())
        except ValueError:
            continue

    return cleaned, 0


def _appid_from_row(row) -> str:
    """The store app id for a search row.

    The href is checked FIRST. ``data-ds-appid`` is unreliable: on bundle and
    package rows it carries a bundle/package id, and building a CDN path from
    one yields a dead image — which is exactly why some rows rendered with no
    art at all. The /app/ href is unambiguous when it is present.
    """
    match = re.search(r"/app/(\d+)", row.get("href", "") or "")
    if match:
        return match.group(1)

    value = row.get("data-ds-appid")
    if value:
        # Bundles list their member apps here, comma separated; the first is
        # the headline game and the one whose art we want.
        return str(value).split(",")[0].strip()
    return ""


@ttl_cache(ttl=24 * 3600, copy_result=False)
def _cover_for(appid: str) -> tuple[str, bool]:
    """Best available art for ``appid`` as ``(url, is_landscape)``.

    Steam has no endpoint that says which art shapes exist, so this asks: a
    cheap HEAD for the portrait art, falling back to the wide header capsule.
    Verifying server-side means a missing image never reaches the browser as a
    broken-image box — the row shows the 🎮 placeholder instead.

    Cached for a day, and the whole list is checked concurrently, so this costs
    one round of parallel HEADs per refresh rather than one per render.
    """
    if not appid:
        return "", False

    portrait = PORTRAIT_URL.format(appid=appid)
    header = HEADER_URL.format(appid=appid)

    for url, landscape in ((portrait, False), (header, True)):
        try:
            response = http.head(url, headers=HEADERS, timeout=6, allow_redirects=True)
            if response.status_code == 200:
                return url, landscape
        except Exception as exc:
            log.debug("Steam art check failed for %s: %s", url, exc)
    return "", False


@ttl_cache(ttl=6 * 3600)
def fetch_top_wishlisted(limit: int = 50, force: bool = False) -> list[GameRelease]:
    """Steam's most-wishlisted upcoming games, highest first.

    ``force`` is accepted so the modal's Refresh button can share one call
    signature across all three tabs; the cache is cleared by the caller.
    """
    limit = max(1, min(int(limit or 50), 100))

    params = {
        "filter": "popularwishlist",
        "ndl": "1",
        "os": "win",
        "ignore_preferences": "1",
    }

    try:
        response = http.get(SEARCH_URL, params=params, headers=HEADERS,
                            cookies=COOKIES, timeout=12)
        response.raise_for_status()
    except Exception as exc:
        log.warning("Steam wishlist fetch failed: %s", exc)
        return []

    try:
        soup = BeautifulSoup(response.text, "html.parser")
    except Exception as exc:
        log.warning("Steam wishlist parse failed: %s", exc)
        return []

    rows = soup.select("a.search_result_row")
    if not rows:
        log.warning("Steam wishlist: no rows found — the page layout may have changed")
        return []

    # Warm the art lookups concurrently: 50 sequential HEADs would take longer
    # than the page fetch itself, and each is cached for a day afterwards.
    prefetch(_cover_for, [_appid_from_row(r) for r in rows[:limit]],
             workers=12, label="Steam cover art")

    games: list[GameRelease] = []
    seen: set[str] = set()

    for rank, row in enumerate(rows, start=1):
        if len(games) >= limit:
            break
        try:
            title_el = row.select_one(".title")
            name = title_el.text.strip() if title_el else ""
            if not name or name.lower() in seen:
                continue
            seen.add(name.lower())

            released_el = row.select_one(".search_released")
            human, timestamp = _parse_release(released_el.text if released_el else "")

            appid = _appid_from_row(row)
            cover, landscape = _cover_for(appid) if appid else ("", False)
            if not cover:
                # Last resort: the small capsule Steam puts in the search row
                # itself. Low resolution, but it is wide, so flag it as such.
                image = row.select_one("img")
                cover = (image.get("src") or "") if image else ""
                landscape = bool(cover)

            platforms = []
            if row.select_one(".platform_img.win"):
                platforms.append("PC")
            if row.select_one(".platform_img.mac"):
                platforms.append("Mac")
            if row.select_one(".platform_img.linux"):
                platforms.append("Linux")

            games.append(GameRelease(
                name=name,
                release_date_human=human,
                release_timestamp=timestamp,
                platform=", ".join(platforms) or "PC",
                genres=(),                      # not exposed on the search row
                studios="",                     # ditto
                # Steam publishes a wishlist *rank*, not a hype count, so the
                # renderer's "🔥 N" badge would be showing an invented number.
                # Left at 0 to hide it; the rank circle carries the ordering.
                anticipation=0,
                cover_url=cover,
                art_landscape=landscape,
            ))
        except Exception as exc:
            log.debug("Skipped a Steam row: %s", exc)
            continue

    log.info("Steam: %d most-wishlisted games fetched", len(games))
    return games


def clear_cache() -> None:
    """Drop the cached list and art lookups so the next fetch goes live."""
    for cached in (fetch_top_wishlisted, _cover_for):
        try:
            cached.cache_clear()
        except Exception:
            pass
