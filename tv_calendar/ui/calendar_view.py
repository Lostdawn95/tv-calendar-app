from __future__ import annotations

"""Calendar construction and rendering.

``generate_calendar_from_dicts`` builds the per-day schedule; ``create_calendar_grid``
renders it into the ``html.Table`` rows. Both are carried over unchanged apart
from reading ``MAX_NAME_LENGTH`` off the shared state object instead of a module
global, so cell widths, colours, tooltips, the *NEW* badge and the
clickable date cells all render exactly as before.
"""

import calendar
import re
import urllib.parse
from collections import defaultdict
from datetime import date, timedelta

import pandas as pd
from dash import dcc, html

from .. import config
from ..api.tmdb import get_tmdb_id_from_name
from ..branding import served_url
from ..domain.episodes import get_show_episode_details
from ..domain.identity import SHOW_ID_COLUMN, row_show_id
from ..infra.logging_setup import get_logger
from ..state import state

log = get_logger(__name__)


def get_checkbox_id(show, date_obj):
    return f"{show}_{date_obj.strftime('%d-%m-%Y')}"


def shifted_weekdays():
    days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
    return days[1:] + days[:1]

def generate_calendar_from_dicts(year, month, tv_dict_by_day, movie_dict_by_day, xlsx):

    _, num_days = calendar.monthrange(year, month)
    disk_library = _downloads_library()
    schedule = {}

    # Keyed by the stable Show ID, with the display name kept as a fallback so
    # rows that predate the migration (or lack an id) still resolve exactly as
    # before. Renaming a show no longer orphans its watch history.
    watched_lookup = {}
    link_lookup = {}
    if not xlsx.empty:
        for _, row in xlsx.iterrows():
            show = str(row.get("Name", "")).strip()
            show_id = row_show_id(row)
            watched_col = str(row.get("Watched", "")).strip()
            link_col = str(row.get("Link", "")).strip()
            for d in watched_col.split(","):
                d = d.strip()
                if d:
                    watched_lookup[(show, d)] = True
                    if show_id:
                        watched_lookup[(show_id, d)] = True
            link_lookup[show] = link_col
            if show_id:
                link_lookup[show_id] = link_col

    # PERF: the air-date column of every show used to be re-parsed once per day
    # of the month (31 identical pd.to_datetime calls over the same data). The
    # parse does not depend on the day, so it is hoisted out of the loop and
    # computed once per (weekday, show).
    #
    # The resulting list is byte-identical to what the inner loop produced,
    # including the fact that `.dropna()` can shorten it while `df.iloc[idx]`
    # still indexes the original frame. That off-by-N on unparseable dates is
    # pre-existing behaviour and is deliberately preserved here.
    air_dates_cache: dict[tuple[str, str], list] = {}
    for _weekday, _shows in tv_dict_by_day.items():
        for _show_name, _df in _shows.items():
            if 'Air Date' in _df.columns:
                air_dates_cache[(_weekday, _show_name)] = (
                    pd.to_datetime(_df['Air Date'], format='%d/%m/%Y', errors='coerce')
                    .dropna().dt.date.tolist()
                )

    # PERF: the smart-split patch below looked a show's full episode list up
    # (and the cache deep-copied it) once for EVERY day that show appears on
    # — roughly 3 cells per episode because of the ±1-day window. The lookups
    # only ever READ the list, so one fetch per show per render is enough.
    # Same calls, same arguments, same results; just not repeated.
    _id_by_name: dict = {}
    _episodes_by_id: dict = {}

    def _tmdb_id_for(name):
        if name not in _id_by_name:
            _id_by_name[name] = get_tmdb_id_from_name(name)
        return _id_by_name[name]

    def _episodes_for(tmdb_id):
        if tmdb_id not in _episodes_by_id:
            _episodes_by_id[tmdb_id] = get_show_episode_details(tmdb_id)
        return _episodes_by_id[tmdb_id]

    for day_offset in range(num_days):
        current_date = date(year, month, day_offset + 1)
        current_date_str = current_date.strftime('%d/%m/%Y')
        weekday = current_date.strftime('%A')
        schedule.setdefault(weekday, {})
        shows_today = []

        # Group TV episodes by show name for this day
        tv_shows = tv_dict_by_day.get(weekday, {})
        tv_grouped = defaultdict(list)
        for show_name, df in tv_shows.items():
            if 'Air Date' in df.columns:
                # Calendar logic check: find episodes within a 1-day window of the calendar cell
                air_dates = air_dates_cache.get((weekday, show_name), ())
                for idx, ep_date in enumerate(air_dates):
                    delta = abs((ep_date - current_date).days)
                    if delta <= 1:
                        ep = df.iloc[idx]
                        tv_grouped[show_name].append(ep)
        
        # Process TV Shows
        for show_name, eps in tv_grouped.items():
            if not eps: continue

            # === CALENDAR SMART-SPLIT PATCH (FIXED) ===
            try:
                # Check if the data is raw (missing 'Inferred Season')
                # We handle both Dicts and Pandas Series here
                first_ep = eps[0]
                has_inferred = 'Inferred Season' in first_ep if isinstance(first_ep, dict) else 'Inferred Season' in first_ep.index

                if not has_inferred:
                    # 1. Get TMDB ID (Try dict/series access, fallback to name lookup)
                    tmdb_id = None
                    if isinstance(first_ep, dict):
                        tmdb_id = first_ep.get('TMDB ID')
                    elif hasattr(first_ep, 'get'):
                        tmdb_id = first_ep.get('TMDB ID')
                    
                    if not tmdb_id:
                        tmdb_id = _tmdb_id_for(show_name)

                    if tmdb_id:
                        # 2. Fetch fresh data WITH your split logic
                        fresh_episodes = _episodes_for(tmdb_id)
                        
                        if fresh_episodes:
                            # 3. Create a Lookup Map: Key = (Season, Episode), Value = Fresh Data
                            # We match by IDs because Dates might be formatted differently or shifted
                            fresh_map = {
                                (int(x['Season']), int(x['Episode'])): x 
                                for x in fresh_episodes 
                            }
                            
                            updated_eps_list = []
                            for e in eps:
                                # Convert Pandas Series to regular Dict to allow modification
                                e_dict = e.to_dict() if hasattr(e, 'to_dict') else e.copy()
                                
                                # Find match based on RAW TMDB Season/Episode
                                key = (int(e_dict.get('Season', 0)), int(e_dict.get('Episode', 0)))
                                
                                if key in fresh_map:
                                    fresh = fresh_map[key]
                                    e_dict['Inferred Season'] = fresh['Inferred Season']
                                    e_dict['Inferred Episode'] = fresh['Inferred Episode']
                                else:
                                    # Fallback if no match found
                                    e_dict['Inferred Season'] = e_dict.get('Season')
                                    e_dict['Inferred Episode'] = e_dict.get('Episode')
                                
                                updated_eps_list.append(e_dict)
                            
                            # Replace the raw list with the updated list
                            eps = updated_eps_list

            except Exception as e:
                log.error(f"⚠️ Calendar Patch failed for {show_name}: {e}")

            # Sort by inferred episode number
            eps_sorted = sorted(eps, key=lambda ep: int(ep.get('Inferred Episode', ep.get('Episode', 0))))
            first = eps_sorted[0]
            last = eps_sorted[-1]
            
            # Use INFERRED values for labels and tooltips
            season = first.get('Inferred Season', first.get('Season', 1))
            first_ep = first.get('Inferred Episode', first.get('Episode', 1))
            last_ep = last.get('Inferred Episode', last.get('Episode', 1))

            # 1. Generate the Box Label (e.g. S02E03)
            if str(first_ep) == str(last_ep):
                label = f"S{str(season).zfill(2)}E{str(first_ep).zfill(2)}"
            else:
                label = f"S{str(season).zfill(2)}E{str(first_ep).zfill(2)} ~ E{str(last_ep).zfill(2)}"
            
            # 2. Generate the Hover Tooltip (Uses inferred values)
            tooltip = "\n".join(
                f"S{str(ep.get('Inferred Season', ep.get('Season', 1))).zfill(2)}"
                f"E{str(ep.get('Inferred Episode', ep.get('Episode', 1))).zfill(2)}: {ep.get('Title', 'No Title')}" 
                for ep in eps_sorted
            )
            
            # Check for new episode flag
            is_new_episode = any(
                (str(ep.get("Inferred Episode", ep.get("Episode"))).lstrip("0") == "1")
                for ep in eps_sorted
            )

            # Prefer the row's stable Show ID; fall back to the name for rows
            # that have not been migrated yet.
            show_id = first.get(SHOW_ID_COLUMN) or show_name
            watched = bool(watched_lookup.get((show_id, current_date_str))) or any(
                watched_lookup.get((show_name, current_date_str)) for ep in eps_sorted
            )

            marks = episode_marks(eps_sorted, season)
            shows_today.append({
                "name": show_name,
                "show_id": show_id,
                "marks": marks,
                # 💾 how many of this day's episodes are in your downloads folders
                "disk": _on_disk(disk_library, show_id, eps_sorted),
                # 📼 a recap button beside a (non-first) season premiere
                "recap": _recap_key(marks, first, season, show_name),
                # ⏰ anime: official release time + when it's usually on your disk
                "drop": _drop(show_id, eps_sorted, current_date, first),
                "link": link_lookup.get(show_id) or link_lookup.get(show_name, f"https://www.themoviedb.org/tv/"),
                "checked": watched,
                "episode_label": label,
                "media_type": "tv",
                "tmdb_id": str(first.get("TMDB ID") or "").split(".")[0],
                # The schedule writes "isAnime" ("anime" / "not anime").
                "isAnime": first.get("IsAnime") or first.get("isAnime", ""),
                "tooltip": tooltip,
                "is_new_episode": is_new_episode
            })

        # Process Movies
        movies = movie_dict_by_day.get(weekday, {})
        for movie_name, info in movies.items():
            release_date = info.get("release_date")
            is_new_movie = (release_date == current_date_str)
            movie_show_id = info.get(SHOW_ID_COLUMN) or movie_name
            watched = bool(watched_lookup.get((movie_show_id, current_date_str))) or bool(
                watched_lookup.get((movie_name, current_date_str))
            )
            if is_new_movie:
                is_game = bool(info.get("is_game"))
                shows_today.append({
                    "name": f"🎮 {movie_name}" if is_game else movie_name,
                    "show_id": movie_show_id,
                    "link": link_lookup.get(movie_show_id) or link_lookup.get(movie_name,
                        "https://rawg.io" if is_game else f"https://www.themoviedb.org/movie/"),
                    "checked": False if is_game else watched,
                    "media_type": "game" if is_game else "movie",
                    "isAnime": info.get("isAnime", ""),
                    "tooltip": "Game Release" if is_game else "Movie Release",
                    "episode_label": "",
                    "is_new_episode": True,
                    "is_game": is_game,
                    # ⏱ how long to beat, once it's out (cached; looked up in the background)
                    "ttb": _game_ttb(movie_name) if is_game and current_date <= date.today() else None,
                    "disk": ((1, 1) if not is_game and disk_library is not None
                             and disk_library.has_movie(movie_show_id) else None),
                })

        schedule[weekday][current_date] = shows_today

    return schedule, num_days

