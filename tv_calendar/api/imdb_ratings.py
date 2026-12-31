"""
IMDb episode ratings — the data source behind sites like Series Graph.

How Series Graph does it
------------------------
Its URLs are keyed by **TMDB** id (``/show/94997-house-of-the-dragon`` is TMDB
94997) and the footer credits "Series data from TMDB", yet the number it displays
(8.3 from ~557k votes) is IMDb's. So it is a join: TMDB supplies the catalogue
and episode structure, IMDb supplies the ratings. The bridge is TMDB's
``/tv/{id}/external_ids`` endpoint, which hands back the IMDb series id.

Getting the per-episode numbers has three viable routes, and the right one
depends on how many shows you track. All three are implemented here behind one
interface, tried in order:

============  ===================  ==================  ===========================
Provider      Cost per show        Freshness           Best for
============  ===================  ==================  ===========================
``dataset``   0 network calls      daily dump          many shows (the scalable one)
``omdb``      1 call per season    live                a handful of shows
``tmdb``      0 extra calls        live                fallback; NOT IMDb numbers
============  ===================  ==================  ===========================

**dataset** uses IMDb's official non-commercial export (https://datasets.imdbws.com/):
``title.episode.tsv.gz`` maps each episode ``tconst`` to its parent series plus
season/episode numbers, and ``title.ratings.tsv.gz`` carries ``averageRating``
and ``numVotes``. Joined once into a local SQLite file, every later lookup is a
single indexed query with no API call and no rate limit. This is almost
certainly what a whole-catalogue site runs on.

    Licence: IMDb publishes these for *personal and non-commercial* use only.
    Fine for a personal calendar; read https://developer.imdb.com/non-commercial-datasets/
    before doing anything else with them.

**omdb** calls ``omdbapi.com/?i=<series_tconst>&Season=<n>``, which returns every
episode in that season with its ``imdbRating`` and ``imdbID`` — one request per
season rather than per episode. Free tier is 1,000 requests/day. Caveats worth
knowing: it caps at 100 episodes per season, and some episodes come back with
``imdbRating: "N/A"`` even when IMDb's site shows a score.

**tmdb** is the honest fallback: your existing episode fetch already captures
``vote_average``, so this costs nothing — but it is TMDB's rating, not IMDb's,
and the two disagree. It is used only when the others yield nothing, and the
result is tagged so the UI can say so.
"""
from __future__ import annotations

import gzip
import os
import shutil
import sqlite3
import tempfile
import threading
from dataclasses import dataclass
from typing import Iterable, Iterator, Literal

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

IMDB_DATASET_BASE = "https://datasets.imdbws.com"
EPISODE_DATASET = f"{IMDB_DATASET_BASE}/title.episode.tsv.gz"
RATINGS_DATASET = f"{IMDB_DATASET_BASE}/title.ratings.tsv.gz"

#: Where the joined SQLite index lives. Sits beside the workbook by default.
DEFAULT_INDEX_PATH = os.path.join(
    os.path.dirname(os.path.abspath(config.DATA_FILE)) or ".", "imdb_episode_ratings.sqlite"
)

Source = Literal["dataset", "omdb", "tmdb", "none"]


@dataclass(frozen=True)
class EpisodeRating:
    """One episode's rating, plus where it came from."""

    season: int
    episode: int
    rating: float | None
    votes: int | None = None
    imdb_id: str | None = None
    source: Source = "none"


# ---------------------------------------------------------------------------
# TMDB -> IMDb bridge
# ---------------------------------------------------------------------------
@ttl_cache(copy_result=False)
def get_imdb_series_id(tmdb_id: int) -> str | None:
    """IMDb series id (``tt...``) for a TMDB show id.

    One call to ``/tv/{id}/external_ids``; cached, so it costs nothing on repeat.
    """
    url = f"{config.TMDB_API_BASE}/tv/{int(tmdb_id)}/external_ids"
    data = http.get_json(url, params={"api_key": config.TMDB_API_KEY})
    if not data:
        return None
    imdb_id = data.get("imdb_id")
    return imdb_id or None


