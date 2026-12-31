"""
Compatibility facade for the original ``func`` module.

Every helper the application called as ``func.<name>`` still resolves here, but
each now lives in the module that owns its concern (``api.tmdb``,
``api.boxoffice``, ``domain.seasons``, ``ui.components`` and so on). Keeping this
surface intact is what allowed the 2,900 lines of callback code to be migrated
verbatim rather than rewritten — the smaller the diff in UI code, the smaller the
chance of a silent visual regression.

New code should import from the owning module directly.
"""
from __future__ import annotations

from .api.boxoffice import (  # noqa: F401
    fetch_box_office,
    get_franchise_movies_df,
    search_movie_box_office,
)
from .api.jikan import extract_anime_info, get_mal_anime_url  # noqa: F401
from .api.omdb import get_imdb_rating  # noqa: F401
from .api.rottentomatoes import (  # noqa: F401
    check_rt_url_fast,
    convert_tmdb_to_rottentomatoes,
    get_rotten_tomato_scores,
    make_rt_url,
    slugify,
    url_scores,
)
from .api.tmdb import (  # noqa: F401
    cached_israeli_release_date,
    fetch_marvel_movies_tmdb_only,   # 🎬 Box Office "Marvel" filter (restored)
    discover_all_new_shows,
    discover_returning_shows,
    fetch_movie_release_date,
    fetch_tmdb_season_episodes,
    get_imdb_id,
    get_israel_release_date,
    get_movie_details,
    get_rt_slug_from_tmdb,
    get_tmdb_id,
    get_tmdb_id_from_name,
    get_tmdb_matches,
    get_tmdb_poster_url,
    get_tmdb_trailer_url,
    get_tv_network_logo,
    is_produced_by_marvel,
)
from .api.trakt import fetch_and_group_anticipated_movies  # noqa: F401
from .api.youtube import (  # noqa: F401
    MARVEL_CHANNEL_ID,
    fetch_marvel_video_from_html,
    fetch_trailer_url,
)
from .domain.seasons import (  # noqa: F401
    apply_smart_season_numbering,
    build_tv_and_movie_dicts,
    find_season_by_start_date,
    get_season_breaks,
    infer_season_numbers,
)
from .infra.http import get_session, session  # noqa: F401
from .ui.components import (  # noqa: F401
    build_ratings_table,
    create_ratings_table,
    fetch_seriesgraph_data,
    format_box_office_results,
    get_popcornmeter_icon,
    get_rating_color,
    get_tomatometer_icon,
    rating_color,
)

#: ``func.going_cache`` was reassigned at runtime to bust the Trakt cache.
#: Reads/writes are proxied to the module that owns it.
from .api import trakt as _trakt


def __getattr__(name: str):
    if name == "going_cache":
        return _trakt.going_cache
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "MARVEL_CHANNEL_ID",
    "apply_smart_season_numbering",
    "build_ratings_table",
    "build_tv_and_movie_dicts",
    "cached_israeli_release_date",
    "check_rt_url_fast",
    "convert_tmdb_to_rottentomatoes",
    "create_ratings_table",
    "discover_all_new_shows",
    "discover_returning_shows",
    "fetch_box_office",
    "fetch_marvel_movies_tmdb_only",
    "fetch_marvel_video_from_html",
    "fetch_movie_release_date",
    "fetch_seriesgraph_data",
    "fetch_tmdb_season_episodes",
    "fetch_trailer_url",
    "find_season_by_start_date",
    "format_box_office_results",
    "get_franchise_movies_df",
    "get_imdb_id",
    "get_israel_release_date",
    "get_movie_details",
    "get_popcornmeter_icon",
    "get_rating_color",
    "get_rotten_tomato_scores",
    "get_rt_slug_from_tmdb",
    "get_season_breaks",
    "get_tmdb_id",
    "get_tmdb_id_from_name",
    "get_tmdb_matches",
    "get_tmdb_poster_url",
    "get_tmdb_trailer_url",
    "get_tomatometer_icon",
    "get_tv_network_logo",
    "infer_season_numbers",
    "is_produced_by_marvel",
    "make_rt_url",
    "rating_color",
    "search_movie_box_office",
    "slugify",
    "url_scores",
    "going_cache",
]
