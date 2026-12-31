from __future__ import annotations

"""Playtime estimates from HowLongToBeat.

Answers "should I start this?" for the ``game`` rows on the sheet: roughly how
long the main story takes, how long with the side content, and how long to
100% it.

HowLongToBeat publishes no public API. The site's own search is a POST to an
endpoint whose path carries a key embedded in the frontend JavaScript bundle,
and both the key and the payload shape change without notice. This module is
therefore written to fail quietly and often:

* the key is discovered at runtime and cached, never hardcoded;
* several endpoint shapes are tried in turn;
* any failure returns ``None`` and the caller renders no badge.

A missing playtime is invisible in the UI. A raised exception would take down
the panel, so nothing in here is allowed to raise.
"""

import json
import re
from dataclasses import dataclass

from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

BASE = "https://howlongtobeat.com"

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
    "Referer": f"{BASE}/",
    "Origin": BASE,
    "Content-Type": "application/json",
    "Accept": "*/*",
}


@dataclass(frozen=True)
class GameTimes:
    """Playtime estimates for one game, in hours."""

    name: str
    main: float | None = None            # main story
    main_extra: float | None = None      # main + sides
    completionist: float | None = None   # 100%
    game_id: int | None = None

    @property
    def url(self) -> str:
        return f"{BASE}/game/{self.game_id}" if self.game_id else f"{BASE}/?q="

    @property
    def headline(self) -> str:
        """The single number worth putting on a card."""
        if self.main:
            return f"{self.main:g}h"
        if self.main_extra:
            return f"{self.main_extra:g}h"
        if self.completionist:
            return f"{self.completionist:g}h"
        return ""

    @property
    def tooltip(self) -> str:
        parts = []
        if self.main:
            parts.append(f"Main story {self.main:g}h")
        if self.main_extra:
            parts.append(f"Main + extras {self.main_extra:g}h")
        if self.completionist:
            parts.append(f"Completionist {self.completionist:g}h")
        return " · ".join(parts) or "No playtime data"

    def __bool__(self) -> bool:
        return any((self.main, self.main_extra, self.completionist))


def _hours(seconds) -> float | None:
    """HLTB reports seconds; round to a sensible half hour."""
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    return round(value / 3600 * 2) / 2


@ttl_cache(ttl=24 * 3600, copy_result=False)
def _search_key() -> str | None:
    """Scrape the search key out of the site's JavaScript bundle.

    The key rotates, which is why it is discovered rather than configured.
    Cached for a day; a miss simply means no playtimes this session.
    """
    try:
        page = http.get(BASE, headers={"User-Agent": HEADERS["User-Agent"]}, timeout=8)
        if page.status_code != 200:
            return None

        # The bundle is referenced from the HTML; the key lives inside it.
        scripts = re.findall(r'src="(/_next/static/chunks/pages/_app-[^"]+\.js)"', page.text)
        for script in scripts:
            bundle = http.get(f"{BASE}{script}",
                              headers={"User-Agent": HEADERS["User-Agent"]}, timeout=8)
            if bundle.status_code != 200:
                continue
            # Concatenated string literals forming ".../api/<key>"
            match = re.search(r'/api/\w+/"\.concat\("(\w+)"\)\.concat\("(\w+)"\)', bundle.text)
            if match:
                return match.group(1) + match.group(2)
            match = re.search(r'"/api/(?:search|seek|find)/"\.concat\("([^"]+)"\)', bundle.text)
            if match:
                return match.group(1)
    except Exception as exc:
        log.debug("HLTB key discovery failed: %s", exc)
    return None


def _payload(name: str) -> dict:
    return {
        "searchType": "games",
        "searchTerms": name.split(),
        "searchPage": 1,
        "size": 5,
        "searchOptions": {
            "games": {
                "userId": 0, "platform": "", "sortCategory": "popular",
                "rangeCategory": "main", "rangeTime": {"min": None, "max": None},
                "gameplay": {"perspective": "", "flow": "", "genre": ""},
                "modifier": "",
            },
            "users": {"sortCategory": "postcount"},
            "filter": "", "sort": 0, "randomizer": 0,
        },
        "useCache": True,
    }


def _parse_hit(hit: dict) -> GameTimes | None:
    if not isinstance(hit, dict):
        return None
    name = hit.get("game_name") or hit.get("profile_name") or ""
    times = GameTimes(
        name=str(name),
        main=_hours(hit.get("comp_main")),
        main_extra=_hours(hit.get("comp_plus")),
        completionist=_hours(hit.get("comp_100")),
        game_id=hit.get("game_id"),
    )
    return times if times else None


@ttl_cache(ttl=7 * 24 * 3600, copy_result=False)   # playtimes barely move
def get_game_times(name: str) -> GameTimes | None:
    """Best-effort playtime lookup for ``name``.

    Returns ``None`` when HowLongToBeat can't be reached, the endpoint has
    changed shape again, or the game simply isn't listed. Never raises.
    """
    query = (name or "").strip()
    if not query:
        return None

    key = _search_key()
    endpoints = []
    if key:
        endpoints += [f"{BASE}/api/seek/{key}", f"{BASE}/api/search/{key}",
                      f"{BASE}/api/find/{key}"]
    endpoints += [f"{BASE}/api/search", f"{BASE}/api/seek"]

    for endpoint in endpoints:
        try:
            response = http.post(endpoint, headers=HEADERS,
                                 data=json.dumps(_payload(query)), timeout=8)
        except Exception as exc:
            log.debug("HLTB request to %s failed: %s", endpoint, exc)
            continue

        if response.status_code != 200:
            continue
        try:
            data = response.json()
        except Exception:
            continue

        hits = data.get("data") if isinstance(data, dict) else None
        if not hits:
            continue
        for hit in hits:
            parsed = _parse_hit(hit)
            if parsed:
                log.info("HLTB: %r -> %s", query, parsed.headline)
                return parsed

    log.debug("HLTB: no playtime found for %r", query)
    return None