# ---------------------------------------------------------------------------
# Provider 1: the IMDb non-commercial dataset (recommended)
# ---------------------------------------------------------------------------
class IMDbDatasetIndex:
    """Local SQLite join of ``title.episode`` and ``title.ratings``.

    Built once (a few minutes, ~50 MB on disk), then queried instantly forever.
    Rebuild whenever you want fresher numbers; IMDb refreshes the dumps daily.
    """

    def __init__(self, path: str | None = None) -> None:
        self.path = path or DEFAULT_INDEX_PATH
        self._lock = threading.Lock()

    # -- availability ----------------------------------------------------
    def exists(self) -> bool:
        return os.path.isfile(self.path) and os.path.getsize(self.path) > 0

    # -- building --------------------------------------------------------
    def build(self, keep_unrated: bool = False, progress: bool = True) -> str:
        """Download both dumps and join them into the local index.

        Streams the gzip files line by line, so peak memory stays flat
        regardless of the ~9 million episode rows.
        """
        log.info("Building IMDb episode-ratings index at %s", self.path)
        tmp_path = self.path + ".building"
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

        connection = sqlite3.connect(tmp_path)
        try:
            connection.executescript(
                """
                PRAGMA journal_mode = OFF;
                PRAGMA synchronous = OFF;
                CREATE TABLE ratings (tconst TEXT PRIMARY KEY, rating REAL, votes INTEGER);
                CREATE TABLE episodes (tconst TEXT PRIMARY KEY, parent TEXT,
                                       season INTEGER, episode INTEGER);
                """
            )

            count = self._ingest(
                connection,
                RATINGS_DATASET,
                "INSERT OR REPLACE INTO ratings VALUES (?, ?, ?)",
                _parse_ratings_row,
                progress,
            )
            log.info("Loaded %s rated titles", f"{count:,}")

            count = self._ingest(
                connection,
                EPISODE_DATASET,
                "INSERT OR REPLACE INTO episodes VALUES (?, ?, ?, ?)",
                _parse_episode_row,
                progress,
            )
            log.info("Loaded %s episode rows", f"{count:,}")

            join = "LEFT JOIN" if keep_unrated else "JOIN"
            connection.executescript(
                f"""
                CREATE TABLE episode_ratings AS
                    SELECT e.parent AS parent, e.season AS season, e.episode AS episode,
                           r.rating AS rating, r.votes AS votes, e.tconst AS tconst
                    FROM episodes e {join} ratings r ON e.tconst = r.tconst;
                CREATE INDEX idx_parent ON episode_ratings (parent);
                CREATE UNIQUE INDEX idx_parent_se ON episode_ratings (parent, season, episode);
                DROP TABLE episodes;
                DROP TABLE ratings;
                """
            )
            connection.commit()
            rows = connection.execute("SELECT COUNT(*) FROM episode_ratings").fetchone()[0]
            connection.execute("VACUUM")
            connection.commit()
            log.info("Index contains %s rated episodes", f"{rows:,}")
        finally:
            connection.close()

        with self._lock:
            if os.path.exists(self.path):
                os.remove(self.path)
            shutil.move(tmp_path, self.path)

        size_mb = os.path.getsize(self.path) / 1_048_576
        log.info("Index ready: %s (%.1f MB)", self.path, size_mb)
        return self.path

    @staticmethod
    def _ingest(connection, url, statement, parser, progress: bool) -> int:
        """Stream one .tsv.gz straight into SQLite in batches."""
        total = 0
        batch: list[tuple] = []
        for row in _stream_tsv_gz(url):
            parsed = parser(row)
            if parsed is None:
                continue
            batch.append(parsed)
            if len(batch) >= 50_000:
                connection.executemany(statement, batch)
                total += len(batch)
                batch.clear()
                if progress and total % 1_000_000 == 0:
                    log.info("  ... %s rows", f"{total:,}")
        if batch:
            connection.executemany(statement, batch)
            total += len(batch)
        connection.commit()
        return total

    # -- querying --------------------------------------------------------
    def ratings_for_series(self, series_tconst: str) -> dict[tuple[int, int], EpisodeRating]:
        """All rated episodes of one series, keyed by ``(season, episode)``."""
        if not self.exists():
            return {}
        try:
            connection = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        except sqlite3.Error as exc:
            log.warning("Could not open IMDb index: %s", exc)
            return {}
        try:
            rows = connection.execute(
                "SELECT season, episode, rating, votes, tconst "
                "FROM episode_ratings WHERE parent = ?",
                (series_tconst,),
            ).fetchall()
        except sqlite3.Error as exc:
            log.warning("IMDb index query failed: %s", exc)
            return {}
        finally:
            connection.close()

        return {
            (season, episode): EpisodeRating(
                season=season, episode=episode, rating=rating,
                votes=votes, imdb_id=tconst, source="dataset",
            )
            for season, episode, rating, votes, tconst in rows
            if rating is not None
        }


def _stream_tsv_gz(url: str) -> Iterator[list[str]]:
    """Yield tab-split rows from a remote .tsv.gz, header skipped."""
    with tempfile.NamedTemporaryFile(suffix=".tsv.gz", delete=False) as handle:
        temp_name = handle.name
    try:
        log.info("Downloading %s", url)
        response = http.get(url, stream=True, timeout=600)
        response.raise_for_status()
        with open(temp_name, "wb") as handle:
            for chunk in response.iter_content(chunk_size=1 << 20):
                if chunk:
                    handle.write(chunk)
        with gzip.open(temp_name, "rt", encoding="utf-8", errors="replace") as stream:
            next(stream, None)  # header
            for line in stream:
                yield line.rstrip("\n").split("\t")
    finally:
        try:
            os.remove(temp_name)
        except OSError:
            pass