#: Badge per episode kind: (key, icon, text, tooltip).
MARKS = {
    "premiere": ("🎬", "Premiere", "Season premiere"),
    "series_premiere": ("🎬", "Premiere", "Series premiere"),
    "finale": ("🏁", "Finale", "Season finale"),
    "break": ("⏸", "Break", "Mid-season finale: a break follows"),
}


def episode_marks(eps, season) -> list[str]:
    """Premiere / finale / mid-season-break keys for the episodes in one
    calendar entry. Premiere = episode 1 (of the season as shown); finale and
    break come from TMDB's ``episode_type``."""
    out = []
    for ep in eps:
        number = str(ep.get("Inferred Episode", ep.get("Episode")) or "").split(".")[0].lstrip("0")
        if number == "1":
            out.append("series_premiere" if str(season).split(".")[0].lstrip("0") == "1" else "premiere")
        kind = str(ep.get("Episode Type") or "").strip().lower()
        if kind == "finale":
            out.append("finale")
        elif kind == "mid_season":
            out.append("break")
    return list(dict.fromkeys(out))


def _downloads_library():
    """The 💾 downloads index, or None when the tracker has no folders."""
    try:
        from ..sync import downloads

        return downloads.library() if downloads.folders() else None
    except Exception:
        return None


def _on_disk(lib, show_id, eps) -> tuple[int, int] | None:
    """(episodes on disk, episodes that day), or None when none are."""
    if lib is None or not eps:
        return None
    have = sum(1 for ep in eps if lib.has(show_id, ep.get("Season"), ep.get("Episode")))
    return (have, len(eps)) if have else None


