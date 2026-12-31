"""
Home releases: when films reach digital (rent/buy/streaming) and DVD/Blu-ray.

TMDB records every release of a film per country, typed:
3 = theatrical, 4 = digital, 5 = physical (DVD / Blu-ray / 4K), each with an
optional note ("Netflix", "4K Ultra HD / Blu-ray / DVD"). ``/discover/movie``
with ``with_release_type=4|5`` and a region finds the films whose digital or
physical date falls in a window; ``/movie/{id}/release_dates`` then gives the
exact dates and notes.

The US is used as the region: it is the market TMDB covers best (Israel's
entries are sparse and mostly digital-only).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, timedelta

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger
from .franchises import GENRE_NAMES

log = get_logger(__name__)

REGION = "US"
THEATRICAL, DIGITAL, PHYSICAL = 3, 4, 5
#: How far back "🆕 Just out" looks, and how far ahead "📅 Coming soon" looks.
DAYS_BACK = 30
DAYS_AHEAD = 120


@dataclass
class HomeRelease:
    tmdb_id: int
    title: str
    poster_path: str | None = None
    overview: str = ""
    popularity: float = 0.0
    genre_ids: tuple[int, ...] = field(default_factory=tuple)
    theatrical: date | None = None
    digital: date | None = None
    digital_note: str = ""
    physical: date | None = None
    physical_note: str = ""

    @property
    def genres(self) -> tuple[str, ...]:
        return tuple(GENRE_NAMES[g] for g in self.genre_ids if g in GENRE_NAMES)

    @property
    def poster_url(self) -> str | None:
        return f"https://image.tmdb.org/t/p/w342{self.poster_path}" if self.poster_path else None

    def dates(self, formats=("digital", "physical")) -> list[date]:
        return sorted(d for d in (self.digital if "digital" in formats else None,
                                  self.physical if "physical" in formats else None) if d)

    def calendar_date(self, today: date, formats=("digital", "physical")) -> date | None:
        """The date ➕ puts on the calendar: the next home release still to
        come, or (when all are past) the most recent one."""
        dates = self.dates(formats)
        upcoming = [d for d in dates if d >= today]
        return upcoming[0] if upcoming else (dates[-1] if dates else None)


def _parse(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


@ttl_cache(ttl=12 * 3600, stale=7 * 24 * 3600)
def release_dates(tmdb_id: int) -> dict:
    """``{'theatrical': date, 'digital': (date, note), 'physical': (date, note)}``
    for :data:`REGION`, earliest of each type. Missing types are absent."""
    data = http.get_json(f"{config.TMDB_API_BASE}/movie/{tmdb_id}/release_dates",
                         params={"api_key": config.TMDB_API_KEY}) or {}
    country = next((c for c in data.get("results") or [] if c.get("iso_3166_1") == REGION), None)
    found: dict = {}
    for entry in (country or {}).get("release_dates") or []:
        kind = {THEATRICAL: "theatrical", DIGITAL: "digital", PHYSICAL: "physical"}.get(entry.get("type"))
        when = _parse(entry.get("release_date"))
        if not kind or not when:
            continue
        note = str(entry.get("note") or "").strip()
        current = found.get(kind)
        current_date = current if kind == "theatrical" else (current[0] if current else None)
        if current_date is None or when < current_date:
            found[kind] = when if kind == "theatrical" else (when, note)
    return found


def _discover(today: date, pages: int) -> list[dict]:
    params = {
        "api_key": config.TMDB_API_KEY,
        "region": REGION,
        "with_release_type": f"{DIGITAL}|{PHYSICAL}",
        "release_date.gte": (today - timedelta(days=DAYS_BACK)).isoformat(),
        "release_date.lte": (today + timedelta(days=DAYS_AHEAD)).isoformat(),
        "sort_by": "popularity.desc",
        "language": "en-US",
        "include_adult": "false",
    }

    def page(n):
        return (http.get_json(f"{config.TMDB_API_BASE}/discover/movie", params={**params, "page": n})
                or {}).get("results") or []

    with ThreadPoolExecutor(max_workers=pages) as pool:
        return [r for batch in pool.map(page, range(1, pages + 1)) for r in batch]


@ttl_cache(ttl=3600, stale=24 * 3600)
def fetch_home_releases(today: date | None = None, pages: int = 3) -> list[HomeRelease]:
    """Popular films with a digital or physical US release in the window
    (``DAYS_BACK`` ago to ``DAYS_AHEAD`` ahead), most popular first."""
    today = today or date.today()
    try:
        payloads = _discover(today, pages)
    except Exception as exc:
        log.warning("Home releases discover failed: %s", exc)
        return []

    seen, unique = set(), []
    for p in payloads:
        if p.get("id") and p["id"] not in seen and p.get("poster_path"):
            seen.add(p["id"])
            unique.append(p)

    def details(p):
        try:
            return p, release_dates(int(p["id"]))
        except Exception as exc:
            log.warning("Release dates failed for %s: %s", p.get("id"), exc)
            return p, {}

    with ThreadPoolExecutor(max_workers=12) as pool:
        resolved = list(pool.map(details, unique))

    lo, hi = today - timedelta(days=DAYS_BACK), today + timedelta(days=DAYS_AHEAD)
    out = []
    for p, found in resolved:
        digital = found.get("digital")
        physical = found.get("physical")
        movie = HomeRelease(
            tmdb_id=int(p["id"]),
            title=str(p.get("title") or "").strip(),
            poster_path=p.get("poster_path"),
            overview=str(p.get("overview") or ""),
            popularity=float(p.get("popularity") or 0.0),
            genre_ids=tuple(g for g in p.get("genre_ids") or [] if isinstance(g, int)),
            theatrical=found.get("theatrical"),
            digital=digital[0] if digital else None,
            digital_note=digital[1] if digital else "",
            physical=physical[0] if physical else None,
            physical_note=physical[1] if physical else "",
        )
        # discover matches any digital/physical date in the window; keep the
        # film only when one of the dates we show really is in it.
        if movie.title and any(lo <= d <= hi for d in movie.dates()):
            out.append(movie)
    return out


def select(movies: list[HomeRelease], selected: list[str] | None, today: date,
           query: str = "") -> list[tuple[HomeRelease, date]]:
    """Apply the widget's buttons; returns ``(film, the date that matched)``.

    Two groups of buttons, each OR-ed:
    when   — ``upcoming`` (📅 coming soon), ``recent`` (🆕 just out). At least
             one must be lit: none gives no rows (it used to mean "both", so
             turning every button off still listed everything).
    format — ``digital`` (💻), ``physical`` (📀 DVD / Blu-ray). Optional
             narrowing: none lit means both formats, so 📅 alone shows all
             coming-soon releases.
    Sorted by that date: just-out first (oldest to newest), then coming soon.
    """
    selected = set(selected or [])
    periods = {"upcoming", "recent"} & selected
    formats = tuple(sorted({"digital", "physical"} & selected)) or ("digital", "physical")
    if not periods:
        return []
    lo, hi = today - timedelta(days=DAYS_BACK), today + timedelta(days=DAYS_AHEAD)
    query = query.strip().lower()

    rows = []
    for movie in movies:
        if query and query not in movie.title.lower():
            continue
        matches = [d for d in movie.dates(formats) if lo <= d <= hi and
                   (("upcoming" in periods and d >= today) or ("recent" in periods and d < today))]
        if matches:
            # The next one still to come wins; else the latest that passed.
            upcoming = [d for d in matches if d >= today]
            rows.append((movie, upcoming[0] if upcoming else matches[-1]))
    rows.sort(key=lambda r: (r[1], -r[0].popularity))
    return rows


def home_release_entry_name(title: str) -> str:
    """Calendar name for a home-release row, kept apart from the cinema row."""
    return f"{title} (Home Release)"
