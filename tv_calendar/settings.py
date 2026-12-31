"""
Runtime settings.

Every credential and every operational tunable is read from the environment
here. Credentials have no default: put your own keys in ``.env`` (see README).
Every other setting works without a ``.env``.

Load order: real environment > ``.env`` file > original default.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Final

# --------------------------------------------------------------------------
# .env loading (no hard dependency on python-dotenv)
# --------------------------------------------------------------------------
def _project_root() -> Path:
    """The project folder: .env and data/ live here.

    As a built .exe (Build EXE.bat), ``__file__`` points inside the bundle,
    so look from the .exe's folder upwards for the real one (the build puts
    the exe in ``dist\\TV Calendar``). ``TVC_HOME`` overrides.
    """
    if os.environ.get("TVC_HOME"):
        return Path(os.environ["TVC_HOME"]).expanduser().resolve()
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        for folder in [exe_dir, *exe_dir.parents][:4]:
            if (folder / "data" / "tv_shows.yaml").is_file() or (folder / ".env").is_file() \
                    or (folder / ".env.example").is_file():
                return folder
        return exe_dir
    return Path(__file__).resolve().parent.parent


_PROJECT_ROOT: Final[Path] = _project_root()


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv(_PROJECT_ROOT / ".env")


def _str(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


# --------------------------------------------------------------------------
# Credentials
# --------------------------------------------------------------------------
TMDB_API_KEY: Final[str] = _str("TMDB_API_KEY", "")
YT_API_KEY: Final[str] = _str("YT_API_KEY", "")
OMDB_API_KEY: Final[str] = _str("OMDB_API_KEY", "")
TRAKT_CLIENT_ID: Final[str] = _str(
    "TRAKT_CLIENT_ID",
    "",
)

# --------------------------------------------------------------------------
# Endpoints
# --------------------------------------------------------------------------
TMDB_API_BASE: Final[str] = _str("TMDB_API_BASE", "https://api.themoviedb.org/3")
TMDB_IMAGE_BASE: Final[str] = _str("TMDB_IMAGE_BASE", "https://image.tmdb.org/t/p/w500")
TRAKT_API_BASE: Final[str] = _str("TRAKT_API_BASE", "https://api.trakt.tv")
JIKAN_API_BASE: Final[str] = _str("JIKAN_API_BASE", "https://api.jikan.moe/v4")
RT_BASE: Final[str] = _str("RT_BASE", "https://www.rottentomatoes.com")
BOM_BASE: Final[str] = _str("BOM_BASE", "https://www.boxofficemojo.com")

USER_AGENT: Final[str] = _str("USER_AGENT", "Mozilla/5.0")
HEADERS: Final[dict[str, str]] = {"User-Agent": USER_AGENT}

MARVEL_CHANNEL_ID: Final[str] = _str("MARVEL_CHANNEL_ID", "UCvC4D8onUfXzvjTOM-dBfEA")
DC_CHANNEL_ID: Final[str] = _str("DC_CHANNEL_ID", "UCiifkYAs_bq1pt_zbNAzYGg")

# --------------------------------------------------------------------------
# Storage
# --------------------------------------------------------------------------
def _resolve_data_path(raw: str) -> str:
    """Anchor a relative data path to the project root rather than the CWD.

    The original code used the bare name ``TV_Shows.xlsx``, so the workbook was
    looked up relative to whatever directory Python happened to be launched
    from. Running from an IDE or a notebook therefore silently created a second,
    empty workbook somewhere else. A relative path is now resolved against the
    directory containing ``run.py``; absolute paths are used as given.
    """
    path = Path(raw).expanduser()
    return str(path if path.is_absolute() else (_PROJECT_ROOT / path))


#: The single data file. YAML rather than a workbook: a plain text file is
#: cheaper to read and write than parsing/rebuilding an XLSX zip on every
#: interaction, and it round-trips through git or a text editor cleanly.
#: Holds two top-level sections — shows and countdowns — mirroring the two
#: sheets the old workbook had.
DATA_FILE: Final[str] = _resolve_data_path(_str("DATA_FILE", "data/tv_shows.yaml"))


def _default_backup_dir() -> str:
    """'' = the automatic copies sit beside the data file."""
    return ""


#: Where the automatic .bak1-3 / .pre-showid.bak copies of DATA_FILE go.
#: Empty = beside the data file. A relative path is anchored like DATA_FILE.
BACKUP_DIR: Final[str] = (_resolve_data_path(os.environ["BACKUP_DIR"])
                          if os.environ.get("BACKUP_DIR") else _default_backup_dir())
SHOWS_SHEET: Final[str] = _str("SHOWS_SHEET", "Shows")
#: Legacy pre-refactor cache key some old workbooks carried; startup drops it
#: if present. Unrelated to the storage format.
EXCEL_SHEET: Final[str] = _str("EXCEL_SHEET", "Upcoming Movies")

# --------------------------------------------------------------------------
# Concurrency / HTTP
# --------------------------------------------------------------------------
NUMBER_OF_THREADS: Final[int] = _int("NUMBER_OF_THREADS", min(32, (os.cpu_count() or 4) + 4))
THREADS_FROM_TRAKT: Final[int] = _int("THREADS_FROM_TRAKT", 24)
MAX_PAGES_FROM_TRAKT: Final[int] = _int("MAX_PAGES_FROM_TRAKT", 4)

HTTP_POOL_SIZE: Final[int] = _int("HTTP_POOL_SIZE", 100)
HTTP_RETRY_TOTAL: Final[int] = _int("HTTP_RETRY_TOTAL", 3)
HTTP_RETRY_BACKOFF: Final[float] = _float("HTTP_RETRY_BACKOFF", 0.4)
HTTP_DEFAULT_TIMEOUT: Final[float] = _float("HTTP_DEFAULT_TIMEOUT", 10.0)

# Lifetime of memoised TMDB reads and day-maps, in seconds. Raising this makes
# the UI snappier and reduces API usage; lowering it picks up upstream changes
# sooner. The "Refresh Updatable Dates" button always bypasses the cache, so
# this never blocks a deliberate refresh.
CACHE_TTL_SECONDS: Final[float] = _float("CACHE_TTL_SECONDS", 300.0)

# Stale-while-revalidate window for the calendar's TMDB air-date / season
# lookups, in seconds. Once CACHE_TTL_SECONDS lapses (e.g. the app sat idle),
# the next month click is answered instantly from the expired data while ONE
# background refresh fetches the new values; the click after that shows them.
# Without it, the first click after an idle spell re-walked TMDB for every
# show (~1 s measured). 0 disables it (old behaviour). The "Refresh Updatable
# Dates" button is unaffected — it always fetches synchronously.
CACHE_STALE_SECONDS: Final[float] = _float("CACHE_STALE_SECONDS", 86400.0)

# Where the ratings panel gets its per-episode scores.
#   "auto" - IMDb via the local dataset index, then OMDb, then TMDB (default)
#   "tmdb" - TMDB vote_average only (original behaviour, zero extra calls)
RATINGS_SOURCE: Final[str] = _str("RATINGS_SOURCE", "auto").strip().lower()

# The first time the 📊 Ratings window opens, build the local IMDb index in the
# background (two free IMDb downloads, ~60 MB, a few minutes; ~50 MB on disk
# beside the data file). It gives every episode's IMDb vote count, which OMDb
# does not. Until it's ready, ratings come from OMDb (no vote counts).
IMDB_INDEX_AUTO_BUILD: Final[bool] = _bool("IMDB_INDEX_AUTO_BUILD", True)

# How far down the ratings side panel starts.
# The floating action row (collapse / pencil / MAL / games) is absolutely
# positioned at top:5px with height:30px, occupying y = 5px..35px. The panel is
# position:fixed and used to start at top:0, putting its close button and
# heat-map legend directly behind those buttons. 45px clears the row with 10px
# of breathing space. Defined only here (not in constants.py) so the env
# variable actually wins.
RATINGS_PANEL_TOP_OFFSET: Final[str] = _str("RATINGS_PANEL_TOP_OFFSET", "45px")

# --------------------------------------------------------------------------
# Behaviour tunables (verbatim defaults from the original config.py)
# --------------------------------------------------------------------------
NOTIFICATION_YELLOW_BAR_TIMEOUT: Final[int] = _int("NOTIFICATION_YELLOW_BAR_TIMEOUT", 4)
NUMBER_OF_RESULTS_IN_LIST: Final[int] = _int("NUMBER_OF_RESULTS_IN_LIST", 10)
refresh_time: Final[int] = _int("REFRESH_TIME", 15000)
UPCOMING_EPISODE_WINDOW_DAYS: Final[int] = _int("UPCOMING_EPISODE_WINDOW_DAYS", 60)
number_of_mal_upcoming_results: Final[int] = _int("NUMBER_OF_MAL_UPCOMING_RESULTS", 25)
UpcomingPreviousDaysFromToday: Final[int] = _int("UPCOMING_PREVIOUS_DAYS_FROM_TODAY", -7)
UpcomingAheadDaysFromToday: Final[int] = _int("UPCOMING_AHEAD_DAYS_FROM_TODAY", 180)
UPCOMING_TV_SHOWS_FETCH_PAGES: Final[int] = _int("UPCOMING_TV_SHOWS_FETCH_PAGES", 1)
AUTO_REFRESH: Final[bool] = _bool("AUTO_REFRESH", False)
show_info: Final[bool] = _bool("SHOW_INFO", True)
SEASON_GAP_THRESHOLD_DAYS: Final[int] = _int("SEASON_GAP_THRESHOLD_DAYS", 75)
upcoming_tv_show_display_count: Final[int] = _int("UPCOMING_TV_SHOW_DISPLAY_COUNT", 100)

# --------------------------------------------------------------------------
# Server / logging
# --------------------------------------------------------------------------
# Open the app in your browser once the server is up. On by default for the
# .exe (double-click and go), off for `python run.py` / Start TV Calendar.bat.
OPEN_BROWSER: Final[bool] = _bool("OPEN_BROWSER", bool(getattr(sys, "frozen", False)))

HOST: Final[str] = _str("HOST", "127.0.0.1")
PORT: Final[int] = _int("PORT", 8050)
DEBUG: Final[bool] = _bool("DEBUG", False)
LOG_LEVEL: Final[str] = _str("LOG_LEVEL", "INFO")

# Probe the external APIs at startup and log which keys work. Off by default so
# a normal boot stays fast and fully offline; enable to catch a dead key early.
STARTUP_HEALTH_CHECK: Final[bool] = _bool("STARTUP_HEALTH_CHECK", False)

# Start the web server before the boot-time TMDB work (air-date refresh and the
# calendar's episode maps) instead of after it. The page shell is served at
# once; data callbacks wait for the background load to finish (at most
# BOOT_GATE_TIMEOUT seconds), so nothing ever renders half-loaded data.
# FAST_BOOT=false restores the old load-everything-then-listen order.
FAST_BOOT: Final[bool] = _bool("FAST_BOOT", True)
BOOT_GATE_TIMEOUT: Final[int] = _int("BOOT_GATE_TIMEOUT", 120)

# --------------------------------------------------------------------------
# Up Next
# --------------------------------------------------------------------------
# Ignore episodes that aired before this date when computing the backlog.
# Without it, a show you dropped years ago reports every episode since as
# "behind". Format: dd/mm/YYYY. Leave blank to consider all history.
UP_NEXT_SINCE: Final[str] = _str("UP_NEXT_SINCE", "").strip()

# Cap how far back the backlog looks when UP_NEXT_SINCE is blank, so the panel
# stays meaningful out of the box. Set to 0 to disable the cap.
UP_NEXT_MAX_AGE_DAYS: Final[int] = _int("UP_NEXT_MAX_AGE_DAYS", 90)

# --------------------------------------------------------------------------
# Anime detection
# --------------------------------------------------------------------------
# Detect anime from TMDB (Animation genre + Japanese origin) and keep the
# workbook's Anime column in sync. Turn off to manage that column by hand.
#
# NOTE: the Anime flag also drives the +1 day air-date shift (anime is not
# shifted). Enabling correct detection therefore moves anime air dates back by
# one day compared with the previous, always-"not anime" behaviour.
AUTO_DETECT_ANIME: Final[bool] = _bool("AUTO_DETECT_ANIME", True)

# --------------------------------------------------------------------------
# Game releases in the calendar
# --------------------------------------------------------------------------
# RAWG API key (free at https://rawg.io/apidocs). Without it, game releases
# simply don't appear — everything else works as before.
RAWG_API_KEY: Final[str] = _str("RAWG_API_KEY", "")

# Show game releases alongside TV shows and movies in the calendar.
SHOW_GAME_RELEASES: Final[bool] = _bool("SHOW_GAME_RELEASES", True)

# IGDB (Twitch) credentials for the game-releases browser (🕹️ button).
# Free at https://dev.twitch.tv/console/apps — register an app, copy the
# Client ID and generate a Client Secret.
IGDB_CLIENT_ID: Final[str] = _str("IGDB_CLIENT_ID", "")
IGDB_CLIENT_SECRET: Final[str] = _str("IGDB_CLIENT_SECRET", "")

# --------------------------------------------------------------------------
# Game playtimes (HowLongToBeat)
# --------------------------------------------------------------------------
# Show a "⏳ 24h" badge on game rows. HowLongToBeat has no public API, so this
# scrapes their search endpoint; it fails quietly and the badge simply doesn't
# appear. Turn it off to skip the lookups entirely.
SHOW_PLAYTIMES: Final[bool] = _bool("SHOW_PLAYTIMES", True)

# --------------------------------------------------------------------------
# Streaming availability ("where to watch")
# --------------------------------------------------------------------------
# Show provider badges (Netflix, Prime, Disney+, ...) on upcoming releases, in
# My Library and in Up Next. Uses TMDB's JustWatch data, so no extra key.
SHOW_WATCH_PROVIDERS: Final[bool] = _bool("SHOW_WATCH_PROVIDERS", True)

# Availability is per country: an ISO 3166-1 code such as IL, US, GB, DE.
WATCH_REGION: Final[str] = _str("WATCH_REGION", "US").upper()

# Cap on badges per row, so a title on eight services doesn't blow out the row.
WATCH_PROVIDER_LIMIT: Final[int] = _int("WATCH_PROVIDER_LIMIT", 4)

# Show rent/buy offers too. Off by default: the useful question is usually
# "is it included in something I already pay for?"
WATCH_INCLUDE_PAID: Final[bool] = _bool("WATCH_INCLUDE_PAID", False)

# --------------------------------------------------------------------------
# New-season notification
# --------------------------------------------------------------------------
# Each air-date refresh (every startup, the 🔄 button, auto-refresh) notes the
# newest TMDB season of every updatable TV show. When a show gains a season or
# its premiere gets a date / moves, a toast says so ("Season 3 added ·
# Premieres Mar 4, 2027"). NEW_SEASON_NOTIFY_DAYS: how many days an
# announcement keeps showing (1 = only on the day it was found).
NEW_SEASON_NOTIFY: Final[bool] = _bool("NEW_SEASON_NOTIFY", True)
NEW_SEASON_NOTIFY_DAYS: Final[int] = _int("NEW_SEASON_NOTIFY_DAYS", 1)

# 📅 Release-date watch (domain/date_watch.py): a toast
# lists tracked episodes and movies whose date moved ("Delayed 7 days ·
# Thu, Jan 7 → Thu, Jan 14"). It keeps showing for DATE_CHANGE_NOTIFY_DAYS
# days.
DATE_CHANGE_NOTIFY: Final[bool] = _bool("DATE_CHANGE_NOTIFY", True)

# 📺 Show status watch (domain/season_watch.observe_status): at startup, every
# TV show in your list is checked against TMDB's status, and a show that gets
# cancelled, ends, or comes back after ending is announced (toast + 🔔 Updates).
SHOW_STATUS_NOTIFY: Final[bool] = _bool("SHOW_STATUS_NOTIFY", True)
# How far back the 🔔 Updates section lists news (the alerts are kept 30 days).
UPDATES_FEED_DAYS: Final[int] = _int("UPDATES_FEED_DAYS", 30)
DATE_CHANGE_NOTIFY_DAYS: Final[int] = _int("DATE_CHANGE_NOTIFY_DAYS", 3)

# --------------------------------------------------------------------------
# 📱 PC → phone sync through a Telegram bot (tv_calendar/sync/)
# --------------------------------------------------------------------------
# One sync per day: the first time the PC app starts on a given day (local
# time, 00:00-23:59) it uploads an encrypted bundle of your data (the data
# file and its sidecar JSONs) to your own bot chat and pins it, if anything
# changed since the last one. Later launches that day don't sync. If Telegram
# can't be reached, it retries every SYNC_RETRY_MINUTES until that day's sync
# succeeds. The Android app downloads the pinned bundle and needs
# SYNC_PASSWORD to open it. Keep these three in .env, never in code.
# SYNC_UPLOAD=0 turns the upload off.
TELEGRAM_BOT_TOKEN: Final[str] = _str("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID: Final[str] = _str("TELEGRAM_CHAT_ID", "")
SYNC_PASSWORD: Final[str] = _str("SYNC_PASSWORD", "")
SYNC_UPLOAD: Final[bool] = _bool("SYNC_UPLOAD", True)
SYNC_RETRY_MINUTES: Final[float] = _float("SYNC_RETRY_MINUTES", 10.0)

# ⏻ Close button in the header: shuts the whole app down. Off in the Android
# build, where closing the app is the phone's job.
ALLOW_SHUTDOWN: Final[bool] = _bool("ALLOW_SHUTDOWN", True)

# --------------------------------------------------------------------------
# 📅 Google Calendar copy (tv_calendar/sync/gcal.py)
# --------------------------------------------------------------------------
# Once connected (python tools/google_calendar_setup.py), the PC app copies the
# calendar into a "TV Calendar" calendar in your Google account once every
# GOOGLE_CALENDAR_EVERY_HOURS while it runs, so Google Home / Gemini can answer
# "what's on my calendar". Window: PAST_DAYS back to AHEAD_DAYS ahead.
# It goes through a small Apps Script in your Google account (tools/TVCalendar.gs):
# GOOGLE_SCRIPT_URL is its web-app link, GOOGLE_SCRIPT_SECRET the shared key
# (both written to .env by the setup tool). GOOGLE_DIR: last-sync state and
# your filled-in copy of the script.
GOOGLE_CALENDAR_SYNC: Final[bool] = _bool("GOOGLE_CALENDAR_SYNC", True)
GOOGLE_CALENDAR_EVERY_HOURS: Final[float] = _float("GOOGLE_CALENDAR_EVERY_HOURS", 24.0)
GOOGLE_CALENDAR_NAME: Final[str] = _str("GOOGLE_CALENDAR_NAME", "TV Calendar")
GOOGLE_CALENDAR_PAST_DAYS: Final[int] = _int("GOOGLE_CALENDAR_PAST_DAYS", 14)
GOOGLE_CALENDAR_AHEAD_DAYS: Final[int] = _int("GOOGLE_CALENDAR_AHEAD_DAYS", 180)
GOOGLE_SCRIPT_URL: Final[str] = _str("GOOGLE_SCRIPT_URL", "")
GOOGLE_SCRIPT_SECRET: Final[str] = _str("GOOGLE_SCRIPT_SECRET", "")
GOOGLE_DIR: Final[str] = _resolve_data_path(_str("GOOGLE_DIR", ".google"))

# --------------------------------------------------------------------------
# 🎮 Steam wishlist
# --------------------------------------------------------------------------
# Link your (public) wishlist in the 🎮 Steam Wishlist widget. With
# "Auto-add" on, its games with an exact Steam release date are put on the
# calendar (and moved when Steam moves them) at every start and then every
# STEAM_WATCH_MINUTES while the app is open (0 = only at start); a game that
# gets its exact date, moves, or slips is announced in the notification toast.
# STEAM_SYNC_BOOT_WAIT: the most seconds start-up waits for Steam before
# carrying on (the sync then finishes in the background).
STEAM_SYNC_BOOT_WAIT: Final[int] = _int("STEAM_SYNC_BOOT_WAIT", 6)
STEAM_WATCH_MINUTES: Final[int] = _int("STEAM_WATCH_MINUTES", 180)
# Prices on wishlist cards and the "🏷️ on sale" notification (any linked
# wishlist, Auto-add on or off). STEAM_COUNTRY picks the store's price region.
STEAM_SALE_NOTIFY: Final[bool] = _bool("STEAM_SALE_NOTIFY", True)
STEAM_COUNTRY: Final[str] = os.getenv("STEAM_COUNTRY", "US").strip().upper() or "US"
#: How often an open page looks for news found in the background (seconds).
WATCH_POLL_SECONDS: Final[int] = _int("WATCH_POLL_SECONDS", 300)
# Hovering a calendar entry for HOVER_TRAILER_DELAY_MS shows its trailer in a
# small popup (muted autoplay). The widgets' ▶ Trailer buttons are unaffected.
HOVER_TRAILERS: Final[bool] = _bool("HOVER_TRAILERS", True)
HOVER_TRAILER_DELAY_MS: Final[int] = _int("HOVER_TRAILER_DELAY_MS", 650)

# How often the MCU Phases widget re-checks Marvel Studios' TMDB catalogue for
# new titles. Weekly by default — opening the widget more than once in the
# same week reads the cached result; the first open after a week has passed
# triggers exactly one fresh check.
MCU_LINEUP_REFRESH_DAYS: Final[int] = _int("MCU_LINEUP_REFRESH_DAYS", 7)

LOG_FILE: Final[str] = _str("LOG_FILE", "")

# 💾 Downloads tracker (sync/downloads.py): video files under these folders
# (and every sub-folder) are matched to your shows and movies. The folders are
# normally set in the 💾 Downloads widget; this is only the starting value.
# Several folders: separate with ";". Empty = the tracker stays off.
MEDIA_DIRS: Final[tuple[str, ...]] = tuple(
    p.strip() for p in _str("MEDIA_DIRS", "").split(";") if p.strip())
MEDIA_SCAN: Final[bool] = _bool("MEDIA_SCAN", True)              # the background re-scan
MEDIA_SCAN_MINUTES: Final[int] = _int("MEDIA_SCAN_MINUTES", 30)  # how often it re-scans
MEDIA_SCAN_WORKERS: Final[int] = _int("MEDIA_SCAN_WORKERS", 16)  # folders listed in parallel

# 🎁 Free games & 🔥 deals (sync/game_deals.py): Epic and Steam giveaways and
# Steam top sellers at a deep discount, checked every GAME_DEALS_MINUTES while
# the PC app runs. Anything new is sent to your Telegram bot chat (the same
# bot as the phone sync) when GAME_DEALS_TELEGRAM is on.
# GAME_DEALS_MIN_DISCOUNT is the starting "% off" (the widget can change it);
# GAME_DEALS_TOP how many Steam top sellers are looked at; GAME_DEALS_FREE_DLC
# also pings free DLCs / add-ons (they're always listed in the widget).
GAME_DEALS: Final[bool] = _bool("GAME_DEALS", True)
GAME_DEALS_TELEGRAM: Final[bool] = _bool("GAME_DEALS_TELEGRAM", True)
GAME_DEALS_MINUTES: Final[int] = _int("GAME_DEALS_MINUTES", 60)
GAME_DEALS_MIN_DISCOUNT: Final[int] = _int("GAME_DEALS_MIN_DISCOUNT", 75)
GAME_DEALS_TOP: Final[int] = _int("GAME_DEALS_TOP", 200)
GAME_DEALS_FREE_DLC: Final[bool] = _bool("GAME_DEALS_FREE_DLC", False)

# ⏰ Anime drop times (sync/drop_times.py): airing anime chips show the
# official release time (AniList) and, from your 💾 downloads' file times,
# about when the episode is usually on your disk.
ANIME_DROP_TIMES: Final[bool] = _bool("ANIME_DROP_TIMES", True)
# 📡 Anime radar (sync/anime_radar.py): every ANIME_RADAR_HOURS the app checks
# AniList for new announcements, dates and trailers of big anime (and of
# seasons of shows you watch); changes go to 🔔 Updates and, when
# ANIME_RADAR_TELEGRAM is on, to your Telegram bot chat with headlines about
# your shows.
ANIME_RADAR: Final[bool] = _bool("ANIME_RADAR", True)
ANIME_RADAR_TELEGRAM: Final[bool] = _bool("ANIME_RADAR_TELEGRAM", True)
ANIME_RADAR_HOURS: Final[int] = _int("ANIME_RADAR_HOURS", 3)
# 🎬 Movie & TV radar (sync/screen_radar.py): every SCREEN_RADAR_HOURS the app
# checks TMDB for new / newly dated films and seasons and adds 👁 tracked films
# that got a date; changes to *your* titles go to 🔔 Updates and, with
# SCREEN_RADAR_TELEGRAM on, to Telegram (with real news about your shows).
SCREEN_RADAR: Final[bool] = _bool("SCREEN_RADAR", True)
SCREEN_RADAR_TELEGRAM: Final[bool] = _bool("SCREEN_RADAR_TELEGRAM", True)
SCREEN_RADAR_HOURS: Final[int] = _int("SCREEN_RADAR_HOURS", 6)
# 🇮🇱 Release dates in Israel from Planet cinemas (api/planet.py) on film cards.
PLANET_DATES: Final[bool] = _bool("PLANET_DATES", False)
# After each 🎬 radar check, look up which titles have a real trailer so the
# window opens with every ▶ known (~150 small requests; off on the phone).
TRAILER_WARMUP: Final[bool] = _bool("TRAILER_WARMUP", True)
# 📱 Android app (sync/phone_refresh.py): the phone runs the PC's checks itself
# (air dates, radars, deals…) at start-up, every PHONE_REFRESH_HOURS while open,
# and when you come back to the app after that long.
PHONE_REFRESH_HOURS: Final[float] = _float("PHONE_REFRESH_HOURS", 3.0)
# ⏱ How long to beat (IGDB): main story / + extras / completionist hours on
# games — deals, freebies, wishlist, calendar games and game search.
TIME_TO_BEAT: Final[bool] = _bool("TIME_TO_BEAT", True)
# 🔍 Search-as-you-type: a local index of IMDb titles (official dataset, built
# in the background, refreshed monthly) so half-typed words find titles.
SEARCH_TITLE_INDEX: Final[bool] = _bool("SEARCH_TITLE_INDEX", True)
# Where that index lives ('' = imdb_titles.sqlite beside the data file).
TITLE_INDEX_FILE: Final[str] = _str("TITLE_INDEX_FILE", "")

# Original module ran a debug step at import that deleted the "Upcoming Movies"
# sheet on every boot. Preserved, but now opt-out-able.
DELETE_UPCOMING_SHEET_ON_START: Final[bool] = _bool("DELETE_UPCOMING_SHEET_ON_START", True)