def _game_ttb(name: str):
    try:
        from ..sync import time_to_beat
        return time_to_beat.get(name=name)
    except Exception:
        return None


def _drop(show_id, eps, day: date, first) -> tuple[str, str] | None:
    """(badge text, tooltip) for an anime episode from yesterday on; None
    otherwise or when AniList had no time for it (sync/drop_times.py)."""
    is_anime = str(first.get("IsAnime") or first.get("isAnime", "")).strip().lower() in {"anime", "yes", "true", "1"}
    if not is_anime or day < date.today() - timedelta(days=1):
        return None
    try:
        from ..sync import drop_times
        codes = []
        for ep in eps:
            try:
                codes.append(f"S{int(float(ep.get('Season')))}E{int(float(ep.get('Episode')))}")
            except (TypeError, ValueError):
                continue
        found = drop_times.drop_for(str(show_id), codes, day)
    except Exception:
        return None
    return (found.badge(day), found.tooltip()) if found else None


def _ttb_chip(show: dict):
    """⏱ main-story hours on a released game's chip (all three in the tooltip)."""
    if not show.get("ttb"):
        return None
    from .game_rating import ttb_badge
    return html.Div(ttb_badge(show["ttb"]), style={"marginTop": "2px", "lineHeight": 1})


def _drop_badge(show: dict):
    drop = show.get("drop")
    if not drop:
        return []
    return [html.Span(drop[0], title=drop[1], className="tvc-ev-drop")]


