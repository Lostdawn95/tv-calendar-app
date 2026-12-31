#!/usr/bin/env python3
"""
Build (or refresh) the local IMDb episode-ratings index.

    python tools/build_imdb_index.py              # build/refresh
    python tools/build_imdb_index.py --check       # show status only
    python tools/build_imdb_index.py --show 94997  # look up one TMDB show

Downloads IMDb's two non-commercial dumps (~50 MB compressed), joins them into a
SQLite file, and leaves you with instant, unlimited per-episode lookups — no API
key and no rate limit.

Expect a few minutes and ~1 GB of transient disk on first run. Re-run whenever
you want fresher numbers; IMDb refreshes the dumps daily.

    Licence: these dumps are for personal and non-commercial use only.
    See https://developer.imdb.com/non-commercial-datasets/
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tv_calendar.api import imdb_ratings  # noqa: E402
from tv_calendar.infra.logging_setup import configure  # noqa: E402


def human_size(path: str) -> str:
    try:
        return f"{os.path.getsize(path) / 1_048_576:.1f} MB"
    except OSError:
        return "n/a"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", default=None, help="Where to write the index.")
    parser.add_argument("--check", action="store_true", help="Report status and exit.")
    parser.add_argument("--show", type=int, default=None,
                        help="TMDB show id to look up (after building).")
    parser.add_argument("--keep-unrated", action="store_true",
                        help="Also index episodes that have no rating yet.")
    args = parser.parse_args()

    configure()
    index = imdb_ratings.IMDbDatasetIndex(args.path)

    if args.check:
        if index.exists():
            print(f"Index present: {index.path} ({human_size(index.path)})")
        else:
            print(f"No index at {index.path} — run this script without --check to build it.")
        return 0

    if args.show is not None:
        if not index.exists():
            print("No index yet; build it first.")
            return 1
        series = imdb_ratings.get_imdb_series_id(args.show)
        if not series:
            print(f"Could not resolve an IMDb id for TMDB {args.show}.")
            return 1
        ratings = index.ratings_for_series(series)
        print(f"TMDB {args.show} -> {series}: {len(ratings)} rated episodes")
        for (season, episode), value in sorted(ratings.items())[:40]:
            votes = f"{value.votes:,}" if value.votes else "?"
            print(f"  S{season:02d}E{episode:02d}  {value.rating:>4}  ({votes} votes)")
        if len(ratings) > 40:
            print(f"  ... and {len(ratings) - 40} more")
        return 0

    started = time.time()
    try:
        index.build(keep_unrated=args.keep_unrated)
    except Exception as exc:
        print(f"Build failed: {exc}")
        print("If this is a network error, check that datasets.imdbws.com is reachable.")
        return 1
    print(f"Done in {time.time() - started:.0f}s -> {index.path} ({human_size(index.path)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
