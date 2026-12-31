"""Search & Add panel: TMDB search, result cards, add-to-calendar flow and
the notification bar.

NOTE: ``fetch_and_format_movies`` was defined twice in the original file
(main.py:2361 and main.py:2461); the second shadowed the first, so only
the second ever executed. Both are preserved here - the first under its
original name suffixed ``_unused_shadowed`` so the live behaviour is
unchanged while the dead code is not silently deleted."""
from __future__ import annotations

import calendar
import json
import os
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from functools import lru_cache
from urllib.parse import quote_plus

import dash
import dash_bootstrap_components as dbc
import pandas as pd
from bs4 import BeautifulSoup
from dash import ALL, Dash, Input, Output, State, callback_context as ctx
from dash import dash_table, dcc, exceptions, html, no_update
from dash.exceptions import PreventUpdate

from .. import config, func
from ..constants import DAILY_POP_UP_WINDOW_WIDTH
from ..domain.episodes import (
    fetch_tmdb_releases_by_date,
    fetch_upcoming_or_returning_shows,
    get_show_air_dates_by_id,
    get_show_episode_details,
    infer_season_numbers,
)
from ..domain.schedule import build_tv_and_movie_dicts_by_day_show
from ..excel.repository import repository
from ..domain.watchlist import WatchlistIndex
from ..excel.service import add_show_to_excel, load_current_data, update_excel_with_air_dates
from ..infra import cache, http
from ..infra.http import session
from ..infra.logging_setup import get_logger
from ..state import state
from ..ui import components, options, theme as style
from ..ui import badges, series_graph, tokens
from ..domain import media_links
from ..ui.calendar_view import (
    create_calendar_grid,
    generate_calendar_from_dicts,
    get_checkbox_id,
    shifted_weekdays,
)

log = get_logger(__name__)

def get_genre_names(genre_ids):
    return [config.GENRE_MAPPING.get(gid, str(gid)) for gid in genre_ids]

@lru_cache(maxsize=1000)
def cached_latest_air_date(tv_id):
    try:
        details_url = f"{config.TMDB_API_BASE}/tv/{tv_id}?api_key={config.TMDB_API_KEY}&append_to_response=seasons"
        r = http.get(details_url, timeout=5)
        if not r.ok:
            return None, None
        seasons = r.json().get("seasons", [])
        
        # Get all valid seasons (number > 0 and has episodes)
        valid_seasons = [s for s in seasons if s.get('season_number', 0) > 0 and s.get('episode_count', 0) > 0]
        if not valid_seasons:
            return None, None
            
        # Sort by season number descending to get latest season
        valid_seasons.sort(key=lambda x: x['season_number'], reverse=True)
        latest_season = valid_seasons[0]
        season_num = latest_season['season_number']
        
        # Get first episode of latest season
        ep_url = f"{config.TMDB_API_BASE}/tv/{tv_id}/season/{season_num}?api_key={config.TMDB_API_KEY}"
        er = http.get(ep_url, timeout=5)
        if not er.ok:
            return None, None
        eps = er.json().get("episodes", [])
        if not eps:
            return None, None
        
        # Find first aired episode in the season
        first_ep = None
        for ep in eps:
            if ep.get("air_date"):
                first_ep = ep
                break
                
        if not first_ep:
            return None, None
            
        return first_ep.get("air_date"), season_num
    
    except Exception as e:
        log.error(f"Error getting latest air date: {e}")
        return None, None

# ---------------------------------------------------------------------------
# PERF: cached network reads for the search panel
#
# A single search used to be re-run up to three times for one user action
# (typing, clicking a result — which rewrites the search box — and any theme
# toggle), and every run re-fetched the TMDB search, one TMDB detail call per
# result, a season list for single-season shows, and a Rotten Tomatoes page
# per result. These helpers cache those reads for CACHE_TTL_SECONDS (5 min by
# default). Only definitive answers are cached: a non-OK response is returned
# exactly as before but retried next time, and an exception propagates as it
# always did.
# ---------------------------------------------------------------------------
class _NotCacheable(Exception):
    def __init__(self, result):
        super().__init__("not cacheable")
        self.result = result


def _uncached_on_transient(cached_fn):
    """Call ``cached_fn``; unwrap a transient result it refused to cache."""
    def call(*args):
        try:
            return cached_fn(*args)
        except _NotCacheable as transient:
            return transient.result
    return call


@cache.ttl_cache()  # list of result dicts (copied on every read)
def _tmdb_search_results_cached(kind, query):
    params = {"api_key": config.TMDB_API_KEY, "query": query}
    resp = http.get(f"{config.TMDB_API_BASE}/search/{kind}", params=params, timeout=6)
    if not resp.ok:
        raise _NotCacheable(None)
    return resp.json().get("results", [])


#: ``None`` when TMDB answered non-OK (the callers' old ``if not r.ok`` path).
_tmdb_search_results = _uncached_on_transient(_tmdb_search_results_cached)


# ---------------------------------------------------------------------------
# 🔍 Search as you type. TMDB's search matches whole words only ("naru" finds
# no Naruto), so half-typed titles also go to the local IMDb title index
# (api/title_index.py), and its hits become TMDB entries through /find.
# ---------------------------------------------------------------------------
@cache.ttl_cache(ttl=7 * 86400)  # an IMDb id's TMDB entry barely changes
def _tmdb_find_cached(imdb_id, kind):
    params = {"api_key": config.TMDB_API_KEY, "external_source": "imdb_id"}
    resp = http.get(f"{config.TMDB_API_BASE}/find/{imdb_id}", params=params, timeout=6)
    if not resp.ok:
        raise _NotCacheable(None)
    hits = resp.json().get(f"{kind}_results") or []
    return hits[0] if hits else None


_tmdb_find = _uncached_on_transient(_tmdb_find_cached)

_ARTICLE = re.compile(r"^(the|a|an) ")
MIN_QUERY = 3  # letters typed before the search starts


def _match_key(text) -> str:
    """Folded title without a leading article: 'The Office' → 'office'."""
    from ..api import title_index
    return _ARTICLE.sub("", title_index.fold(text))


def _match_tier(query, item) -> int:
    """0 = named exactly what was typed, 1 = name starts with it, 2 = other."""
    q = _match_key(query)
    names = [_match_key(item.get(k) or "") for k in ("name", "original_name", "title", "original_title")]
    names = [n for n in names if n]
    if any(n == q for n in names):
        return 0
    return 1 if any(n.startswith(q) for n in names) else 2


