"""Library search and filtering."""
from __future__ import annotations

import pandas as pd

from tv_calendar.domain.library import search_library


def test_search_by_name(sample_frame):
    results = search_library(sample_frame, query="one piece")
    assert len(results) == 2
    assert {e.name for e in results} == {"One Piece", "ONE PIECE (Live Action)"}


def test_search_show_id_after_migration(sample_frame):
    # In the running app, Show IDs are assigned on startup; once present,
    # search surfaces them so results are addressable by stable id.
    from tv_calendar.domain.identity import assign_show_ids

    migrated, _ = assign_show_ids(sample_frame)
    results = search_library(migrated, query="one piece")
    assert {e.show_id for e in results} == {"tv-37854", "tv-111110"}


def test_filter_by_type_movie(sample_frame):
    results = search_library(sample_frame, media="movie")
    assert all(e.media_type == "movie" for e in results)
    assert len(results) == 1


def test_legacy_media_anime_still_works(sample_frame):
    """'anime' used to be a media type; keep old callers working."""
    results = search_library(sample_frame, media="anime")
    assert all(e.is_anime for e in results)
    assert len(results) == 1


def test_anime_is_independent_of_media_type():
    """Anime is a TV show, so the two axes must not be mutually exclusive."""
    frame = pd.DataFrame([
        {"Name": "Anime TV", "TMDB ID": 1, "Type": "tv", "Anime": "anime", "Watched": ""},
        {"Name": "Plain TV", "TMDB ID": 2, "Type": "tv", "Anime": "not anime", "Watched": ""},
        {"Name": "Anime Film", "TMDB ID": 3, "Type": "movie", "Anime": "anime", "Watched": ""},
        {"Name": "Plain Film", "TMDB ID": 4, "Type": "movie", "Anime": "not anime", "Watched": ""},
    ])

    def names(**kwargs):
        return sorted(e.name for e in search_library(frame, **kwargs))

    # Anime still counts as TV under the type axis.
    assert names(media="tv") == ["Anime TV", "Plain TV"]
    # The anime axis spans both media types.
    assert names(anime="anime") == ["Anime Film", "Anime TV"]
    assert names(anime="not_anime") == ["Plain Film", "Plain TV"]
    # And they combine.
    assert names(media="tv", anime="anime") == ["Anime TV"]
    assert names(media="tv", anime="not_anime") == ["Plain TV"]
    assert names(media="movie", anime="anime") == ["Anime Film"]


def test_watched_partition_covers_all(sample_frame):
    watched = search_library(sample_frame, watched="watched")
    unwatched = search_library(sample_frame, watched="unwatched")
    assert len(watched) + len(unwatched) == len(sample_frame)
    assert all(e.watched_count > 0 for e in watched)
    assert all(e.watched_count == 0 for e in unwatched)


def test_sort_most_watched(sample_frame):
    results = search_library(sample_frame, sort="most_watched")
    counts = [e.watched_count for e in results]
    assert counts == sorted(counts, reverse=True)


def test_sort_recent(sample_frame):
    results = search_library(sample_frame, watched="watched", sort="recent")
    dates = [e.last_watched for e in results if e.last_watched]
    assert dates == sorted(dates, reverse=True)


def test_combined_filters(sample_frame):
    results = search_library(sample_frame, query="one", media="tv",
                             watched="watched", sort="name")
    assert all("one" in e.name.lower() and e.media_type == "tv"
               and e.watched_count > 0 for e in results)


def test_empty_and_no_match(sample_frame):
    assert search_library(pd.DataFrame()) == []
    assert search_library(sample_frame, query="zzzznope") == []


def test_missing_columns_do_not_crash():
    minimal = pd.DataFrame({"Name": ["X", "Y"]})
    assert len(search_library(minimal)) == 2


def test_junk_watched_dates_counted_correctly():
    frame = pd.DataFrame([{"Name": "J", "Type": "tv",
                           "Watched": "not-a-date, 05/04/2026"}])
    results = search_library(frame, watched="watched")
    assert results and results[0].watched_count == 1
