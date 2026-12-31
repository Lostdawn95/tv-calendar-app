from __future__ import annotations

"""Rotten Tomatoes score lookup and URL slug construction."""

import json
import re
from functools import lru_cache

from bs4 import BeautifulSoup

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

class _NotCacheable(Exception):
    """Carries a result that must be returned but NOT cached (a transient
    failure: TMDB or the RT page answered non-200)."""

    def __init__(self, result):
        super().__init__("not cacheable")
        self.result = result


def get_rotten_tomato_scores(media_name):
    """``(critics_score, audience_score, rt_url)`` for a title.

    PERF: this was uncached, and the Search panel calls it for every TV and
    movie result on every search — including the extra re-searches a result
    click and a theme toggle cause. Each call is a TMDB search, a full RT page
    download and an HTML parse. Results are now cached for 6 h (the same
    lifetime the Upcoming panel's RT lookups use). Only a definitive answer is
    cached: a non-200 from TMDB or RT is returned as before but retried next
    time, and a network exception still propagates exactly as it always did.
    """
    try:
        return _rt_scores_cached(media_name)
    except _NotCacheable as transient:
        return transient.result


@ttl_cache(ttl=6 * 3600, copy_result=False)  # tuple of scalars
def _rt_scores_cached(media_name):
    critics, audience, rt_url, cacheable = _fetch_rt_scores(media_name)
    if not cacheable:
        raise _NotCacheable((critics, audience, rt_url))
    return critics, audience, rt_url


def _scorecard_value(block):
    """A score out of RT's scorecard JSON: ``"score": "96"`` in the old page
    layout, ``"scorePercent": "96%"`` in the current one. ``None`` if blank."""
    if not isinstance(block, dict):
        return None
    for key in ("score", "scorePercent"):
        value = block.get(key)
        if value in (None, ""):
            continue
        digits = re.match(r"\s*(\d+)", str(value))
        if digits:
            return digits.group(1)
    return None


def _fetch_rt_scores(media_name):
    """The original lookup, unchanged, plus a 4th "safe to cache" flag."""
    tmdb_ok = {"value": True}

    def get_tmdb_info(title):
        search_url = f"{config.TMDB_API_BASE}/search/multi"
        params = {"api_key": config.TMDB_API_KEY, "query": title}
        response = http.get(search_url, params=params)
        if response.status_code == 200:
            results = response.json().get("results", [])
            if results:
                first = results[0]
                media_type = first.get("media_type")
                name = first.get("title") or first.get("name")
                return media_type, name
        else:
            tmdb_ok["value"] = False
        return None, None

    def format_slug(name):
        name = name.lower()
        name = re.sub(r"[^\w\s]", "", name)
        return re.sub(r"\s+", "_", name.strip())

    media_type, name = get_tmdb_info(media_name)
    if not media_type or not name:
        return None, None, None, tmdb_ok["value"]  # Could not resolve media name

    slug = format_slug(name)
    base_url = "https://www.rottentomatoes.com"

    if media_type == "tv":
        rt_url = f"{base_url}/tv/{slug}"
    elif media_type == "movie":
        rt_url = f"{base_url}/m/{slug}"
    else:
        return None, None, None, True  # Unknown media type

    headers = {"User-Agent": "Mozilla/5.0"}
    response = http.get(rt_url, headers=headers)

    if response.status_code == 200:
        soup = BeautifulSoup(response.text, "html.parser")
        script_tag = soup.find("script", {"id": "media-scorecard-json", "type": "application/json"})

        if script_tag:
            try:
                data = json.loads(script_tag.string.strip())
                audience_score = _scorecard_value(data.get("audienceScore"))
                critics_score = _scorecard_value(data.get("criticsScore"))
                return critics_score, audience_score, rt_url, True
            except json.JSONDecodeError:
                return None, None, rt_url, False  # Garbled page: retry next time
        else:
            # Scorecard not found. Could be an unrated title, but also a bot
            # check / consent page served with 200, so don't cache it (the
            # pre-cache code retried on every search too).
            return None, None, rt_url, False
    elif response.status_code == 404:
        return None, None, rt_url, True  # No such page: a definitive answer
    else:
        return None, None, rt_url, False  # Page failed to load (transient)