def _search_candidates(kind, query, limit):
    """TMDB results for ``query`` merged with the title index's prefix hits.

    Titles named exactly what was typed come first, then titles starting
    with it, then the rest; the most-voted first within each. ``None``
    when TMDB answered non-OK and the index found nothing either."""
    from ..api import title_index

    hits = title_index.search(query, kind=kind, limit=limit)
    with ThreadPoolExecutor(max_workers=max(2, len(hits) + 1)) as exe:
        tmdb_future = exe.submit(_tmdb_search_results, kind, query)
        find_futures = [exe.submit(_tmdb_find, h["imdb_id"], kind) for h in hits]
        found = []
        for fut in find_futures:
            try:
                found.append(fut.result())
            except Exception as exc:
                log.debug("TMDB /find failed: %s", exc)
                found.append(None)
        tmdb = tmdb_future.result()
    found = [f for f in found if isinstance(f, dict) and f.get("id")]
    if tmdb is None and not found:
        return None

    def key(source_rank, item):
        try:
            votes = -int(item.get("vote_count") or 0)
        except (TypeError, ValueError):
            votes = 0
        # exact name, then starts-with, then the rest; best-known first in each
        return (_match_tier(query, item), votes, source_rank)

    ranked = [(key((i, 0), it), it) for i, it in enumerate(tmdb or [])]
    ranked += [(key((i, 1), it), it) for i, it in enumerate(found)]
    ranked.sort(key=lambda pair: pair[0])
    seen, merged = set(), []
    for _, item in ranked:
        if item["id"] in seen:
            continue
        seen.add(item["id"])
        merged.append(item)
    return merged


def _get_show_seasons_uncached(show_id):
    """The TV branch's per-result detail fetch, unchanged; raises
    _NotCacheable when the season-1 split check couldn't be completed."""
    r = http.get(
        f"{config.TMDB_API_BASE}/tv/{show_id}",
        params={"api_key": config.TMDB_API_KEY},
        timeout=6
    )
    r.raise_for_status()
    data = r.json()
    seasons = data.get("seasons", [])

    # keep only numbered seasons with an air_date
    valid = [s for s in seasons if s.get("season_number", 0) > 0 and s.get("air_date")]
    valid.sort(key=lambda s: s["season_number"])

    virtual_info = None
    complete = True

    # --- SMART SPLIT CHECK ---
    if len(valid) == 1:
        ep_r = http.get(
            f"{config.TMDB_API_BASE}/tv/{show_id}/season/1",
            params={"api_key": config.TMDB_API_KEY},
            timeout=6
        )
        if ep_r.ok:
            episodes = ep_r.json().get("episodes", [])
            mapped_eps = [{"Air Date": ep.get("air_date")} for ep in episodes]
            inferred = infer_season_numbers(mapped_eps, total_tmdb_seasons=1)

            if inferred:
                max_v = max(e["Inferred Season"] for e in inferred)
                if max_v > 1:
                    last_v_start = [e for e in inferred if e["Inferred Season"] == max_v][0]
                    virtual_info = {
                        "num": max_v,
                        "date": last_v_start.get("Air Date", "Unknown")
                    }
        else:
            complete = False

    bundle = {"seasons": valid, "virtual_info": virtual_info}
    if not complete:
        raise _NotCacheable(bundle)
    return bundle


@cache.ttl_cache()  # dict of lists (copied on every read)
def _get_show_seasons_cached(show_id):
    return _get_show_seasons_uncached(show_id)


def get_show_seasons(show_id):
    """Seasons list + split-season info for one TV result (cached)."""
    try:
        return _uncached_on_transient(_get_show_seasons_cached)(show_id)
    except Exception as e:
        log.error(f"❌ Error fetching seasons for ID {show_id}: {e}")
        return {"seasons": [], "virtual_info": None}


def _clean_title(name: str) -> str:
    """Strip a trailing year — what a result click puts in the search box."""
    return re.sub(r'\s+\d{4}$', '', name)


_MSG_STYLES = {
    "error": {'backgroundColor': '#ffebee', 'color': '#b71c1c', 'display': 'block'},
    "info": {'backgroundColor': '#e3f2fd', 'color': '#0d47a1', 'display': 'block'},
}


_SEASON_SUFFIX = re.compile(
    r"\s*(?:NEW!|\(\d{4}\)|:?\s*(?:\d+(?:st|nd|rd|th)\s+Season|Season\s+\d+|Part\s+\d+|"
    r"(?:Final|Second|Third)\s+Season|Cour\s+\d+))\s*$", re.IGNORECASE)


def _anime_search_query(title: str) -> str:
    """A MAL title as TMDB would list it: TMDB keeps one show with seasons,
    MAL one entry per season ("Dandadan 3rd Season" -> "Dandadan")."""
    prev = None
    while prev != title:
        prev, title = title, _SEASON_SUFFIX.sub("", title).strip()
    return title


def _resolve_anime_tmdb_id(title: str) -> tuple[int | None, str]:
    """TMDB TV id and name for a MyAnimeList title (MAL cards carry no id)."""
    query = _anime_search_query(title)
    data = http.get_json(f"{config.TMDB_API_BASE}/search/tv",
                         params={"api_key": config.TMDB_API_KEY, "query": query})
    results = (data or {}).get("results") or []
    animated = [r for r in results if 16 in (r.get("genre_ids") or [])]
    best = (animated or results or [None])[0]
    if not best:
        return None, query
    return best.get("id"), best.get("name") or query


def _home_entry(raw_id: str, title: str) -> tuple[str, str, dict | None]:
    """📀 Home Releases ➕: ``<tmdb id>@<YYYY-MM-DD>`` — the date the card
    showed (digital or DVD, per the panel's buttons).

    Saved as "<title> (Home Release)", a movie row of its own, so it sits
    beside the cinema-release row instead of being refused as a duplicate of it.
    """
    from ..api.home_releases import home_release_entry_name

    tmdb_part, _, date_part = raw_id.partition("@")
    if not tmdb_part.isdigit():
        return "Couldn't read that card.", "error", None
    try:
        when = date.fromisoformat(date_part)
    except ValueError:
        return f"“{title}” has no home-release date on TMDB yet.", "info", None

    name = home_release_entry_name(title)
    try:
        tracked = WatchlistIndex(load_current_data()).find(name)
    except Exception:
        tracked = None
    if tracked is not None:
        return f"“{name}” is already on your calendar.", "info", None
    tmdb_id = int(tmdb_part)
    return "", "", {"show_name": name, "media_type": "movie", "tmdb_id": tmdb_id,
                    "is_anime": False, "raw_release_date": when.isoformat(),
                    "url": f"https://www.themoviedb.org/movie/{tmdb_id}"}


def _steam_entry(raw_id: str, title: str) -> tuple[str, str, dict | None]:
    """🎮 Steam Wishlist ➕: ``<appid>@<YYYY-MM-DD>`` — a game row on Steam's
    exact release day, linked to its store page (so the wishlist sync can
    move it if Steam moves the date)."""
    from ..api.steam_wishlist import STORE_APP_URL
    from ..domain.steam_link import on_calendar

    app_part, _, date_part = raw_id.partition("@")
    if not app_part.isdigit():
        return "Couldn't read that card.", "error", None
    try:
        when = date.fromisoformat(date_part)
    except ValueError:
        return f"“{title}” has no exact release date on Steam yet.", "info", None
    if when < date.today().replace(day=1):
        # Past-month Steam games are cleared from the calendar; don't re-add one.
        return f"“{title}” came out before this month — not added.", "info", None
    try:
        frame = load_current_data()
        records = frame.to_dict("records") if frame is not None and not frame.empty else []
    except Exception:
        records = []
    apps, names = on_calendar(records)
    if int(app_part) in apps or title.strip().lower() in names:
        return f"“{title}” is already on your calendar.", "info", None
    return "", "", {"show_name": title, "media_type": "game", "tmdb_id": None,
                    "is_anime": False, "raw_release_date": when.isoformat(),
                    "url": STORE_APP_URL.format(appid=int(app_part))}