def _recap_key(marks, first, season, name) -> str | None:
    """"tmdb|season|episode|shown season|name" for the 📼 button: only on a
    season premiere after the first season (nothing to recap before S1)."""
    if "premiere" not in (marks or []):
        return None
    tmdb = str(first.get("TMDB ID") or "").split(".")[0]
    if not tmdb.isdigit():
        return None
    def num(v):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return 0
    return f"{tmdb}|{num(first.get('Season'))}|{num(first.get('Episode'))}|{num(season)}|{name}"


def _disk_badge(show: dict):
    disk = show.get("disk")
    if not disk:
        return []
    have, total = disk
    if show.get("media_type") == "movie":
        tip = "💾 Downloaded: it's in your downloads folders"
    elif have >= total:
        tip = "💾 Downloaded: " + ("this episode is" if total == 1 else "all of these episodes are") + " on disk"
    else:
        tip = f"💾 {have} of these {total} episodes are on disk"
    text = "💾" if have >= total else f"💾 {have}/{total}"
    return [html.Span(text, title=tip, className="tvc-ev-disk")]


def _recap_button(show: dict):
    key = show.get("recap")
    if not key:
        return []
    return [html.Button("📼", id={"type": "recap-btn", "index": key}, n_clicks=0,
                        className="tvc-ev-recap", title="Recap: catch up before the premiere")]