@lru_cache(maxsize=500)
def convert_tmdb_to_rottentomatoes(tmdb_url):
    match = re.search(r'https://www.themoviedb.org/movie/\d+-([a-z0-9-_]+)', tmdb_url)
    if match:
        movie_title = match.group(1).replace('-', '_')
        return f"https://www.rottentomatoes.com/m/{movie_title}"
    return "Invalid URL"

@lru_cache(maxsize=500)
def url_scores(url):
    headers = {
        'User-Agent': 'Mozilla/5.0',
        'Accept-Language': 'en-US,en;q=0.9',
    }
    try:
        response = http.get(url, headers=headers, timeout=6)
        response.raise_for_status()
        page = response.text

        audience_match = re.search(r'"audienceScore"\s*:\s*\{.*?"scorePercent"\s*:\s*(\d+).*?"bandedRatingCount"\s*:\s*(\d+)', page)
        critics_match = re.search(r'"criticsScore"\s*:\s*\{.*?"scorePercent"\s*:\s*(\d+).*?"ratingCount"\s*:\s*(\d+)', page)

        audience_score = audience_match.group(1) if audience_match else "N/A"
        audience_count = audience_match.group(2) if audience_match else "N/A"
        critics_score = critics_match.group(1) if critics_match else "N/A"
        critics_count = critics_match.group(2) if critics_match else "N/A"

        return critics_score, critics_count, audience_score, audience_count

    except Exception as e:
        log.error(f"Error fetching RT scores: {e}")
        return "N/A", "N/A", "N/A", "N/A"

@ttl_cache(ttl=6 * 3600, copy_result=False)  # tuple of scalars
def fetch_rt_summary(url):
    """Existence check + critics score from a **single** page fetch.

    The upcoming panel used to GET each Rotten Tomatoes page twice — once to
    see whether it 404s, then again through :func:`url_scores` to read the
    score off the very same HTML. This does both in one request and caches the
    pair for six hours (scores barely move, and a missing page stays missing).

    Returns ``(exists: bool, critics_score: str)``; the score is ``"N/A"`` when
    the page exists but carries no scorecard yet, which is normal for a title
    that hasn't been reviewed.
    """
    headers = {
        'User-Agent': 'Mozilla/5.0',
        'Accept-Language': 'en-US,en;q=0.9',
    }
    try:
        response = http.get(url, headers=headers, timeout=6)
    except Exception as e:
        log.warning(f"RT summary fetch failed for {url}: {e}")
        return False, "N/A"

    if response.status_code != 200:
        return False, "N/A"

    critics_match = re.search(
        r'"criticsScore"\s*:\s*\{.*?"scorePercent"\s*:\s*(\d+).*?"ratingCount"\s*:\s*(\d+)',
        response.text,
    )
    return True, (critics_match.group(1) if critics_match else "N/A")


def slugify(name, release_date=None, media_type=None):
    base_slug = re.sub(r'[^a-z0-9_]', '', name.lower().replace(' ', '_').replace(':', ''))
    if media_type == 'movie' and release_date and len(release_date) >= 4:
        year = release_date[:4]
        return f"{base_slug}_{year}"
    return base_slug

def check_rt_url_fast(url):
    try:
        r = http.get(url, timeout=5)
        return r.status_code == 200
    except:
        return False    

def make_rt_url(query_title: str) -> str:
    """
    Slugifies a movie name and returns the Rotten Tomatoes URL (no year).
      e.g. "The Fantastic Four: First Steps" → "the_fantastic_four_first_steps"
      → "https://www.rottentomatoes.com/m/the_fantastic_four_first_steps"
    """
    slug = re.sub(r"\s+", "_", query_title.strip().lower())
    slug = re.sub(r"[:’'\",!?&]", "", slug)  # remove punctuation
    return f"https://www.rottentomatoes.com/m/{slug}"