def _entry_from_plus(index) -> tuple[str, str, dict | None]:
    """Turn a ➕ index into the entry the Add flow expects.

    Returns ``(message, style_key, entry)``; ``entry`` is ``None`` when there
    is nothing to add (already on the calendar, or not resolvable), and the
    message says why.
    """
    try:
        kind, raw_id, title = str(index).split("|", 2)
    except ValueError:
        return "Couldn't read that card — add it from Search Media instead.", "error", None
    title = title.strip()

    raw_id = raw_id.strip()
    if kind == "home":
        return _home_entry(raw_id, title)
    if kind == "steam":
        return _steam_entry(raw_id, title)
    mal_url = None
    if kind == "anime":
        # The id slot holds the MAL id (or nothing): it gives the MAL link
        # without the Jikan lookup, which can take ~40 s when Jikan is down.
        if raw_id.isdigit():
            mal_url = f"https://myanimelist.net/anime/{raw_id}"
        # Saved under TMDB's name, as Search Media would; the id then keeps
        # air dates and the ✓ badge tied to the right show.
        tmdb_id, title = _resolve_anime_tmdb_id(title)
    else:
        tmdb_id = int(raw_id) if raw_id.isdigit() else None
    if tmdb_id is None:
        return f"Couldn't find “{title}” on TMDB — add it from Search Media instead.", "error", None

    try:
        tracked = WatchlistIndex(load_current_data()).find(title, tmdb_id)
    except Exception:
        tracked = None
    if tracked is not None:
        return f"“{title}” is already on your calendar.", "info", None

    if kind == "movie":
        from ..domain.schedule import fetch_movie_release_date

        release = fetch_movie_release_date(tmdb_id)
        if not release:
            return f"“{title}” has no release date on TMDB yet — nothing to put on the calendar.", "info", None
        return "", "", {"show_name": title, "media_type": "movie", "tmdb_id": tmdb_id,
                        "is_anime": False, "raw_release_date": release,
                        "url": f"https://www.themoviedb.org/movie/{tmdb_id}"}

    if kind == "anime":
        entry = {"show_name": title, "media_type": "tv", "tmdb_id": tmdb_id, "is_anime": True}
        if mal_url:
            entry["mal_url"] = mal_url
        return "", "", entry

    from ..api.tmdb import is_anime_show

    return "", "", {"show_name": title, "media_type": "tv", "tmdb_id": tmdb_id,
                    "is_anime": is_anime_show(tmdb_id, "tv") is True}


def write_entry(show_name: str, selected_entry: dict) -> tuple[bool, str, bool]:
    """Write one title to the calendar: Add, ➕ and the 📡 radar's 👁 tracker.

    Returns ``(added, message, no_air_dates_yet)``. Moved out of the Add
    callback unchanged, so a background thread can add a title too.
    """
    media_type = selected_entry.get('media_type', 'tv')
    tmdb_id = selected_entry.get('tmdb_id')
    is_anime = selected_entry.get('is_anime', False)
    show_warning = False

    if media_type == "tv":
        start_date, end_date, first_ep_num, last_ep_num = get_show_air_dates_by_id(tmdb_id)
        if not start_date or not end_date:
            show_warning = True
        if isinstance(start_date, datetime):
            start_date = start_date.date()
        if isinstance(end_date, datetime):
            end_date = end_date.date()
        if not is_anime and start_date:
            start_date += timedelta(days=1)
            if end_date:
                end_date += timedelta(days=1)
        if is_anime:
            mal_url = selected_entry.get('mal_url') or func.get_mal_anime_url(show_name)
            final_link = mal_url if mal_url else f"https://myanimelist.net/search/all?q={urllib.parse.quote(show_name)}"
        else:
            final_link = f"https://www.themoviedb.org/tv/{tmdb_id}"
        success, msg = add_show_to_excel(show_name, start_date, end_date, final_link, media_type,
                                         is_anime, tmdb_id=tmdb_id)
    else:
        release_date_str = selected_entry.get("il_release_date") or selected_entry.get("start_date")
        release_date = None
        for fmt in ("%d/%m/%Y (IL)", "%Y-%m-%d", "%d/%m/%Y"):
            try:
                if fmt == "%d/%m/%Y (IL)":
                    release_date = datetime.strptime(release_date_str.split(" (IL)")[0], "%d/%m/%Y")
                else:
                    release_date = datetime.strptime(release_date_str, fmt)
                break
            except (ValueError, AttributeError, TypeError):
                continue
        if not release_date:
            raw_release = selected_entry.get("raw_release_date")
            try:
                release_date = datetime.strptime(raw_release, "%Y-%m-%d") if raw_release else None
            except (ValueError, TypeError):
                release_date = None
        if not release_date:
            return False, "No valid release date available", False
        start_date = end_date = release_date.date()
        streaming_link = selected_entry.get('url') or f"https://www.themoviedb.org/movie/{tmdb_id}"
        success, msg = add_show_to_excel(show_name, start_date, end_date, streaming_link, media_type,
                                         is_anime=False, tmdb_id=tmdb_id)

    if not success:
        return False, msg, False
    state.xlsx = update_excel_with_air_dates(config.DATA_FILE)
    return True, f"{media_type.capitalize()} added successfully!", show_warning


def _result_actions(item: dict) -> list:
    """➕ (and 📊 for shows and movies) beside one Search Media result."""
    name = _clean_title(str(item.get('show_name') or item.get('name') or ''))
    acts = [html.Div("➕", id={'type': 'add-show-button', 'index': f"search|{item['search_index']}|{name}"},
                     n_clicks=0, title="Add to calendar", className='tvc-result-act tvc-result-add')]
    kind = item.get('media_type')
    tmdb_id = item.get('tmdb_id')
    if kind in ('tv', 'movie') and tmdb_id:
        acts.append(html.Div("📊", id={'type': series_graph.SHOW_BUTTON, 'index': f"{kind}|{tmdb_id}|{name}"},
                             n_clicks=0, title="Episode ratings" if kind == 'tv' else "Ratings",
                             className='tvc-result-act tvc-result-rate'))
    return acts


_KIND_ICON = {"tv": "📺", "movie": "🎬", "anime": "🍥", "steam": "🎮"}


def _link_result(query) -> list:
    """The card for a pasted link. Its ➕ is clicked automatically (the
    ``tvc-autoadd`` class, see ui/calendar_extras.py), so the title goes
    through the normal ➕ path: duplicate check, dates, anime handling."""
    message, index = media_links.plus_index(query)
    if index is None:
        return [html.Div(f"🔗 {message}", className="tvc-link-note tvc-link-note--error")]
    kind, raw_id, title = index.split("|", 2)
    acts = [html.Div("➕", id={'type': 'add-show-button', 'index': index}, n_clicks=0,
                     title="Add to calendar", className='tvc-result-act tvc-result-add tvc-autoadd')]
    if kind in ("tv", "movie") and raw_id.isdigit():
        acts.append(html.Div("📊", id={'type': series_graph.SHOW_BUTTON, 'index': f"{kind}|{raw_id}|{title}"},
                             n_clicks=0, title="Ratings", className='tvc-result-act tvc-result-rate'))
    body = html.Div([
        html.Div(f"{_KIND_ICON.get(kind, '🔗')} {title}", style={'fontWeight': '700', 'fontSize': '15px'}),
        html.Div("🔗 From your link: adding it to the calendar…", className="tvc-link-note"),
    ], className='tvc-result-body', style={
        'padding': '10px 8px', 'marginBottom': '6px', 'borderRadius': '4px',
        'border': f'1px solid {tokens.BORDER}', 'backgroundColor': tokens.SURFACE, 'minHeight': '64px'})
    return [html.Div([body, *acts], className='tvc-result')]