def _mark_badges(show: dict):
    """The 🎬 / 🏁 / ⏸ pills, or the old NEW pill for a film's release day."""
    marks = [m for m in show.get("marks") or [] if m in MARKS]
    if marks:
        out = []
        for m in marks:
            out.append(html.Span(f"{MARKS[m][0]} {MARKS[m][1]}", title=MARKS[m][2],
                                 className=f"tvc-ev-mark tvc-ev-mark--{m.replace('series_', '')}"))
            if m == "premiere":
                out += _recap_button(show)
        return out + _disk_badge(show) + _drop_badge(show)
    if show.get("is_new_episode"):
        return ([html.Span("NEW", className='tvc-ev-new', title="Premiere / release day")]
                + _disk_badge(show) + _drop_badge(show))
    return _disk_badge(show) + _drop_badge(show)


def event_kind(show: dict) -> str:
    """Which colour family a calendar entry belongs to: game, anime, movie or tv.

    Drives the chip's ``tvc-ev--<kind>`` class (the coloured left bar), so a
    glance at a day tells TV from film from anime without reading names.
    """
    if show.get("is_game") or show.get("media_type") == "game":
        return "game"
    if str(show.get("isAnime", "")).strip().lower() in {"anime", "yes", "true", "1"}:
        return "anime"
    if show.get("media_type") == "movie":
        return "movie"
    return "tv"


#: Short weekday headers; the full name stays available as a tooltip.
WEEKDAY_HEADERS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']


_TMDB_LINK = re.compile(r"themoviedb\.org/(tv|movie)/(\d+)")
_SEASON = re.compile(r"^S(\d+)E", re.I)


def trailer_ref(show: dict, kind: str) -> str:
    """``kind|tmdb id|season|title`` for the hover trailer (ui/trailer_hover.py).

    The TMDB id and type come from the entry's TMDB link when it has one (most
    rows), so the popup can play that title's own trailer, and the season from
    its episode label, so a new season shows its own trailer.
    """
    name = str(show.get("name", ""))
    if name.startswith("🎮 "):
        name = name[2:].strip()
    m = _TMDB_LINK.search(str(show.get("link") or ""))
    s = _SEASON.match(str(show.get("episode_label") or ""))
    season = str(int(s.group(1))) if s else ""
    if kind == "game":
        return "|".join(["game", "", "", name.replace("|", " ")])
    if m:
        ref_kind, tmdb_id = m.group(1), m.group(2)
    else:
        tmdb_id = str(show.get("tmdb_id") or "")
        tmdb_id = tmdb_id if tmdb_id.isdigit() else ""
        ref_kind = "movie" if kind == "movie" else ("tv" if tmdb_id else kind)
    if kind == "anime":
        # Anime stays anime even with a TMDB id: films and shows use only
        # official trailers, anime keeps its own lookup (api/trailers.py).
        film = ref_kind == "movie" or show.get("media_type") == "movie"
        ref_kind = "anime-movie" if film and tmdb_id else "anime"
    return "|".join([ref_kind, tmdb_id, season, name.replace("|", " ")])


def _focus_class(show: dict, focus_name: str | None) -> str:
    """🔎 search focus: the focused title glows, everything else dims."""
    if not focus_name:
        return ""
    name = str(show.get("name", ""))
    if name.startswith("🎮 "):
        name = name[2:].strip()
    return " tvc-ev--focus" if name == focus_name else " tvc-ev--dim"


