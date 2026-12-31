from __future__ import annotations

"""Trailer discovery: YouTube Data API plus front-end HTML fallback."""

import json
import re
from urllib.parse import quote_plus

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

MARVEL_CHANNEL_ID = config.MARVEL_CHANNEL_ID

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"

#: Only titles containing one of these (case-insensitive) qualify — matches
#: "only stuff with Teaser or trailer in their name" exactly, on the video's
#: actual title text, not a general keyword search that could also match
#: descriptions/tags on unrelated videos.
_TRAILER_KEYWORDS = ("trailer", "teaser")


@ttl_cache(ttl=7 * 24 * 3600)  # a channel's uploads playlist id is permanent
def get_channel_uploads_playlist_id(handle: str) -> str | None:
    """The special "uploads" playlist backing ``@handle``'s Videos tab.

    Every channel's full upload history lives in one playlist id derived
    from the channel id — fetching THAT playlist (1 quota unit per page) is
    far cheaper than ``search.list`` (100 quota units per call) for "get
    this channel's recent videos", which is all this needs.
    """
    data = http.get_json(f"{YOUTUBE_API_BASE}/channels", params={
        "key": config.YT_API_KEY, "part": "contentDetails", "forHandle": handle,
    })
    items = (data or {}).get("items") or []
    if not items:
        return None
    return items[0].get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")


@ttl_cache(ttl=45 * 60)  # new uploads are frequent; stay reasonably fresh
def get_channel_trailer_videos(handle: str, max_candidates: int = 100) -> tuple[dict, ...] | None:
    """Recent trailer/teaser uploads from ``@handle``, newest first.

    Walks up to ``max_candidates`` of the channel's most recent uploads
    (paginated, 1 quota unit per 50), then keeps only the ones whose TITLE
    contains "trailer" or "teaser" — a plain string search would also
    match unrelated videos via description/tags, which a strict title check
    avoids. View counts and durations need a separate ``videos.list`` call
    (playlist items don't carry statistics), batched 50 ids at a time.

    Returns ``None`` on failure so the caller can show "unavailable" rather
    than an empty grid that looks like the channel just has no trailers.
    """
    candidates: list[dict] = []
    page_token = None
    try:
        playlist_id = get_channel_uploads_playlist_id(handle)
        if not playlist_id:
            return None

        while len(candidates) < max_candidates:
            data = http.get_json(f"{YOUTUBE_API_BASE}/playlistItems", params={
                "key": config.YT_API_KEY, "part": "snippet", "maxResults": 50,
                "playlistId": playlist_id,
                **({"pageToken": page_token} if page_token else {}),
            })
            if not data:
                break
            for item in data.get("items", []):
                snippet = item.get("snippet") or {}
                title = snippet.get("title", "")
                if not any(kw in title.lower() for kw in _TRAILER_KEYWORDS):
                    continue
                video_id = (snippet.get("resourceId") or {}).get("videoId")
                if not video_id:
                    continue
                thumb = (snippet.get("thumbnails") or {}).get("high") \
                    or (snippet.get("thumbnails") or {}).get("default") or {}
                candidates.append({
                    "video_id": video_id, "title": title,
                    "published_at": snippet.get("publishedAt", ""),
                    "thumbnail_url": thumb.get("url", ""),
                })
            page_token = data.get("nextPageToken")
            if not page_token:
                break
    except Exception as exc:
        log.warning("Couldn't list %r's uploads: %s", handle, exc)
        return None

    if not candidates:
        return tuple()

    # Stats/duration in batches of 50 ids per call (videos.list's own limit).
    stats_by_id: dict[str, dict] = {}
    try:
        for i in range(0, len(candidates), 50):
            batch = candidates[i:i + 50]
            data = http.get_json(f"{YOUTUBE_API_BASE}/videos", params={
                "key": config.YT_API_KEY, "part": "statistics,contentDetails",
                "id": ",".join(c["video_id"] for c in batch),
            })
            for item in (data or {}).get("items", []):
                stats_by_id[item["id"]] = {
                    "view_count": item.get("statistics", {}).get("viewCount"),
                    "duration": item.get("contentDetails", {}).get("duration", ""),
                }
    except Exception as exc:
        log.warning("Couldn't fetch view counts for %r: %s", handle, exc)

    for c in candidates:
        extra = stats_by_id.get(c["video_id"], {})
        c["view_count"] = extra.get("view_count")
        c["duration"] = extra.get("duration", "")
        c["url"] = f"https://www.youtube.com/watch?v={c['video_id']}"

    return tuple(candidates)