def _search_entry(index, search_data) -> tuple[str, str, dict | None]:
    """The search result behind a Search Media ➕ (``search|<position>|<title>``).

    The position is checked against the title, since a new search can have
    replaced the list since the cards were drawn.
    """
    try:
        _kind, raw_pos, title = str(index).split("|", 2)
        pos = int(raw_pos)
    except (TypeError, ValueError):
        return "Couldn't read that result — search again.", "error", None
    data = search_data if isinstance(search_data, list) else []
    def same(entry):
        return _clean_title(str(entry.get('show_name') or entry.get('name') or '')) == title
    entry = data[pos] if 0 <= pos < len(data) and same(data[pos]) else next(
        (e for e in data if isinstance(e, dict) and same(e)), None)
    if entry is None:
        return "That result is gone — search again.", "error", None
    try:
        tracked = WatchlistIndex(load_current_data()).find(entry.get('name') or title, entry.get('tmdb_id'))
    except Exception:
        tracked = None
    if tracked is not None:
        return f"“{title}” is already on your calendar.", "info", None
    picked = {k: entry.get(k) for k in _ENTRY_KEYS if k in entry}
    picked['show_name'] = title
    return "", "", picked


#: The keys of a search result the Add flow actually reads. The selected
#: entry is remembered with only these (no rendered label/icon components).
_ENTRY_KEYS = (
    'name', 'show_name', 'media_type', 'tmdb_id', 'is_anime', 'url',
    'start_date', 'il_release_date', 'raw_release_date',
)


def process_common_fields(item, name, media_type, poster_url, tmdb_url, scores=None):
    """``scores`` (optional) is a prefetched ``("ok", result)`` or
    ``("err", exception)`` from :func:`_prefetch_rt_scores`; without it the
    lookup runs inline exactly as before."""
    if scores is None:
        critics_score, audience_score, rt_url = func.get_rotten_tomato_scores(name)
    elif scores[0] == "err":
        raise scores[1]
    else:
        critics_score, audience_score, rt_url = scores[1]
    tomatometer_icon = func.get_tomatometer_icon(critics_score) if critics_score else None
    popcornmeter_icon = func.get_popcornmeter_icon(audience_score) if audience_score else None
    rt_icons = []
    if rt_url and tomatometer_icon:
        rt_icons.append(html.A(
            html.Img(src=tomatometer_icon, style={'height': '22px', 'marginRight': '5px'}, title=f"Tomatometer: {critics_score}%"),
            href=rt_url, target='_blank'))
    if rt_url and popcornmeter_icon:
        rt_icons.append(html.A(
            html.Img(src=popcornmeter_icon, style={'height': '22px', 'marginRight': '5px'}, title=f"Audience Score: {audience_score}%"),
            href=rt_url, target='_blank'))
    score_labels = []
    if critics_score not in [None, "N/A"]:
        score_labels.append(html.Span(f"{critics_score}%", style={'fontSize': '12px','fontWeight': 'bold', 'color': '#aaa'}))
    if audience_score not in [None, "N/A"]:
        score_labels.append(html.Span(f"{audience_score}%", style={'fontSize': '12px','fontWeight': 'bold', 'color': '#aaa'}))
    icons = [html.A(html.Img(src=config.TMDB, style={'height': '22px', 'width': '22px'}), href=tmdb_url, target='_blank')]
    icons.append(html.Div([
        html.Div(rt_icons, style={'display': 'flex', 'gap': '6px'}),
        html.Div(score_labels, style={'display': 'flex', 'gap': '8px', 'marginTop': '2px'})
    ]))
    return rt_url, critics_score, audience_score, icons


def _tmdb_icon(tmdb_url):
    return html.A(html.Img(src=config.TMDB, style={'height': '22px', 'width': '22px'}), href=tmdb_url, target='_blank')


def _rt_block(name):
    """The Rotten Tomatoes icons + scores for one result (blank when RT has
    nothing or can't be reached). Runs after the results are on screen."""
    try:
        critics_score, audience_score, rt_url = func.get_rotten_tomato_scores(name)
    except Exception as exc:
        log.debug("RT lookup for %r failed: %s", name, exc)
        return None
    rt_icons = []
    if rt_url and critics_score:
        rt_icons.append(html.A(html.Img(src=func.get_tomatometer_icon(critics_score),
                                        style={'height': '22px', 'marginRight': '5px'},
                                        title=f"Tomatometer: {critics_score}%"), href=rt_url, target='_blank'))
    if rt_url and audience_score:
        rt_icons.append(html.A(html.Img(src=func.get_popcornmeter_icon(audience_score),
                                        style={'height': '22px', 'marginRight': '5px'},
                                        title=f"Audience Score: {audience_score}%"), href=rt_url, target='_blank'))
    labels = [html.Span(f"{s}%", style={'fontSize': '12px', 'fontWeight': 'bold', 'color': '#aaa'})
              for s in (critics_score, audience_score) if s not in (None, "N/A")]
    if not rt_icons and not labels:
        return None
    return [html.Div(rt_icons, style={'display': 'flex', 'gap': '6px'}),
            html.Div(labels, style={'display': 'flex', 'gap': '8px', 'marginTop': '2px'})]


def _rt_lookup_outcome(name):
    """Run one RT lookup, capturing an exception instead of raising it, so
    the result loop can re-raise it at the same point the inline call used to
    (which skips just that result, as before)."""
    try:
        return ("ok", func.get_rotten_tomato_scores(name))
    except Exception as exc:  # re-raised per item in the result loop
        return ("err", exc)


