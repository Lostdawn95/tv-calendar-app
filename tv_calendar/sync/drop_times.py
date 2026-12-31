"""⏰ Anime drop times: when an episode comes out, and when it's usually on your disk.

* **Official time.** AniList keeps every airing anime's exact broadcast /
  stream time per episode. Each airing anime on your calendar is looked up
  there (by name), and its episodes are paired with TMDB's by date (AniList
  times are Japan time; TMDB's air dates are Japan dates).
* **Your usual delay.** From the 💾 Downloads tracker: for every episode file
  on disk, how long after the official time its file appeared (its modified
  time). The middle value (median) is used, after throwing out odd ones
  (a batch download weeks later, a re-copied folder): anything further from
  the median than 3 × the typical spread (MAD) is ignored. With fewer than
  three of a show's own episodes, your delay across all anime is used.

The calendar only reads what's here (no network while drawing). The lookup
runs in the background after start-up and every 6 hours; the delay is
re-learned whenever a 💾 scan finishes. Saved in ``<data>.drops.json``.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median

from .. import config
from ..infra import http

log = logging.getLogger(__name__)

ANILIST_URL = "https://graphql.anilist.co"
JST = timezone(timedelta(hours=9))
FILE_LOCK = threading.Lock()
_LOCK = threading.Lock()

WINDOW_BACK_DAYS = 120       # airings looked at for learning your delay
WINDOW_AHEAD_DAYS = 60
MAX_DELAY = 4 * 86400        # a file later than this isn't "the release" (batch download)
MIN_OWN_SAMPLES = 3
REFRESH_HOURS = 6

SEARCH_QUERY = """query ($q: String) { Page(perPage: 10) { media(search: $q, type: ANIME, isAdult: false) {
  id format status title { romaji english native } synonyms } } }"""
SCHEDULE_QUERY = """query ($ids: [Int], $from: Int, $to: Int, $page: Int) {
  Page(page: $page, perPage: 50) { pageInfo { hasNextPage }
    airingSchedules(mediaId_in: $ids, airingAt_greater: $from, airingAt_lesser: $to, sort: TIME) {
      mediaId episode airingAt } } }"""
_FORMATS = {"TV", "TV_SHORT", "ONA"}


# ---------------------------------------------------------------------------
# Pure helpers (tested offline)
# ---------------------------------------------------------------------------
def _key(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def title_matches(name: str, media: dict) -> bool:
    """AniList entry for this show (its own season entries too: "Blue Box
    Season 2" for "Blue Box")? Titles must start with the show's name."""
    want = _key(name)
    if not want:
        return False
    titles = [(media.get("title") or {}).get(k) for k in ("romaji", "english")]
    titles += list(media.get("synonyms") or [])
    for t in titles:
        k = _key(t)
        if k and (k == want or k.startswith(want + " ")):
            return True
    return False


def pair_episodes(nodes: list[dict], episodes: list[dict]) -> dict[str, int]:
    """TMDB code ("S1E34", raw numbering) -> AniList airing time, pairing each
    airing with the TMDB episode whose (Japan) air date is closest, at most a
    day apart. Each episode and each airing is used once."""
    eps = []
    for ep in episodes or []:
        try:
            eps.append((date.fromisoformat(str(ep.get("Air Date"))[:10]),
                        f"S{int(ep.get('Season'))}E{int(ep.get('Episode'))}"))
        except (TypeError, ValueError):
            continue
    pairs = []
    for n in nodes or []:
        try:
            jst = datetime.fromtimestamp(int(n["airingAt"]), tz=JST).date()
        except (KeyError, TypeError, ValueError):
            continue
        for d, c in eps:
            gap = abs((d - jst).days)
            if gap <= 1:
                pairs.append((gap, int(n["airingAt"]), c))
    out: dict[str, int] = {}
    used: set[int] = set()
    for gap, ts, c in sorted(pairs):
        if c in out or ts in used:
            continue
        out[c] = ts
        used.add(ts)
    return out


def robust_delay(samples: list[float]) -> tuple[float | None, int, int]:
    """``(typical delay in seconds, samples used, samples dropped)``: the
    median after dropping outliers (further than 3 × MAD from the median,
    with at least 20 minutes of slack)."""
    xs = sorted(float(x) for x in samples if 0 < float(x) <= MAX_DELAY)
    if not xs:
        return None, 0, 0
    mid = median(xs)
    mad = median(abs(x - mid) for x in xs) * 1.4826
    limit = max(3 * mad, 20 * 60)
    kept = [x for x in xs if abs(x - mid) <= limit]
    return median(kept), len(kept), len(xs) - len(kept)


def clock(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M")


@dataclass(frozen=True)
class Drop:
    airs: float                 # official release (unix time)
    delay: float | None         # your usual delay, seconds
    samples: int = 0
    dropped: int = 0
    pooled: bool = False        # delay learned across all anime
    estimated: bool = False     # AniList hasn't listed it: the show's weekly slot

    @property
    def on_disk(self) -> float | None:
        return self.airs + self.delay if self.delay is not None else None

    def badge(self, chip_day: date) -> str:
        """'⏰ 18:30 · 💾≈20:10' (with a weekday when it isn't the chip's day;
        '⏰ ~18:30' when it's estimated from the weekly slot)."""
        def when(ts):
            t = datetime.fromtimestamp(ts)
            return t.strftime("%a %H:%M") if t.date() != chip_day else t.strftime("%H:%M")
        text = f"⏰ {'~' if self.estimated else ''}{when(self.airs)}"
        if self.on_disk is not None:
            text += f" · 💾≈{when(self.on_disk)}"
        return text

    def tooltip(self) -> str:
        t = datetime.fromtimestamp(self.airs)
        if self.estimated:
            lines = [f"Expected release: {t:%a %b} {t.day}, ~{t:%H:%M} your time "
                     "(its usual weekly slot; AniList hasn't listed this episode yet)"]
        else:
            lines = [f"Official release: {t:%a %b} {t.day}, {t:%H:%M} your time (AniList)"]
        if self.delay is not None:
            h, m = divmod(int(round(self.delay / 60)), 60)
            after = f"{h} h {m:02d} m" if h else f"{m} m"
            whose = "your anime downloads" if self.pooled else "this show's downloads"
            odd = f", {self.dropped} odd one{'s' if self.dropped != 1 else ''} ignored" if self.dropped else ""
            lines.append(f"Usually on your disk {after} later ≈ {clock(self.on_disk)} "
                         f"(median of {self.samples} of {whose}{odd})")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
def store_path(data_file=None) -> Path:
    p = Path(data_file or config.DATA_FILE)
    return p.with_name(p.stem + ".drops.json")


class _State:
    def __init__(self) -> None:
        self.loaded_for: str | None = None
        self.times: dict[str, dict[str, int]] = {}      # show_id -> code -> airingAt
        self.delays: dict[str, list] = {}               # show_id -> [delay, used, dropped, pooled]
        self.checked_at: str | None = None
        self.version = 0
        self.started = False
        self.seen_library = -1


_state = _State()


def _ensure_loaded() -> None:
    path = str(store_path())
    if _state.loaded_for == path:
        return
    with _LOCK:
        if _state.loaded_for == path:
            return
        _state.loaded_for = path
        _state.times, _state.delays, _state.checked_at = {}, {}, None
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            _state.times = {str(k): {str(c): int(t) for c, t in v.items()}
                            for k, v in (raw.get("times") or {}).items()}
            _state.delays = {str(k): list(v) for k, v in (raw.get("delays") or {}).items()}
            _state.checked_at = raw.get("checked_at")
        except FileNotFoundError:
            pass
        except Exception as exc:
            log.warning("⏰ Drop-times file unreadable (%s); starting fresh.", exc)


def _save() -> None:
    path = store_path()
    payload = {"checked_at": _state.checked_at, "times": _state.times, "delays": _state.delays}
    with FILE_LOCK:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)


def version() -> int:
    return _state.version


SLOT_SPREAD = 30 * 60          # the last airings agree on the time within this
SLOT_AHEAD_DAYS = 70           # how far past the last listed airing we extrapolate


def weekly_slot(stamps, day: date) -> float | None:
    """When an episode on ``day`` should air, from a show's last three listed
    airings: they must fall on the same weekday at (nearly) the same time,
    ``day`` must be that weekday and come after them, within ~10 weeks."""
    last = sorted(stamps)[-3:]
    if len(last) < 3:
        return None
    ts = [datetime.fromtimestamp(x) for x in last]
    if len({t.weekday() for t in ts}) != 1:
        return None
    if day.weekday() == (ts[0].weekday() + 1) % 7:
        day -= timedelta(days=1)          # calendar day is Japan's date, a day ahead of yours
    if day.weekday() != ts[0].weekday():
        return None
    minutes = [t.hour * 60 + t.minute for t in ts]
    if (max(minutes) - min(minutes)) * 60 > SLOT_SPREAD:
        return None
    if not (ts[-1].date() < day <= ts[-1].date() + timedelta(days=SLOT_AHEAD_DAYS)):
        return None
    m = int(median(minutes))
    return datetime(day.year, day.month, day.day, m // 60, m % 60).timestamp()


def drop_for(show_id: str, codes: list[str], day: date | None = None) -> Drop | None:
    """The first of ``codes`` (raw TMDB "S1E34") with a known release time;
    failing that, with ``day``, the show's weekly slot (an estimate)."""
    if not getattr(config, "ANIME_DROP_TIMES", True):
        return None
    _ensure_loaded()
    times = _state.times.get(str(show_id)) or {}
    d = _state.delays.get(str(show_id)) or [None, 0, 0, False]
    extra = dict(delay=d[0], samples=int(d[1] or 0), dropped=int(d[2] or 0), pooled=bool(d[3]))
    for c in codes:
        if c in times:
            return Drop(airs=float(times[c]), **extra)
    if day is not None and codes and times:
        guess = weekly_slot(times.values(), day)
        if guess is not None:
            return Drop(airs=guess, estimated=True, **extra)
    return None


# ---------------------------------------------------------------------------
# Learning the delay (no network)
# ---------------------------------------------------------------------------
def learn_delays(times: dict[str, dict[str, int]], lib) -> dict[str, list]:
    """show_id -> [delay, used, dropped, pooled] from the 💾 files' times."""
    per_show: dict[str, list[float]] = {}
    for sid, codes in times.items():
        files = (lib.episodes.get(sid) or {}) if lib is not None else {}
        for c, ts in codes.items():
            if c in files:
                try:
                    per_show.setdefault(sid, []).append(float(files[c][1]) - ts)
                except (TypeError, ValueError, IndexError):
                    continue
    pooled_all = [x for xs in per_show.values() for x in xs]
    pooled = robust_delay(pooled_all)
    out = {}
    for sid in times:
        own = robust_delay(per_show.get(sid, []))
        if own[0] is not None and own[1] >= MIN_OWN_SAMPLES:
            out[sid] = [own[0], own[1], own[2], False]
        elif pooled[0] is not None and pooled[1] >= MIN_OWN_SAMPLES:
            out[sid] = [pooled[0], pooled[1], pooled[2], True]
    return out


def relearn() -> None:
    _ensure_loaded()
    try:
        from . import downloads
        lib = downloads.library() if downloads.folders() else None
    except Exception:
        lib = None
    delays = learn_delays(_state.times, lib)
    if delays != _state.delays:
        with _LOCK:
            _state.delays = delays
            _state.version += 1
        _save()


# ---------------------------------------------------------------------------
# AniList lookups (background)
# ---------------------------------------------------------------------------
def _post(query: str, variables: dict) -> dict:
    r = http.post(ANILIST_URL, json={"query": query, "variables": variables},
                  headers={"Content-Type": "application/json", "Accept": "application/json"},
                  timeout=15)
    if r.status_code == 429:                      # AniList's rate limit: wait once
        time.sleep(float(r.headers.get("Retry-After") or 60))
        r = http.post(ANILIST_URL, json={"query": query, "variables": variables}, timeout=15)
    r.raise_for_status()
    body = r.json()
    if body.get("errors"):
        raise RuntimeError(str(body["errors"][:1]))
    return body.get("data") or {}


def media_ids(name: str) -> list[int]:
    media = (_post(SEARCH_QUERY, {"q": name}).get("Page") or {}).get("media") or []
    return [int(m["id"]) for m in media if m.get("format") in _FORMATS and title_matches(name, m)]


def schedules(ids: list[int], start: int, end: int) -> list[dict]:
    out, page = [], 1
    while ids and page <= 10:
        data = (_post(SCHEDULE_QUERY, {"ids": ids, "from": start, "to": end, "page": page})
                .get("Page") or {})
        out += data.get("airingSchedules") or []
        if not (data.get("pageInfo") or {}).get("hasNextPage"):
            break
        page += 1
    return out


def airing_rows() -> list[dict]:
    """Anime on your calendar that are airing (auto-update on)."""
    from ..excel.service import load_current_data
    from ..domain.identity import row_show_id

    frame = load_current_data()
    rows = []
    if frame is None or frame.empty:
        return rows
    for _, row in frame.iterrows():
        if (str(row.get("Type", "") or "tv").strip().lower() == "tv"
                and str(row.get("Anime", "")).strip().lower() == "anime"
                and str(row.get("Updatable", "")).strip().lower() in ("yes", "true", "1")):
            try:
                tid = int(float(row.get("TMDB ID")))
            except (TypeError, ValueError):
                continue
            rows.append({"show_id": row_show_id(row), "name": str(row.get("Name", "")).strip(),
                         "tmdb_id": tid})
    return rows


def refresh(rows: list[dict] | None = None, episodes_for=None, now: float | None = None) -> int:
    """Look every airing anime up on AniList; returns how many got times."""
    _ensure_loaded()
    if episodes_for is None:
        from ..domain.episodes import get_show_episode_details as episodes_for
    rows = airing_rows() if rows is None else rows
    now = time.time() if now is None else now
    start, end = int(now - WINDOW_BACK_DAYS * 86400), int(now + WINDOW_AHEAD_DAYS * 86400)
    times: dict[str, dict[str, int]] = {}
    for row in rows:
        try:
            ids = media_ids(row["name"])
            nodes = schedules(ids, start, end) if ids else []
            codes = pair_episodes(nodes, episodes_for(row["tmdb_id"]) or [])
            if codes:
                times[row["show_id"]] = codes
        except Exception as exc:
            log.warning("⏰ AniList lookup for %s failed: %s", row.get("name"), exc)
            if row["show_id"] in _state.times:          # keep what we had
                times[row["show_id"]] = _state.times[row["show_id"]]
        time.sleep(0.8)                                  # stay well under AniList's rate limit
    with _LOCK:
        _state.times = times
        _state.checked_at = datetime.now().isoformat(timespec="seconds")
        _state.version += 1
    relearn()
    _save()
    log.info("⏰ Drop times: %d of %d airing anime matched on AniList.", len(times), len(rows))
    return len(times)


def start_thread(data_ready: threading.Event | None = None, first_delay: float = 45) -> None:
    if not getattr(config, "ANIME_DROP_TIMES", True) or _state.started:
        return
    _state.started = True

    def loop():
        if data_ready is not None:
            data_ready.wait(timeout=300)
        time.sleep(first_delay)
        last = 0.0
        while True:
            try:
                if time.time() - last >= REFRESH_HOURS * 3600:
                    refresh()
                    last = time.time()
                from . import downloads
                if downloads.version() != _state.seen_library:
                    _state.seen_library = downloads.version()
                    relearn()
            except Exception as exc:
                log.warning("⏰ Drop-times update failed: %s", exc)
            time.sleep(60)

    threading.Thread(target=loop, name="drop-times", daemon=True).start()


def reset_for_tests() -> None:
    global _state
    _state = _State()