def fetch_trailer_url(movie_title):
    api_key = config.YT_API_KEY
    search_query = f"{movie_title} trailer"

    # Normalize title (e.g., "Spider-Man" → "spider man")
    def normalize(text):
        import re
        return re.sub(r'[^a-z0-9]', '', text.lower())

    movie_title_norm = normalize(movie_title)

    # Must match ALL criteria:
    def is_valid_trailer(title):
        title_norm = normalize(title)
        has_title = movie_title_norm in title_norm
        has_trailer_keyword = "trailer" in title.lower() or "teaser" in title.lower()
        return has_title and has_trailer_keyword

    def search_channel(channel_id):
        url = 'https://www.googleapis.com/youtube/v3/search'
        params = {
            'part': 'snippet',
            'q': search_query,
            'channelId': channel_id,
            'type': 'video',
            'maxResults': 5,
            'key': api_key
        }
        try:
            r = http.get(url, params=params, timeout=5)
            if r.status_code == 200:
                for item in r.json().get('items', []):
                    title = item['snippet']['title']
                    if is_valid_trailer(title):
                        return f"https://www.youtube.com/watch?v={item['id']['videoId']}"
        except Exception as e:
            log.error(f"❌ YouTube API error: {e}")
        return None

    # Only search Marvel or DC's official channels
    official_channels = {
        'Marvel': 'UCvC4D8onUfXzvjTOM-dBfEA',
        'DC': 'UCiifkYAs_bq1pt_zbNAzYGg'
    }

    for cid in official_channels.values():
        url = search_channel(cid)
        if url:
            return url

    return None  # 🚫 

