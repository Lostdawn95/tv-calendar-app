"""Shared pytest fixtures.

Tests run fully offline — no fixture here touches the network. The ``sample_frame``
mirrors the shape of the real ``Shows`` sheet (including the two One Piece rows
and a duplicate TMDB id) so edge cases are exercised by default.
"""
from __future__ import annotations

import atexit
import logging
import os
import shutil
import tempfile
from pathlib import Path

# Never touch the real data. Tests that build the whole app (create_app) load
# and refresh the data file, and the refresh writes its sidecar JSONs. So,
# before tv_calendar's settings are first imported, point DATA_FILE at a
# throwaway copy of the real data (same content, so data-driven tests still
# see real shows). Uploads and the IMDb index build are off too.
_REAL = Path(__file__).resolve().parent.parent / "data"
_TMP = Path(tempfile.mkdtemp(prefix="tvc-tests-"))
atexit.register(shutil.rmtree, _TMP, True)
for _f in _REAL.glob("tv_shows.*"):
    if _f.name == "tv_shows.yaml" or _f.suffix == ".json":
        shutil.copy2(_f, _TMP / _f.name)
os.environ["DATA_FILE"] = str(_TMP / "tv_shows.yaml")
os.environ["SYNC_UPLOAD"] = "0"
os.environ["IMDB_INDEX_AUTO_BUILD"] = "0"
os.environ["GOOGLE_DIR"] = str(_TMP / ".google")     # never your real Google login
os.environ["GOOGLE_CALENDAR_SYNC"] = "0"
os.environ["SHOW_STATUS_NOTIFY"] = "0"   # the refresh tests would otherwise ask real TMDB
os.environ["GAME_DEALS_TELEGRAM"] = "0"  # 🎁 never ping your phone from a test
os.environ["ANIME_DROP_TIMES"] = "0"     # ⏰ calendar tests stay independent of saved drop times
os.environ["ANIME_RADAR_TELEGRAM"] = "0"  # 📡 never ping your phone from a test
os.environ["SCREEN_RADAR_TELEGRAM"] = "0"  # 🎬 never ping your phone from a test
os.environ["OPEN_BROWSER"] = "0"
os.environ["SEARCH_TITLE_INDEX"] = "0"   # 🔍 tests never read or build the local title index
os.environ["TIME_TO_BEAT"] = "0"         # ⏱ never ask IGDB from a test (its tests switch it on with a fake)
os.environ["PLANET_DATES"] = "0"         # 🇮🇱 never ask Planet from a test (its tests switch it on with a fake)

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

# Domain logic logs freely; silence it so test output stays readable.
logging.disable(logging.CRITICAL)


@pytest.fixture
def sample_frame() -> pd.DataFrame:
    """A small library covering the tricky cases the real workbook contains."""
    return pd.DataFrame([
        # Two distinct One Piece shows — different TMDB ids, must stay separate.
        {"Name": "One Piece", "TMDB ID": 37854, "Type": "tv", "Anime": "anime",
         "Link": "https://x/op", "Start date": "06/04/2026", "End date": "",
         "Watched": "07/04/2026, 14/04/2026, 21/04/2026"},
        {"Name": "ONE PIECE (Live Action)", "TMDB ID": 111110, "Type": "tv",
         "Anime": "not anime", "Link": "", "Start date": "11/03/2026",
         "End date": "", "Watched": ""},
        # Accidental duplicate — same TMDB id twice.
        {"Name": "Rings of Power", "TMDB ID": 84773, "Type": "tv",
         "Anime": "not anime", "Link": "", "Start date": "12/11/2026",
         "End date": "26/11/2026", "Watched": ""},
        {"Name": "Rings of Power (dupe)", "TMDB ID": 84773, "Type": "tv",
         "Anime": "not anime", "Link": "", "Start date": "12/11/2026",
         "End date": "26/11/2026", "Watched": ""},
        # A movie with some history.
        {"Name": "Dune: Part Three", "TMDB ID": 1061474, "Type": "movie",
         "Anime": "not anime", "Link": "", "Start date": "18/12/2026",
         "End date": "", "Watched": "18/12/2026"},
    ])


@pytest.fixture
def episodes_weekly() -> list[dict]:
    """A 12-episode weekly season, for progress tests."""
    dates = ["05/04/2026", "12/04/2026", "19/04/2026", "26/04/2026",
             "03/05/2026", "10/05/2026", "17/05/2026", "24/05/2026",
             "31/05/2026", "07/06/2026", "14/06/2026", "21/06/2026"]
    return [
        {"Inferred Season": 1, "Inferred Episode": i, "Season": 1, "Air Date": d}
        for i, d in enumerate(dates, 1)
    ]
