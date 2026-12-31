from __future__ import annotations

"""Streaming availability ("where to watch") via TMDB.

TMDB aggregates JustWatch data at ``/{media_type}/{id}/watch/providers``, which
returns availability per country. No extra key or account is needed — the TMDB
key already configured for episodes and posters covers this too, so a badge
costs one cached request per title.

Availability is region-specific: a show on Netflix in the US may be on a local
service (or nowhere) in Israel, so the region is a setting rather than a
constant. Set ``WATCH_REGION`` to an ISO 3166-1 country code.
"""

from typing import NamedTuple

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger
from ..infra.prefetch import prefetch

log = get_logger(__name__)

#: TMDB serves provider logos from the same image CDN as posters.
LOGO_BASE = "https://image.tmdb.org/t/p/w92"

#: Offer types, best first. "flatrate" is what people mean by "is it streaming":
#: included with a subscription. Free/ads next, then paid transactions.
OFFER_PRIORITY = ("flatrate", "free", "ads", "rent", "buy")

OFFER_LABELS = {
    "flatrate": "Streaming",
    "free": "Free",
    "ads": "Free with ads",
    "rent": "Rent",
    "buy": "Buy",
}


class Provider(NamedTuple):
    """One place to watch a title, in one region."""
    name: str
    logo_url: str
    offer: str          # one of OFFER_PRIORITY
    link: str           # TMDB's JustWatch landing page for this title/region

    @property
    def offer_label(self) -> str:
        return OFFER_LABELS.get(self.offer, self.offer.title())


@ttl_cache(ttl=24 * 3600)  # availability changes on licensing timescales
def get_watch_providers(media_type: str, tmdb_id: int) -> tuple[Provider, ...]:
    """Where ``tmdb_id`` can be watched in ``config.WATCH_REGION``.

    Returns providers ordered by offer type (subscription first) and then by
    TMDB's own display priority, deduplicated by provider name so a service
    offering both streaming *and* rental appears once, under the better offer.

    Returns an empty tuple on any failure or when nothing is available — the
    caller renders nothing, which is the correct outcome either way.
    """
    if not media_type or not tmdb_id:
        return ()
    if media_type not in ("tv", "movie"):
        return ()

    region = (getattr(config, "WATCH_REGION", "US") or "US").upper()
    url = f"{config.TMDB_API_BASE}/{media_type}/{int(tmdb_id)}/watch/providers"

    try:
        response = http.get(url, params={"api_key": config.TMDB_API_KEY}, timeout=6)
        response.raise_for_status()
        regions = response.json().get("results", {})
    except Exception as e:
        log.warning(f"Watch providers lookup failed for {media_type}/{tmdb_id}: {e}")
        return ()

    entry = regions.get(region)
    if not entry:
        return ()

    link = entry.get("link", "")
    seen: dict[str, Provider] = {}

    for offer in OFFER_PRIORITY:
        for item in entry.get(offer) or []:
            name = item.get("provider_name")
            logo = item.get("logo_path")
            if not name or name in seen:      # first offer type wins
                continue
            seen[name] = Provider(
                name=name,
                logo_url=f"{LOGO_BASE}{logo}" if logo else "",
                offer=offer,
                link=link,
            )

    return tuple(seen.values())


def streaming_only(providers: tuple[Provider, ...]) -> tuple[Provider, ...]:
    """Just the subscription/free offers — what you can watch without paying again."""
    return tuple(p for p in providers if p.offer in ("flatrate", "free", "ads"))


def bulk_watch_providers(pairs, include_paid: bool | None = None) -> dict[int, tuple[Provider, ...]]:
    """Look up many titles at once, concurrently, keyed by TMDB id.

    ``pairs`` is an iterable of ``(media_type, tmdb_id)``. This is the entry
    point every panel uses — the upcoming list, My Library, Up Next — so they
    all get the same filtering and share one cache.
    """
    if not getattr(config, "SHOW_WATCH_PROVIDERS", True):
        return {}

    wanted = [(str(m), int(i)) for m, i in pairs
              if m in ("tv", "movie") and i is not None]
    if not wanted:
        return {}

    prefetch(lambda pair: get_watch_providers(*pair), wanted,
             workers=10, label="watch providers")

    if include_paid is None:
        include_paid = getattr(config, "WATCH_INCLUDE_PAID", False)

    found: dict[int, tuple[Provider, ...]] = {}
    for media_type, tmdb_id in wanted:
        providers = get_watch_providers(media_type, tmdb_id)
        if not include_paid:
            providers = streaming_only(providers)
        if providers:
            found[tmdb_id] = providers
    return found