def fetch_marvel_video_from_html(full_title: str) -> str | None:
    """
    Searches YouTube’s front‐end HTML (no API) with "full_title + trailer",
    and returns (in priority order):
      1) A “trailer” video whose title contains full_title
      2) Else a “teaser” video whose title contains full_title
      3) Else the first video whose title contains full_title
    Only returns if the video’s channelId == MARVEL_CHANNEL_ID.
    """
    # Strip off any trailing year, lowercase both sides
    title_clean = re.sub(r"\s+\d{4}$", "", full_title.strip(), flags=re.IGNORECASE).lower()

    # Build YouTube search URL
    query = quote_plus(f"{title_clean} trailer")
    search_url = f"https://www.youtube.com/results?search_query={query}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    try:
        resp = http.get(search_url, headers=headers, timeout=10)
        resp.raise_for_status()
        html_text = resp.text
    except Exception as e:
        log.error(f"[func.fetch_marvel_video_from_html] Download error: {e}")
        return None

    # Extract ytInitialData JSON
    match = re.search(r"ytInitialData\s*=\s*(\{.*?\});", html_text)
    if not match:
        log.warning("[func.fetch_marvel_video_from_html] Could not find ytInitialData.")
        return None

    data_str = match.group(1)
    try:
        data = json.loads(data_str)
    except json.JSONDecodeError as e:
        log.error(f"[func.fetch_marvel_video_from_html] JSON decode error: {e}")
        return None

    # Recursively collect all videoRenderer objects
    def collect_video_renderers(node, collected):
        if isinstance(node, dict):
            if "videoRenderer" in node:
                collected.append(node["videoRenderer"])
            else:
                for v in node.values():
                    collect_video_renderers(v, collected)
        elif isinstance(node, list):
            for item in node:
                collect_video_renderers(item, collected)

    video_renderers = []
    collect_video_renderers(data, video_renderers)

    # Helper to extract channelId/title/videoId from a renderer
    def parse_renderer(renderer):
        # channelId from ownerText or shortBylineText
        owner_runs = renderer.get("ownerText", {}).get("runs", [])
        if owner_runs:
            channel_id = (
                owner_runs[0]
                .get("navigationEndpoint", {})
                .get("browseEndpoint", {})
                .get("browseId")
            )
        else:
            short_runs = renderer.get("shortBylineText", {}).get("runs", [])
            if short_runs:
                channel_id = (
                    short_runs[0]
                    .get("navigationEndpoint", {})
                    .get("browseEndpoint", {})
                    .get("browseId")
                )
            else:
                channel_id = None

        runs = renderer.get("title", {}).get("runs", [])
        vid_title = "".join(r.get("text", "") for r in runs).lower()
        vid_id = renderer.get("videoId")
        return channel_id, vid_title, vid_id

    # 1) Look for “trailer” + title_clean
    for renderer in video_renderers:
        cid, vid_title, vid_id = parse_renderer(renderer)
        if cid == MARVEL_CHANNEL_ID and vid_id:
            if "trailer" in vid_title and title_clean in vid_title:
                return f"https://www.youtube.com/watch?v={vid_id}"

    # 2) Look for “teaser” + title_clean
    for renderer in video_renderers:
        cid, vid_title, vid_id = parse_renderer(renderer)
        if cid == MARVEL_CHANNEL_ID and vid_id:
            if "teaser" in vid_title and title_clean in vid_title:
                return f"https://www.youtube.com/watch?v={vid_id}"

    # 3) Fallback → first whose title contains title_clean
    for renderer in video_renderers:
        cid, vid_title, vid_id = parse_renderer(renderer)
        if cid == MARVEL_CHANNEL_ID and vid_id:
            if title_clean in vid_title:
                return f"https://www.youtube.com/watch?v={vid_id}"

    return None


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _video_renderers(node, out: list) -> list:
    if isinstance(node, dict):
        if "videoRenderer" in node:
            out.append(node["videoRenderer"])
        else:
            for v in node.values():
                _video_renderers(v, out)
    elif isinstance(node, list):
        for item in node:
            _video_renderers(item, out)
    return out


def pick_trailer(results: list[tuple[str, str]], title: str) -> str | None:
    """Best of ``(video id, video title)`` search results for ``title``.

    A trailer or teaser that names the title, then any video that names it.
    Nothing when no result names it: a random video is worse than none.
    """
    want = _norm(title)
    if not want:
        return None
    named = [(vid, t) for vid, t in results if vid and want in _norm(t)]
    for word in _TRAILER_KEYWORDS:
        for vid, t in named:
            if word in t.lower():
                return vid
    return named[0][0] if named else None


@ttl_cache(ttl=24 * 3600)
def search_trailer_video(query: str, title: str) -> str | None:
    """YouTube video id of the trailer for ``title``, from YouTube's own
    search page (no API key), or None."""
    url = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
    try:
        resp = http.get(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                                      "Accept-Language": "en-US,en;q=0.8"}, timeout=10)
        resp.raise_for_status()
        match = re.search(r"ytInitialData\s*=\s*(\{.*?\});", resp.text)
        data = json.loads(match.group(1)) if match else {}
    except Exception as exc:
        log.warning("YouTube trailer search failed for %r: %s", query, exc)
        return None
    from .trailers import looks_fake   # (trailers imports this module)

    results = []
    for r in _video_renderers(data, [])[:20]:
        runs = (r.get("title") or {}).get("runs") or []
        name = "".join(x.get("text", "") for x in runs)
        channel = "".join(x.get("text", "") for x in ((r.get("ownerText") or {}).get("runs") or []))
        if looks_fake(name, channel):          # "concept trailer", fan-made, AI, fake-trailer channels
            continue
        results.append((r.get("videoId"), name))
    return pick_trailer(results, title)
