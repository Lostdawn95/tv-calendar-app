"""🇮🇱 Release dates in Israel, from Planet cinemas (planetcinema.co.il).

Planet's website loads its film lists from public JSON feeds; three are read
(in English, to match your titles), all at once, every few hours:

* ``films/until/<date>``: every film with screenings booked (now showing and
  advance sales), each with its Israeli ``releaseDate``;
* ``coming-soon`` and ``now-playing``: the poster lists, with ``dateStarted``.

A title can appear several times: the Russian-dubbed copy ("Dune: Part
Three RU"), a 3D / IMAX copy, a later re-release ("Spider-Man: Brand New Day
RE", "Star Wars (50 anniversary)"). Version tags are stripped and the earliest
date of the film itself wins; re-releases are skipped, so a film never shows
its anniversary screening as its release.

:func:`israel_release` matches a film by its title (and the year, so a remake
or an old film with the same name doesn't borrow the date). No date at Planet
→ ``None``, and nothing is shown.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .. import config
from ..infra import http
from ..infra.cache import ttl_cache
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

SITE = "https://www.planetcinema.co.il"
API = f"{SITE}/il/data-api-service/v1"
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/124 Safari/537.36",
            "Accept": "application/json, text/plain, */*"}


@dataclass(frozen=True)
class PlanetFilm:
    title: str          # as Planet lists it
    day: date           # release in Israel
    url: str = ""       # the film's Planet page (showtimes, tickets)
    poster: str = ""

    @property
    def label(self) -> str:
        """``Thu, Dec 17`` (``Dec 17, 2027`` when not this year or next few months)."""
        today = date.today()
        if self.day.year == today.year or 0 <= (self.day - today).days <= 200:
            return f"{self.day:%a}, {self.day:%b} {self.day.day}"
        return f"{self.day:%b} {self.day.day}, {self.day.year}"

    @property
    def tip(self) -> str:
        today = date.today()
        when = f"{self.day:%A}, {self.day:%B} {self.day.day} {self.day.year}"
        verb = "In Israeli cinemas since" if self.day <= today else "In Israeli cinemas from"
        return f"{verb} {when} (Planet)"


#: Re-releases: not the film's own release.
_RERELEASE = re.compile(r"\b(re|re-?release|anniversary|annniversary|anniversery|remaster(ed)?|restored|"
                        r"\d+(st|nd|rd|th)? ?(years?|anniv\w*))\b|\(\s*\d+\s*(years?|anniv\w*)\s*\)", re.I)
#: Version tags at the end of a Planet title: dubbing, format.
_TAGS = re.compile(r"(?:[\s\-–]+(?:ru|he|heb|en|eng|ar|fr|es|de|it|ua|dub|dubbed|sub|subbed|3d|2d|4dx|imax|"
                   r"screenx|vip|atmos|hfr|ov|original|marathon))+\s*$", re.I)


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").casefold().replace("&", " and ")
    text = re.sub(r"[’'`]", "", text)
    text = re.sub(r"[^\w]+", " ", text).strip()
    return re.sub(r"^(the|a|an) ", "", text)


def keys_for(title: str) -> list[str]:
    """Match keys for a title: the whole, without a "(…)" part, and the "(…)" part."""
    base = _TAGS.sub("", (title or "").strip())
    out = [_plain(base)]
    m = re.search(r"\(([^)]*)\)", base)
    if m:
        out += [_plain(base[:m.start()] + base[m.end():]), _plain(m.group(1))]
    return [k for k in dict.fromkeys(out) if len(k) >= 2]


def is_rerelease(title: str) -> bool:
    return bool(_RERELEASE.search(title or ""))


def _day(value) -> date | None:
    try:
        return datetime.fromisoformat(str(value)[:19]).date()
    except (TypeError, ValueError):
        return None


def _get(path: str) -> dict:
    resp = http.get(f"{API}/{path}", headers=_HEADERS, timeout=15)
    resp.raise_for_status()
    return resp.json().get("body") or {}


def parse_films(body: dict) -> list[PlanetFilm]:
    return [PlanetFilm(str(f.get("name") or "").strip(), d, str(f.get("link") or ""), str(f.get("posterLink") or ""))
            for f in body.get("films") or [] if (d := _day(f.get("releaseDate"))) and f.get("name")]


def parse_posters(body: dict) -> list[PlanetFilm]:
    return [PlanetFilm(str(p.get("featureTitle") or "").strip(), d, str(p.get("url") or ""), str(p.get("posterSrc") or ""))
            for p in body.get("posters") or [] if (d := _day(p.get("dateStarted"))) and p.get("featureTitle")]


def build_index(films: list[PlanetFilm]) -> dict[str, PlanetFilm]:
    """Match key → the film's earliest Israeli date (re-releases left out)."""
    index: dict[str, PlanetFilm] = {}
    for f in films:
        if is_rerelease(f.title):
            continue
        for k in keys_for(f.title):
            if k not in index or f.day < index[k].day:
                index[k] = f
    return index


@ttl_cache(ttl=6 * 3600, copy_result=False, stale=24 * 3600)
def fetch_index() -> dict[str, PlanetFilm]:
    """Planet's three lists, indexed. Raises when none of them answered (so a
    failure isn't remembered as 'no dates')."""
    until = (date.today() + timedelta(days=730)).isoformat()
    films: list[PlanetFilm] = []
    errors = []
    for path, parse in ((f"quickbook/10100/films/until/{until}?attr=&lang=en_GB", parse_films),
                        ("feed/10100/byName/coming-soon?lang=en_GB", parse_posters),
                        ("feed/10100/byName/now-playing?lang=en_GB", parse_posters)):
        try:
            films += parse(_get(path))
        except Exception as exc:
            errors.append(exc)
            log.warning("🇮🇱 Planet list %s failed: %s", path.split("?")[0], exc)
    if len(errors) == 3:
        raise RuntimeError(f"Planet didn't answer: {errors[0]}")
    index = build_index(films)
    log.info("🇮🇱 Planet: %d Israeli release dates.", len({f.title for f in index.values()}))
    return index


def israel_release(title: str, year: int | None = None, *alt_titles: str) -> PlanetFilm | None:
    """The film's release at Planet, or ``None``. ``year``: the film's own
    (TMDB) year; a Planet date more than a year away from it is another film."""
    if not getattr(config, "PLANET_DATES", True) or not title:
        return None
    try:
        index = fetch_index()
    except Exception:
        return None
    for name in (title, *alt_titles):
        for k in keys_for(name):
            f = index.get(k)
            if f is not None and (not year or abs(f.day.year - int(year)) <= 1):
                return f
    return None