def fetch_and_format_tv(query, font_color, show_anime_only):
    """Search TMDB and fetch Season-1 + latest-season premiere dates in parallel, with Split-Season detection."""
    # 1) TMDB's word search + the local title index's prefix hits
    results = _search_candidates("tv", query, config.NUMBER_OF_RESULTS_IN_LIST)
    if results is None:
        return []
    results = results[:config.NUMBER_OF_RESULTS_IN_LIST]

    # 2) The per-result "Smart Split" season worker is the module-level
    #    get_show_seasons (cached; identical logic and error handling).
    #    Rotten Tomatoes scores are no longer fetched here: they fill in once
    #    the results are on screen (see fill_rt_scores in register()).

    # 3) Phase 1: fetch all seasons lists + split checks in parallel
    show_seasons_data = {}
    with ThreadPoolExecutor(max_workers=config.NUMBER_OF_THREADS) as exe:
        futures = {exe.submit(get_show_seasons, show["id"]): show for show in results}
        for fut in as_completed(futures):
            show = futures[fut]
            show_seasons_data[show["id"]] = fut.result()

    # 4) Build your formatted list
    formatted = []
    for idx, item in enumerate(results):
        try:
            sid = item["id"]
            data_bundle = show_seasons_data.get(sid, {"seasons": [], "virtual_info": None})
            seasons = data_bundle["seasons"]
            v_info = data_bundle["virtual_info"]

            # apply anime filter if requested
            genre_ids = item.get("genre_ids", [])
            orig_lang  = item.get("original_language", "")
            
            # ALLOW JA, KO, ZH for Anime classification
            is_anime   = (16 in genre_ids and orig_lang in ["ja", "ko", "zh"])
            if show_anime_only and not is_anime:
                continue

            # derive first & latest season numbers & dates
            if seasons:
                first = seasons[0]
                last  = seasons[-1]
                first_date = datetime.strptime(first["air_date"], "%Y-%m-%d").strftime("%d/%m/%Y")
                first_num  = first["season_number"]
                
                if v_info:
                    latest_num = v_info["num"]
                    try:
                        latest_date = datetime.strptime(v_info["date"], "%Y-%m-%d").strftime("%d/%m/%Y")
                    except:
                        latest_date = datetime.strptime(last["air_date"], "%Y-%m-%d").strftime("%d/%m/%Y")
                else:
                    latest_num  = last["season_number"]
                    latest_date = datetime.strptime(last["air_date"], "%Y-%m-%d").strftime("%d/%m/%Y")
            else:
                first_date = latest_date = "Unknown"
                first_num = latest_num = 1

            # build poster & URLs
            poster_path = item.get("poster_path")
            poster_url  = f"https://image.tmdb.org/t/p/w154{poster_path}" if poster_path else None
            tmdb_url    = f"https://www.themoviedb.org/tv/{sid}"

            icons = [_tmdb_icon(tmdb_url)]

            # compose the Dash label
            label = html.Div([
                html.Div([
                    html.Img(
                        src=poster_url or 'https://via.placeholder.com/154x231?text=No+Poster',
                        style={'height':'80px','marginRight':'10px','borderRadius':'4px'}
                    ),
                    html.Div([
                        html.Div(item["name"], style={'fontWeight':'bold','color':font_color}),
                        html.Div([
                            html.Span(f"{first_date} :", style={'fontSize':'12px','color':'#00A2E8','fontWeight':'bold'}),
                            html.Span(f" Season {first_num}", style={'fontSize':'12px','color':'#8e44ad','fontWeight':'bold'}),
                            html.Br(),
                            html.Span(f"{latest_date} :", style={'fontSize':'12px','color':'#00A2E8','fontWeight':'bold'}),
                            html.Span(f" Season {latest_num}{'' if v_info else ''}", 
                                     style={'fontSize':'12px','color':'#8e44ad','fontWeight':'bold'}),
                        ], style={'lineHeight':'1.0'}),
                        html.Div([html.Span(g, style={
                            'backgroundColor': config.GENRE_COLORS[i%len(config.GENRE_COLORS)],
                            'color':'white','padding':'2px 6px','borderRadius':'8px','fontSize':'11px',
                            'marginRight':'5px','marginBottom':'3px','display':'inline-block'
                        }) for i,g in enumerate([config.GENRE_MAPPING.get(gid,str(gid)) for gid in genre_ids])])
                    ])
                ], style={'display':'flex'})
            ])

            formatted.append({
                'name':         item["name"],
                'label':        label,
                'url':          tmdb_url,
                'rt_url':       None,
                'rt_exists':    False,
                'rt_name':      item["name"],
                'start_date':   first_date,
                'tmdb_id':      sid,
                'show_name':    item["name"],
                'media_type':   'tv',
                'is_anime':     is_anime,
                'orig_lang':    orig_lang, # Track language for sorting
                'match_tier':   _match_tier(query, item),
                'icons':        icons,
                'first_season': first_num,
                'latest_season':latest_num,
                'poster_url':   poster_url,
                'search_index': idx
            })

        except Exception as e:
            log.error(f"⚠️ Error processing TV item {item.get('name')}: {e}")

    # --- CUSTOM SORTING: best title match first; among equally good matches
    # anime goes first (Japanese > Korean > Chinese), then the search's order.
    # (Language used to outrank the match itself, so typing "breaking b"
    # listed Korean dramas above Breaking Bad.)
    def lang_priority(item):
        if not item.get('is_anime'):
            return 4
        lang = item.get('orig_lang', '')
        if lang == 'ja': return 1
        if lang == 'ko': return 2
        if lang == 'zh': return 3
        return 4

    formatted.sort(key=lambda x: (x.get('match_tier', 2), lang_priority(x), x['search_index']))

    return formatted

def fetch_and_format_games(query, font_color):
    """Search IGDB (Twitch) by title and format like the TV/movie branches
    above, so game hits render inline with the rest of the results list.

    Uses the same Twitch credentials as the 🕹️ release browser
    (``api/igdb.py``), but hits ``/games`` with a name search instead of
    ``/release_dates`` with a date range.
    """
    from ..api.igdb import search_games

    try:
        results = search_games(query, limit=config.NUMBER_OF_RESULTS_IN_LIST)
    except Exception as e:
        log.error(f"⚠️ Error searching IGDB games for '{query}': {e}")
        return []

    # ⏱ How long to beat, for every hit at once (one IGDB request, then cached).
    from ..sync import time_to_beat
    from ..ui import game_rating
    # Short budget: the search runs as you type; slower lookups finish in the
    # background and show on the next search.
    time_to_beat.ensure(igdb=[r.get('igdb_id') for r in results if r.get('igdb_id')], budget=2)

    formatted = []
    for idx, item in enumerate(results):
        try:
            poster_url = item['cover_url'] or None
            igdb_url = item['url'] or f"https://www.igdb.com/search?q={quote_plus(item['name'])}"
            ttb = (game_rating.ttb_badge(time_to_beat.get(igdb=item['igdb_id']), full=True)
                   if item.get('igdb_id') else None)

            genre_display = [html.Span(g, style={
                'backgroundColor': config.GENRE_COLORS[i % len(config.GENRE_COLORS)],
                'color': 'white', 'padding': '2px 6px', 'borderRadius': '8px',
                'fontSize': '11px', 'marginRight': '5px', 'marginBottom': '3px',
                'display': 'inline-block'
            }) for i, g in enumerate(item['genres'])]

            label = html.Div([
                html.Div([
                    html.Img(
                        src=poster_url or 'https://via.placeholder.com/154x231?text=No+Poster',
                        style={'height': '80px', 'width': 'auto', 'marginRight': '10px', 'borderRadius': '4px'}
                    ),
                    html.Div([
                        html.Div(item['name'], style={'fontWeight': 'bold', 'color': font_color}),
                        html.Div(f"Release: {item['release_human']}", style={'fontSize': '12px', 'color': '#00A2E8', 'marginTop': '4px'}),
                        html.Div(item['platforms'], style={'fontSize': '11px', 'color': '#888', 'marginTop': '2px'}),
                        html.Div(ttb, style={'marginTop': '3px'}) if ttb is not None else None,
                        html.Div(genre_display, style={'marginTop': '4px'})
                    ])
                ], style={'display': 'flex'})
            ])

            icons = [html.A(
                html.Div("🎮", style={'fontSize': '18px'}),
                href=igdb_url, target='_blank', title="View on IGDB"
            )]

            formatted.append({
                'name': item['name'],
                'label': label,
                'url': igdb_url,
                'rt_url': None,
                'rt_exists': False,
                'start_date': item['release_human'],
                'tmdb_id': None,
                'igdb_id': item.get('igdb_id'),
                'show_name': item['name'],
                'media_type': 'game',
                'is_anime': False,
                'icons': icons,
                'poster_url': poster_url,
                'search_index': idx
            })

        except Exception as e:
            log.error(f"⚠️ Error processing game item: {e}")

    return formatted

