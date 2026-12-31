from __future__ import annotations

"""Filler-episode counts for anime, from Anime Filler List.

Powers the bracketed filler figure in the watch-time calculator — "how much
of the runtime is filler" only makes sense for anime, and this is the only
source that tracks it per-episode across the medium.

Anime Filler List has no public API, so this scrapes their per-show page.
Like every other scraped source in this app (Steam wishlist, HowLongToBeat),
it fails quietly: any error returns ``None`` and the caller renders the total
without a filler bracket rather than a broken page.

CAVEAT FOR MAINTAINERS: this was written and unit-tested against realistic
mocked HTML, but the live site is unreachable from the environment this was
built in. The slug-guessing and the page-parsing are both best-effort
reconstructions of the site's known conventions, not verified against a real
response. If filler counts never appear after this ships, start here — the
selectors in ``_parse_filler_count`` are the first thing to check against the
actual page source.
"""

import re
import unicodedata

from bs4 import BeautifulSoup

from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

BASE = "https://www.animefillerlist.com"

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
}

#: Titles the site's own naming diverges from TMDB's on. Extend as mismatches
#: turn up — a wrong slug just means a 404 and a quiet "no filler data" for
#: that one show, never a crash.
SLUG_OVERRIDES = {
    "one piece": "one-piece",
    "naruto shippuden": "naruto-shippuden",
    "naruto shippuuden": "naruto-shippuden",
    "my hero academia": "boku-no-hero-academia",
    "attack on titan": "shingeki-no-kyojin",
    "demon slayer": "kimetsu-no-yaiba",
    "jujutsu kaisen": "jujutsu-kaisen",
}


def _slugify(name: str) -> str:
    """Best-effort match to the site's URL convention: lowercase, hyphenated,
    articles and punctuation stripped — the same shape ``domain.watchlist``
    already normalises titles to, applied here as a URL slug instead."""
    text = unicodedata.normalize("NFKD", name or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    text = re.sub(r"\s+", "-", text).strip("-")
    return text


def _parse_filler_count(html_text: str) -> tuple[int, int] | None:
    """``(total_episodes, filler_episodes)`` from a show page, or ``None``.

    The site lists every episode in a table with a per-row status class
    (canon / filler / mixed / anime-canon). Counting rows whose class
    contains "filler" is more robust than depending on any headline summary
    text, which has changed wording before and will again.
    """
    try:
        soup = BeautifulSoup(html_text, "html.parser")
    except Exception:
        return None

    rows = soup.select("tr.filler, tr.manga-canon, tr.anime-canon, tr.mixed-canon, tr[class*='canon'], tr[class*='filler']")
    if not rows:
        # Fallback: some site revisions render episodes as list items with a
        # per-item status class rather than table rows.
        rows = soup.select("[class*='Episode'][class*='filler'], [class*='Episode'][class*='canon']")
    if not rows:
        return None

    total = len(rows)
    filler = sum(1 for row in rows if "filler" in (row.get("class") or []))
    if total == 0:
        return None
    return total, filler


@ttl_cache(ttl=30 * 24 * 3600)  # a finished show's filler list never changes
def get_filler_info(show_name: str) -> tuple[int, int] | None:
    """``(total_episodes, filler_episodes)`` for ``show_name``, or ``None``
    when the show isn't listed, the slug guess missed, or the site is
    unreachable. Never raises.
    """
    key = (show_name or "").strip().lower()
    if not key:
        return None

    slug = SLUG_OVERRIDES.get(key, _slugify(show_name))
    if not slug:
        return None

    url = f"{BASE}/shows/{slug}"
    try:
        response = http.get(url, headers=HEADERS, timeout=8)
    except Exception as exc:
        log.debug("Filler list request failed for %r (%s): %s", show_name, url, exc)
        return None

    if response.status_code != 200:
        return None

    result = _parse_filler_count(response.text)
    if result:
        log.info("Filler list: %r -> %d/%d filler", show_name, result[1], result[0])
    return result