def create_calendar_grid(schedule, num_days, year, month, theme='light', focus_name: str | None = None):
    """Render the month as rows of day tiles.

    All colours come from the stylesheet (``CALENDAR_CSS`` in assets_css.py,
    driven by CSS variables that flip with the dark-mode toggle), so the cells
    carry classes instead of per-theme inline colours. ``theme`` is accepted
    for the existing callers but no longer changes the markup.
    """
    width = max(200, state.max_name_length * 9)

    first_day = date(year, month, 1)
    start_weekday = first_day.weekday()
    adjusted_start_weekday = (start_weekday + 1) % 7

    grid = [html.Tr([
        html.Th(day[:3], title=day, className='tvc-cal-head',
                style={'width': f'{width}px'})
        for day in WEEKDAY_HEADERS
    ], className='tvc-cal-head-row')]

    row = [html.Td(className='tvc-day tvc-day--blank') for _ in range(adjusted_start_weekday)]
    today = date.today()
    num_days = calendar.monthrange(year, month)[1]
    for day in range(1, num_days + 1):
        current_date = date(year, month, day)
        weekday = current_date.strftime('%A')
        shows_today = schedule.get(weekday, {}).get(current_date, [])

        cell_shows = []
        for show in shows_today:
            kind = event_kind(show)
            # Games: no checkbox, just the linked name in a game-coloured chip
            if kind == "game":
                cell_shows.append(
                    html.Div([
                        html.A(
                            show["name"],
                            href=show.get("link", "#"),
                            target="_blank",
                            title=show.get("tooltip", ""),
                            className="tvc-ev-name",
                        ),
                        _ttb_chip(show),
                    ], className="tvc-ev tvc-ev--game" + _focus_class(show, focus_name),
                       **{"data-trailer": trailer_ref(show, kind)})
                )
                continue

            cell_shows.append(
                html.Div([
                    dcc.Checklist(
                        id={'type': 'watch-checkbox', 'index': get_checkbox_id(show.get('show_id') or show['name'], current_date)},
                        options=[{'label': '', 'value': 'watched'}],
                        value=['watched'] if show.get('checked') else [],
                        className='tvc-ev-check',
                        labelStyle={'display': 'inline-flex', 'margin': '0'},
                    ),
                    html.Span([
                        html.A(
                            show['name'],
                            href=show['link'],
                            target="_blank",
                            className='tvc-ev-name',
                        ),
                        html.Span(
                            show.get('episode_label', ''),
                            className='dash-tooltip-content',
                            title=show.get('tooltip', '')
                        ),
                        *_mark_badges(show),
                    ], className='dash-tooltip-wrap tvc-ev-body')
                ], className=f'tvc-ev tvc-ev--{kind}' + (' tvc-ev--done' if show.get('checked') else '')
                   + _focus_class(show, focus_name),
                   **{"data-trailer": trailer_ref(show, kind)})
            )

        classes = ['tvc-day']
        if current_date == today:
            classes.append('tvc-day--today')
        elif current_date < today:
            classes.append('tvc-day--past')
        if weekday in ('Saturday', 'Sunday'):
            classes.append('tvc-day--weekend')
        if not cell_shows:
            classes.append('tvc-day--empty')   # folds to a thin row on a phone

        # The date number is clickable: it opens "what released on this day".
        cell_content = html.Div([
            html.Div(
                str(day),
                id={'type': 'calendar-date-cell', 'index': current_date.strftime('%Y-%m-%d')},
                n_clicks=0,
                title="Click to see what released on this day",
                className='tvc-day-num',
                **{'data-wd': weekday[:3]},   # "Sat" label in the phone agenda
            ),
            html.Div(cell_shows, className='tvc-day-events'),
        ], className='tvc-day-inner')

        row.append(html.Td(cell_content, className=' '.join(classes),
                           style={'width': f'{width}px'}))

        if (adjusted_start_weekday + day) % 7 == 0:
            grid.append(html.Tr(row))
            row = []

    if row:
        row += [html.Td(className='tvc-day tvc-day--blank') for _ in range(7 - len(row))]
        grid.append(html.Tr(row))

    return grid