def fetch_and_format_movies_unused_shadowed(query, font_color, show_anime_only):
    params = {"api_key": config.TMDB_API_KEY, "query": query}
    r = http.get(f"{config.TMDB_API_BASE}/search/movie", params=params, timeout=6)
    if not r.ok:
        return []
    results = r.json().get("results", [])[:8]

    def process_item(idx, item):
        try:
            title = item.get('title')
            release_raw = item.get('release_date')
            genre_ids = item.get('genre_ids', [])
            original_language = item.get('original_language', "")
            
            # ALLOW JA, KO, ZH for Anime classification
            is_anime_movie = (16 in genre_ids) and (original_language in ["ja", "ko", "zh"])
            if show_anime_only and not is_anime_movie:
                return None

            tmdb_id = item.get('id')
            release_date = datetime.strptime(release_raw, "%Y-%m-%d").strftime("%d/%m/%Y") if release_raw else "Unknown"
            poster_path = item.get('poster_path')
            poster_url = f"https://image.tmdb.org/t/p/w154{poster_path}" if poster_path else None
            tmdb_url = f"https://www.themoviedb.org/movie/{tmdb_id}"

            genre_display = []
            for i, gid in enumerate(genre_ids):
                name = config.GENRE_MAPPING.get(gid, str(gid))
                if gid == 16:
                    name = "Anime" if is_anime_movie else "Animation"
                    color = "#2e7d32" if is_anime_movie else "#e53935"
                else:
                    color = config.GENRE_COLORS[i % len(config.GENRE_COLORS)]
                genre_display.append(html.Span(name, style={
                    'backgroundColor': color,
                    'color': 'white',
                    'padding': '2px 6px',
                    'borderRadius': '8px',
                    'fontSize': '11px',
                    'marginRight': '5px',
                    'marginBottom': '3px',
                    'display': 'inline-block'
                }))

            rt_url, critics_score, audience_score, icons = process_common_fields(item, title, 'movie', poster_url, tmdb_url)

            return {
                'name': title,
                'label': html.Div([
                    html.Div([
                        html.Img(
                            src=poster_url or 'https://via.placeholder.com/154x231?text=No+Poster',
                            style={'height': '80px', 'width': 'auto', 'marginRight': '10px', 'borderRadius': '4px'}
                        ),
                        html.Div([
                            html.Div(title, style={'fontWeight': 'bold', 'color': font_color}),
                            html.Div(f"Release: {release_date}", style={'fontSize': '12px', 'color': '#00A2E8', 'marginTop': '4px'}),
                            html.Div(genre_display, style={'marginTop': '4px'})
                        ])
                    ], style={'display': 'flex'})
                ]),
                'url': tmdb_url,
                'rt_url': rt_url,
                'rt_exists': bool(rt_url),
                'start_date': release_date,
                'tmdb_id': tmdb_id,
                'show_name': title,
                'media_type': 'movie',
                'is_anime': is_anime_movie,
                'orig_lang': original_language, # Track language for sorting
                'icons': icons,
                'poster_url': poster_url,
                'search_index': idx
            }

        except Exception as e:
            log.error(f"⚠️ Error processing movie item: {e}")
            return None

    formatted = []
    with ThreadPoolExecutor(max_workers=config.NUMBER_OF_THREADS) as executor:
        futures = [executor.submit(process_item, idx, item) for idx, item in enumerate(results)]
        for f in as_completed(futures):
            result = f.result()
            if result:
                formatted.append(result)

    # --- CUSTOM SORTING: Japanese > Korean > Chinese > Original TMDB Rank ---
    def lang_priority(item):
        lang = item.get('orig_lang', '')
        if lang == 'ja': return 1
        if lang == 'ko': return 2
        if lang == 'zh': return 3
        return 4

    formatted.sort(key=lambda x: (lang_priority(x), x['search_index']))

    return formatted

def fetch_and_format_movies(query, font_color, show_anime_only):
    results = _search_candidates("movie", query, 8)  # None == TMDB not OK, no index hits
    if results is None:
        return []
    results = results[:8]

    def process_item(idx, item):
        try:
            title = item.get('title')
            release_raw = item.get('release_date')
            genre_ids = item.get('genre_ids', [])
            original_language = item.get('original_language', "")
            is_anime_movie = (16 in genre_ids) and (original_language == "ja")
            if show_anime_only and not is_anime_movie:
                return None

            tmdb_id = item.get('id')
            release_date = datetime.strptime(release_raw, "%Y-%m-%d").strftime("%d/%m/%Y") if release_raw else "Unknown"
            poster_path = item.get('poster_path')
            poster_url = f"https://image.tmdb.org/t/p/w154{poster_path}" if poster_path else None
            tmdb_url = f"https://www.themoviedb.org/movie/{tmdb_id}"

            genre_display = []
            for i, gid in enumerate(genre_ids):
                name = config.GENRE_MAPPING.get(gid, str(gid))
                if gid == 16:
                    name = "Anime" if is_anime_movie else "Animation"
                    color = "#2e7d32" if is_anime_movie else "#e53935"
                else:
                    color = config.GENRE_COLORS[i % len(config.GENRE_COLORS)]
                genre_display.append(html.Span(name, style={
                    'backgroundColor': color,
                    'color': 'white',
                    'padding': '2px 6px',
                    'borderRadius': '8px',
                    'fontSize': '11px',
                    'marginRight': '5px',
                    'marginBottom': '3px',
                    'display': 'inline-block'
                }))

            icons = [_tmdb_icon(tmdb_url)]  # 🍅 fills in later (fill_rt_scores)

            return {
                'name': title,
                'label': html.Div([
                    html.Div([
                        html.Img(
                            src=poster_url or 'https://via.placeholder.com/154x231?text=No+Poster',
                            style={'height': '80px', 'width': 'auto', 'marginRight': '10px', 'borderRadius': '4px'}
                        ),
                        html.Div([
                            html.Div(title, style={'fontWeight': 'bold', 'color': font_color}),
                            html.Div(f"Release: {release_date}", style={'fontSize': '12px', 'color': '#00A2E8', 'marginTop': '4px'}),
                            html.Div(genre_display, style={'marginTop': '4px'})
                        ])
                    ], style={'display': 'flex'})
                ]),
                'url': tmdb_url,
                'rt_url': None,
                'rt_exists': False,
                'rt_name': title,
                'start_date': release_date,
                'tmdb_id': tmdb_id,
                'show_name': title,
                'media_type': 'movie',
                'is_anime': is_anime_movie,
                'icons': icons,
                'poster_url': poster_url,
                'search_index': idx
            }

        except Exception as e:
            log.error(f"⚠️ Error processing movie item: {e}")
            return None

    # No network per result any more (🍅 fills in afterwards), so this runs in
    # order and keeps the best matches on top.
    return [r for r in (process_item(idx, item) for idx, item in enumerate(results)) if r]