def _parse_ratings_row(row: list[str]) -> tuple | None:
    if len(row) < 3:
        return None
    try:
        return (row[0], float(row[1]), int(row[2]))
    except (TypeError, ValueError):
        return None


def _parse_episode_row(row: list[str]) -> tuple | None:
    if len(row) < 4:
        return None
    parent = row[1]
    if not parent or parent == "\\N":
        return None
    try:
        season = int(row[2]) if row[2] != "\\N" else None
        episode = int(row[3]) if row[3] != "\\N" else None
    except (TypeError, ValueError):
        return None
    if season is None or episode is None:
        return None
    return (row[0], parent, season, episode)


#: Shared index instance.
dataset_index = IMDbDatasetIndex()


# ---------------------------------------------------------------------------
# Provider 2: OMDb, one request per season
# ---------------------------------------------------------------------------
@ttl_cache()
def omdb_season_ratings(series_tconst: str, season: int) -> dict[tuple[int, int], EpisodeRating]:
    """Every episode of one season, via a single OMDb request."""
    data = http.get_json(
        "https://www.omdbapi.com/",
        params={"i": series_tconst, "Season": season, "apikey": config.OMDB_API_KEY},
    )
    if not data or data.get("Response") != "True":
        return {}

    out: dict[tuple[int, int], EpisodeRating] = {}
    for entry in data.get("Episodes", []) or []:
        try:
            number = int(entry.get("Episode"))
        except (TypeError, ValueError):
            continue
        raw = entry.get("imdbRating")
        try:
            rating = float(raw) if raw and raw != "N/A" else None
        except (TypeError, ValueError):
            rating = None
        out[(season, number)] = EpisodeRating(
            season=season, episode=number, rating=rating,
            imdb_id=entry.get("imdbID"), source="omdb",
        )
    return out


def omdb_series_ratings(series_tconst: str, seasons: Iterable[int]) -> dict:
    out: dict[tuple[int, int], EpisodeRating] = {}
    for season in sorted({int(s) for s in seasons if s is not None}):
        out.update(omdb_season_ratings(series_tconst, season))
    return out


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def attach_imdb_ratings(
    episodes: list[dict],
    tmdb_id: int | None,
    prefer: tuple[Source, ...] = ("dataset", "omdb", "tmdb"),
) -> list[dict]:
    """Return ``episodes`` with IMDb ratings merged in.

    Each episode dict gains ``IMDb Rating``, ``IMDb Votes``, ``IMDb ID`` and
    ``Rating Source``. The existing ``Rating`` key (TMDB's ``vote_average``) is
    left untouched, so nothing that reads it changes behaviour; set
    ``Rating`` from ``IMDb Rating`` at the call site if you want the panel to
    display IMDb numbers instead.

    Falls through the providers in ``prefer`` order and stops at the first that
    returns anything.
    """
    if not episodes:
        return episodes

    enriched = [dict(ep) for ep in episodes]
    series_tconst = get_imdb_series_id(tmdb_id) if tmdb_id else None

    lookup: dict[tuple[int, int], EpisodeRating] = {}
    used: Source = "none"

    if series_tconst:
        for source in prefer:
            if source == "dataset" and dataset_index.exists():
                lookup = dataset_index.ratings_for_series(series_tconst)
            elif source == "omdb" and config.OMDB_API_KEY:
                seasons = {int(ep.get("Season", 0) or 0) for ep in enriched}
                lookup = omdb_series_ratings(series_tconst, seasons)
            if lookup:
                used = source
                break
    else:
        log.debug("No IMDb id for TMDB %s; falling back to TMDB ratings.", tmdb_id)

    for episode in enriched:
        try:
            key = (int(episode.get("Season", 0) or 0), int(episode.get("Episode", 0) or 0))
        except (TypeError, ValueError):
            key = (0, 0)
        found = lookup.get(key)
        if found and found.rating is not None:
            episode["IMDb Rating"] = found.rating
            episode["IMDb Votes"] = found.votes
            episode["IMDb ID"] = found.imdb_id
            episode["Rating Source"] = found.source
        else:
            # Honest fallback: TMDB's own score, explicitly labelled as such.
            episode["IMDb Rating"] = None
            episode["IMDb Votes"] = None
            episode["IMDb ID"] = None
            episode["Rating Source"] = "tmdb" if episode.get("Rating") is not None else "none"

    if used != "none":
        matched = sum(1 for e in enriched if e.get("IMDb Rating") is not None)
        log.info("IMDb ratings via %s: %d/%d episodes matched", used, matched, len(enriched))
    return enriched


def best_rating(episode: dict) -> float | None:
    """IMDb rating when present, otherwise TMDB's — for the heat-map cell."""
    value = episode.get("IMDb Rating")
    if value is not None:
        return value
    value = episode.get("Rating")
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None
