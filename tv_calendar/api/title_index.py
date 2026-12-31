"""🔍 Instant title suggestions while you type ("naru" → Naruto).

TMDB's search only matches whole words, so a half-typed title finds nothing.
This is a small local index of every movie and TV series with some following
on IMDb, from IMDb's official non-commercial datasets (the same export the
episode-ratings index uses): ``title.basics`` (names, type, year) and
``title.ratings`` (vote counts, to rank popular titles first). It's a SQLite
full-text table, so any word of a title can be matched by its first letters,
in a few milliseconds and with no network.

The search panel turns the hits into TMDB entries with ``/find`` (by IMDb id)
and shows them alongside TMDB's own word search.

Built in the background after start-up when missing or older than
``MAX_AGE_DAYS`` (one ~200 MB download, a minute or two); until then the
search simply uses TMDB alone. Licence: personal, non-commercial use only
(https://developer.imdb.com/non-commercial-datasets/).
"""
from __future__ import annotations

import os
import re
import shutil
import sqlite3
import threading
import time
import unicodedata

from .. import config
from ..infra.logging_setup import get_logger
from .imdb_ratings import IMDB_DATASET_BASE, RATINGS_DATASET, _stream_tsv_gz

log = get_logger(__name__)

BASICS_DATASET = f"{IMDB_DATASET_BASE}/title.basics.tsv.gz"
MIN_VOTES = 300                     # titles with fewer IMDb votes are left out
MAX_AGE_DAYS = 30
KINDS = {"movie": "movie", "tvSeries": "tv", "tvMiniSeries": "tv"}

_build_lock = threading.Lock()
_build_thread: threading.Thread | None = None


def index_path() -> str:
    custom = str(getattr(config, "TITLE_INDEX_FILE", "") or "").strip()
    if custom:
        return custom
    base = os.path.dirname(os.path.abspath(config.DATA_FILE)) or "."
    return os.path.join(base, "imdb_titles.sqlite")


def exists(path: str | None = None) -> bool:
    path = path or index_path()
    return os.path.isfile(path) and os.path.getsize(path) > 0


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", text)).strip()


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------
def rows_from(ratings, basics, min_votes: int = MIN_VOTES):
    """(tconst, kind, title, original, year, votes) rows: movies and TV series
    with at least ``min_votes`` votes. ``ratings``/``basics`` are tab-split rows."""
    votes: dict[str, int] = {}
    for row in ratings:
        try:
            if len(row) >= 3 and int(row[2]) >= min_votes:
                votes[row[0]] = int(row[2])
        except ValueError:
            continue
    for row in basics:
        if len(row) < 6 or row[0] not in votes:
            continue
        kind = KINDS.get(row[1])
        if kind is None or row[4] == "1":                 # isAdult
            continue
        title, original = row[2], row[3]
        year = int(row[5]) if row[5].isdigit() else None
        yield (row[0], kind, title, original if original != title else "", year, votes[row[0]])


def build(path: str | None = None, ratings=None, basics=None) -> str:
    """Download the two dumps (or use the given rows) and write the index."""
    path = path or index_path()
    tmp = path + ".building"
    if os.path.exists(tmp):
        os.remove(tmp)
    log.info("🔍 Building the title search index at %s", path)
    con = sqlite3.connect(tmp)
    try:
        con.executescript("""
            PRAGMA journal_mode = OFF; PRAGMA synchronous = OFF;
            CREATE VIRTUAL TABLE titles USING fts5(
                title, original, tconst UNINDEXED, kind UNINDEXED, year UNINDEXED, votes UNINDEXED,
                tokenize = 'unicode61 remove_diacritics 2');
        """)
        rows = rows_from(ratings if ratings is not None else _stream_tsv_gz(RATINGS_DATASET),
                         basics if basics is not None else _stream_tsv_gz(BASICS_DATASET))
        batch, total = [], 0
        for r in rows:
            batch.append((r[2], r[3], r[0], r[1], r[4], r[5]))
            if len(batch) >= 20_000:
                con.executemany("INSERT INTO titles VALUES (?, ?, ?, ?, ?, ?)", batch)
                total += len(batch)
                batch.clear()
        if batch:
            con.executemany("INSERT INTO titles VALUES (?, ?, ?, ?, ?, ?)", batch)
            total += len(batch)
        con.execute("INSERT INTO titles(titles) VALUES ('optimize')")
        con.commit()
    finally:
        con.close()
    with _build_lock:
        if os.path.exists(path):
            os.remove(path)
        shutil.move(tmp, path)
    log.info("🔍 Title search index ready: %s titles (%.1f MB)", f"{total:,}", os.path.getsize(path) / 1_048_576)
    return path


def ensure_built() -> str:
    """Start a background build when the index is missing or a month old.
    Returns 'ready', 'building' or 'off'."""
    global _build_thread
    if not getattr(config, "SEARCH_TITLE_INDEX", True):
        return "off"
    path = index_path()
    fresh = exists(path) and (time.time() - os.path.getmtime(path)) < MAX_AGE_DAYS * 86400
    with _build_lock:
        if _build_thread is not None and _build_thread.is_alive():
            return "building"
        if fresh:
            return "ready"

        def run():
            try:
                build(path)
            except Exception as exc:                      # network down, disk full, ...
                log.warning("🔍 Couldn't build the title search index: %s", exc)

        _build_thread = threading.Thread(target=run, name="title-index", daemon=True)
        _build_thread.start()
    return "ready" if exists(path) else "building"


# ---------------------------------------------------------------------------
# Searching
# ---------------------------------------------------------------------------
def fts_query(query: str) -> str:
    """'naru shipp' → '"naru"* "shipp"*' (every word, by its first letters)."""
    words = re.findall(r"\w+", fold(query))
    return " ".join(f'"{w}"*' for w in words)


def search(query: str, kind: str | None = None, limit: int = 10, path: str | None = None) -> list[dict]:
    """Titles whose words start with what was typed: exact title first, then
    titles starting with the query, then the most-voted."""
    path = path or index_path()
    match = fts_query(query)
    if not match or not exists(path) or not getattr(config, "SEARCH_TITLE_INDEX", True):
        return []
    sql = "SELECT tconst, kind, title, original, year, votes FROM titles WHERE titles MATCH ?"
    args: list = [match]
    if kind:
        sql += " AND kind = ?"
        args.append(kind)
    sql += " ORDER BY CAST(votes AS INTEGER) DESC LIMIT 60"
    # Held for the few ms of the query, so a rebuild never swaps the file
    # while it's open (Windows can't replace an open file).
    with _build_lock:
        try:
            con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1)
        except sqlite3.Error:
            return []
        try:
            rows = con.execute(sql, args).fetchall()
        except sqlite3.Error as exc:
            log.debug("Title index query failed: %s", exc)
            return []
        finally:
            con.close()
    q = fold(query)

    def rank(r):
        names = [fold(r[2]), fold(r[3])]
        return (not any(n == q for n in names), not any(n.startswith(q) for n in names), -int(r[5] or 0))

    rows.sort(key=rank)
    return [{"imdb_id": r[0], "kind": r[1], "title": r[2], "original": r[3], "year": r[4], "votes": int(r[5] or 0)}
            for r in rows[:limit]]