def register(app: Dash) -> None:
    """Attach this module's callbacks to ``app``."""
    # PERF: this used to also take Input({'type': 'result-name', ...}) — a
    # result click. That re-ran the whole search with the SAME query, while
    # the click handler below was simultaneously rewriting 'search-input',
    # which re-runs it again with the selected title. The first run's output
    # was always replaced by the second, so it was pure cost. The second run
    # (results narrowed to the clicked title) is kept, unchanged.
    @app.callback(
        Output('search-results', 'children'),
        Output('search-data-store', 'data'),
        Output('search-rt-store', 'data'),
        Input('search-input', 'value'),
        Input('media-type-filter', 'value'),
        State('theme-toggle', 'value'),  # State: markup is theme-adaptive (CSS variables)
    )
    def update_search_results(query, media_types, theme_value):
        children, results = _search_results(query, media_types, theme_value)
        # {position: title} for the 🍅 scores that fill in afterwards.
        rt = {str(r['search_index']): r['rt_name'] for r in results if r.get('rt_name')}
        return children, results, rt

    @app.callback(
        Output({'type': 'result-rt', 'index': ALL}, 'children'),
        Input('search-rt-store', 'data'),
        prevent_initial_call=True,
    )
    def fill_rt_scores(titles):
        """🍅 Rotten Tomatoes scores for the results on screen, all at once
        (cached 6 h), after the results themselves have shown."""
        slots = ctx.outputs_list or []
        if not slots:
            raise PreventUpdate
        titles = titles or {}
        names = [titles.get(str(slot['id']['index'])) for slot in slots]
        wanted = list(dict.fromkeys(n for n in names if n))
        blocks = {}
        if wanted:
            with ThreadPoolExecutor(max_workers=min(len(wanted), max(1, config.NUMBER_OF_THREADS))) as exe:
                for name, block in zip(wanted, exe.map(_rt_block, wanted)):
                    blocks[name] = block
        return [blocks.get(n) if n else None for n in names]

    def _search_results(query, media_types, theme_value):
        # A pasted TMDB / IMDb / Steam / MAL link: one card, added at once.
        if media_links.is_link(query):
            return _link_result(query), []
        query = (query or "").strip()
        media_types = media_types or []
        # --- guard clauses & styling unchanged ---
        if len(query) < MIN_QUERY or not set(media_types) & {"tv", "movie", "anime", "game"}:
            return [], []

        is_dark    = 'dark' in theme_value
        font_color = tokens.TEXT

        # 1) Which boxes are ticked?
        want_tv    = 'tv'    in media_types
        want_movie = 'movie' in media_types
        want_anime = 'anime' in media_types
        want_game  = 'game'  in media_types

        cap = config.NUMBER_OF_RESULTS_IN_LIST
        anime_only = want_anime and not (want_tv or want_movie)

        # 2-4) TV, movies (incl. the “anime only” special) and games — the
        # games branch is IGDB (Twitch) name search, same credentials as the
        # 🕹️ release browser. The three run at the same time.
        with ThreadPoolExecutor(max_workers=3) as exe:
            tv_future = (exe.submit(fetch_and_format_tv, query, font_color, show_anime_only=want_anime or anime_only)
                         if want_tv or anime_only else None)
            movie_future = (exe.submit(fetch_and_format_movies, query, font_color, show_anime_only=want_anime or anime_only)
                            if want_movie or anime_only else None)
            game_future = exe.submit(fetch_and_format_games, query, font_color) if want_game else None
            tv_results = tv_future.result()[:cap] if tv_future else []
            movie_results = movie_future.result()[:cap] if movie_future else []
            game_results = game_future.result()[:cap] if game_future else []

        # 🟢 FILTER OUT ANIME if anime not checked
        if want_tv and not want_anime:
            tv_results = [item for item in tv_results if not item.get("is_anime")]

        # 5) Stitch together and render
        search_results = tv_results + movie_results + game_results

        # Mark anything already in the workbook, so it's obvious at a glance
        # what would be a new addition and what you've added before.
        try:
            watchlist = WatchlistIndex(load_current_data())
        except Exception as e:
            log.warning(f"Couldn't check the watchlist for search results: {e}")
            watchlist = WatchlistIndex(None)

        # assign a stable index for callbacks
        for idx, item in enumerate(search_results):
            item['search_index'] = idx

        children = [
            # The card (click = select it, as before) with ➕ (add to the
            # calendar) and 📊 (episode ratings) beside it, outside the card so
            # their clicks don't also select it.
            html.Div(className='tvc-result', children=[html.Div(
                id={ 'type': 'result-name', 'index': item['search_index'] },
                className='tvc-result-body',
                n_clicks=0,
                style={
                    'display': 'flex',
                    'alignItems': 'center',
                    'padding': '8px',
                    'marginBottom': '6px',
                    'border': f'1px solid {tokens.BORDER}',
                    'borderRadius': '4px',
                    'cursor': 'pointer',
                    'backgroundColor': tokens.SURFACE
                },
                children=[
                    # 1) Label area grows to fill space
                    html.Div(
                        item['label'],
                        style={'flex': '1 1 auto'}
                    ),
                    # 1b) Already-in-the-workbook marker
                    badges.tracked_badge(
                        watchlist.find(item.get('name', ''), item.get('tmdb_id'))
                    ),
                    # 2) Icons area baseline-aligned, pushed right; 🍅 scores
                    #    land in the result-rt slot a moment later.
                    html.Div(
                        children=list(item['icons']) + (
                            [html.Div(id={'type': 'result-rt', 'index': item['search_index']},
                                      className='tvc-result-rt')]
                            if item.get('rt_name') else []),
                        style={
                            'display': 'flex',
                            'alignItems': 'baseline',  # align icon bottoms
                            'marginLeft': 'auto',
                            'gap': '8px'
                        }
                    )
                ]
            )] + _result_actions(item))
            for item in search_results
        ]

        return children, search_results

    @app.callback(
        Output('search-input', 'value'),
        Output('input-source-store', 'data'),
        Output('selected-search-index', 'data'),
        Output('selected-search-entry', 'data'),
        Input({'type': 'result-name', 'index': ALL}, 'n_clicks'),
        State('search-data-store', 'data'),
        State({'type': 'result-name', 'index': ALL}, 'id'),
        prevent_initial_call=True
    )
    def unified_search_input_handler(result_clicks, search_data, result_ids):
        # ➕ on the widget cards no longer comes here (it used to copy the
        # title into the search box); handle_notifications adds it directly.
        ctx = dash.callback_context
        if not ctx.triggered:
            raise exceptions.PreventUpdate

        triggered_prop = ctx.triggered[0]['prop_id'].split('.')[0]
        try:
            id_dict = json.loads(triggered_prop)
        except Exception:
            return dash.no_update, 'user', dash.no_update, dash.no_update

        idx = id_dict.get('index')
        typ = id_dict.get('type')
        input_source = 'selection'

        clean = _clean_title

        # FIX: also remember WHICH entry was clicked, not just its position.
        # Rewriting the search box re-runs the search on the clicked title,
        # which can reorder or shrink the result list — so the old position
        # could point at a different title (or past the end) by the time Add
        # was pressed. handle_notifications prefers this entry when it still
        # matches the search box, and falls back to the index otherwise.
        def entry_at(i):
            entry = search_data[i]
            return {k: entry.get(k) for k in _ENTRY_KEYS if k in entry}

        if typ == 'result-name':
            if isinstance(idx, int) and result_clicks[idx] > 0:
                raw = search_data[idx]['show_name']
                return clean(raw), input_source, idx, entry_at(idx)

        return dash.no_update, 'user', dash.no_update, dash.no_update

    @app.callback(
        Output("notification-output", "children"),
        Output("notification-output", "style"),
        Output("refresh-trigger", "data"),
        Output("notification-hide-interval", "disabled"),
        Output("notification-hide-interval", "n_intervals"),
        Input("add-button", "n_clicks"),
        Input("refresh-updatable-button", "n_clicks"),
        Input("notification-hide-interval", "n_intervals"),
        # ➕ on the Upcoming TV Shows / Upcoming Movies cards: adds straight to
        # the calendar through the same path as the Add button.
        Input({'type': 'add-show-button', 'index': ALL}, 'n_clicks'),
        State("search-input", "value"),
        State("search-data-store", "data"),
        State("selected-search-index", "data"),
        State("selected-search-entry", "data"),
        prevent_initial_call=True
    )
    def handle_notifications(add_clicks, refresh_clicks, interval_trigger, _plus_clicks, show_name,
                             search_data, selected_index, selected_entry_state=None):
        ctx = dash.callback_context
        if not ctx.triggered:
            raise PreventUpdate

        triggered_id = ctx.triggered[0]["prop_id"].split(".")[0]

        # Auto-hide logic
        if triggered_id == "notification-hide-interval":
            return "", {'display': 'none'}, dash.no_update, True, 0

        def return_msg(msg, style, trigger_value):
            return msg, style, trigger_value, False, 0

        def add_entry(show_name, selected_entry, trigger_value):
            """Write one title to the calendar — shared by Add and ➕ (see write_entry)."""
            try:
                added, msg, no_dates = write_entry(show_name, selected_entry)
                if not added:
                    return return_msg(msg, {
                        'backgroundColor': '#ffebee', 'color': '#b71c1c', 'display': 'block'
                    }, dash.no_update)
                if no_dates:
                    return return_msg("⚠️ Show added, but no air dates available yet.", {
                        'backgroundColor': '#fff3cd', 'color': '#856404', 'display': 'block'
                    }, trigger_value)
                return return_msg(msg, {
                    'backgroundColor': '#e8f5e9', 'color': '#2e7d32', 'display': 'block'
                }, trigger_value)
            except Exception as e:
                log.error(f"Critical error adding show: {str(e)}")
                return return_msg(f"Error: {str(e)}", {
                    'backgroundColor': '#ffebee', 'color': '#b71c1c', 'display': 'block'
                }, dash.no_update)

        if isinstance(dash.ctx.triggered_id, dict):
            # A ➕ fires here also when cards are (re)rendered — then several
            # ids arrive at once with no clicks. A real click is exactly one
            # button with n_clicks > 0.
            if len(ctx.triggered) != 1 or not (ctx.triggered[0].get("value") or 0) > 0:
                raise PreventUpdate
            plus = str(dash.ctx.triggered_id.get("index") or "")
            if plus.startswith("radar|"):
                # 📡 Radar poster: ➕ when it has a date, else 👁 track it until it does.
                from ..domain import anime_track
                try:
                    _kind, raw_id, title = plus.split("|", 2)
                    for tail in ("|spot", "|strip"):       # same title, another button on the page
                        title = title[:-len(tail)] if title.endswith(tail) else title
                    msg, kind, entry, redraw = anime_track.plus(int(raw_id), title)
                except (ValueError, TypeError):
                    raise PreventUpdate
                stamp = int(time.time() * 1000)
                if entry is None:
                    return return_msg(msg, _MSG_STYLES[kind], stamp if redraw else dash.no_update)
                return add_entry(entry["show_name"], entry, stamp)
            if plus.startswith("screen|"):
                # 🎬 Movie & TV radar: ➕ a series / dated film, 👁 track an undated film.
                from ..domain import screen_track
                try:
                    _kind, key, title = plus.split("|", 2)
                    for tail in ("|spot", "|strip"):
                        title = title[:-len(tail)] if title.endswith(tail) else title
                    msg, kind, entry, redraw = screen_track.plus(key, title)
                except (ValueError, TypeError):
                    raise PreventUpdate
                stamp = int(time.time() * 1000)
                if entry is None:
                    return return_msg(msg, _MSG_STYLES[kind], stamp if redraw else dash.no_update)
                return add_entry(entry["show_name"], entry, stamp)
            if plus.startswith("search|"):
                msg, kind, entry = _search_entry(plus, search_data)
            else:
                msg, kind, entry = _entry_from_plus(plus)
            if entry is None:
                return return_msg(msg, _MSG_STYLES[kind], dash.no_update)
            return add_entry(entry["show_name"], entry, int(time.time() * 1000))

        if triggered_id == "add-button":
            if not show_name or not search_data:
                raise PreventUpdate

            try:
                # The clicked entry itself, when it still belongs to what's in
                # the search box (see unified_search_input_handler). Otherwise
                # the original index-based lookup and its messages, unchanged.
                remembered = None
                if (isinstance(selected_entry_state, dict)
                        and _clean_title(str(selected_entry_state.get('show_name') or '')) == show_name):
                    remembered = selected_entry_state

                if remembered is None and (selected_index is None or not isinstance(selected_index, int)):
                    return return_msg("No valid item selected", {
                        'backgroundColor': '#ffebee', 'color': '#b71c1c', 'display': 'block'
                    }, dash.no_update)

                if remembered is None and selected_index >= len(search_data):
                    return return_msg("Selected index out of bounds", {
                        'backgroundColor': '#ffebee', 'color': '#b71c1c', 'display': 'block'
                    }, dash.no_update)

                selected_entry = remembered if remembered is not None else search_data[selected_index]
                if not selected_entry:
                    return return_msg("Selected title not found in search results", {
                        'backgroundColor': '#ffebee', 'color': '#b71c1c', 'display': 'block'
                    }, dash.no_update)

                return add_entry(show_name, selected_entry, add_clicks)

            except Exception as e:
                log.error(f"Critical error adding show: {str(e)}")
                return return_msg(f"Error: {str(e)}", {
                    'backgroundColor': '#ffebee', 'color': '#b71c1c', 'display': 'block'
                }, dash.no_update)

        elif triggered_id == "refresh-updatable-button":
            try:
                # An explicit user refresh must be truthful: bypass every cache
                # so this always re-queries TMDB, then repopulate them.
                cache.invalidate_all()
                with cache.bypass():
                    state.xlsx = update_excel_with_air_dates(config.DATA_FILE)
                return return_msg("Updatable dates refreshed successfully!", {
                    'backgroundColor': '#e8f5e9',
                    'color': '#2e7d32',
                    'display': 'block'
                }, refresh_clicks)
            except Exception as e:
                return return_msg(f"Refresh error: {str(e)}", {
                    'backgroundColor': '#ffebee',
                    'color': '#b71c1c',
                    'display': 'block'
                }, dash.no_update)

        return "", {'display': 'none'}, dash.no_update, True, 0


