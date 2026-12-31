"""💾 Match video files on disk to the shows and movies you track.

Pure logic, no disk or network: :mod:`tv_calendar.sync.downloads` does the
walking and fetching and hands the results in here.

* A title is known by several names (your row's name, TMDB's name, TMDB's
  alternative titles such as romaji "Shingeki no Kyojin"). Each becomes a
  *key*: lower-case words joined without spaces, minus "the"/"and"/accents/
  punctuation and a trailing year, so "The.Office.US", "The Office (US)" and
  "the office us" all meet.
* Episode numbers are turned into TMDB's own (season, episode): a file's
  ``S02E05`` may be the app's split-season numbering (``Inferred``), and an
  anime file's absolute "- 172" is the 172nd episode in TMDB order.
* Movies match by name, and by year when both sides know it (so a remake
  isn't taken for the original).
"""
from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Iterable, Sequence

from .media_names import EPISODE, MOVIE, Parsed
from .smart_search import mostly_latin, normalise

_DROP = {"the", "a", "an", "and"}
_COUNTRIES = {"us", "uk", "au", "nz", "ca", "jp", "kr"}


def title_key(name: str) -> str:
    words = [w for w in normalise(name).split() if w not in _DROP]
    while len(words) > 1 and len(words[-1]) == 4 and words[-1].isdigit() and words[-1][:2] in ("19", "20"):
        words.pop()
    return "".join(words)


def name_keys(name: str) -> set[str]:
    """Keys for one name, plus its forms without a bracket or a country tag."""
    name = str(name or "").strip()
    if not name or not mostly_latin(name):
        return set()
    keys = {title_key(name)}
    plain = re.sub(r"\s*[\[(][^\])]*[\])]\s*", " ", name).strip()
    if plain and plain != name:
        keys.add(title_key(plain))
    words = normalise(plain or name).split()
    if len(words) > 1 and words[-1] in _COUNTRIES:
        keys.add(title_key(" ".join(words[:-1])))
    return {k for k in keys if len(k) >= 2}


def file_keys(title: str) -> list[str]:
    """Keys to try for a file's title, closest first."""
    out = [title_key(title)]
    words = normalise(title).split()
    if len(words) > 1 and words[-1] in _COUNTRIES:
        out.append(title_key(" ".join(words[:-1])))
    return [k for k in dict.fromkeys(out) if k]


@dataclass(frozen=True)
class Title:
    show_id: str
    kind: str                       # "tv" | "movie"
    names: tuple[str, ...]
    year: int | None = None


def code(season: int, episode: int) -> str:
    return f"S{int(season)}E{int(episode)}"


def _int(v) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


@dataclass
class EpisodeMap:
    """TMDB's episode list, ready to translate a file's numbers."""
    raw: set[tuple[int, int]] = field(default_factory=set)
    inferred: dict[tuple[int, int], tuple[int, int]] = field(default_factory=dict)
    ordered: list[tuple[int, int]] = field(default_factory=list)

    def aliases(self, raw: tuple[int, int], parsed: Parsed) -> set[tuple[int, int]]:
        """Other numbers the same episode goes by (the app's split-season
        numbering, the file's own S/E): the calendar may use either. Never one
        that is a real TMDB episode of its own."""
        out = {inf for inf, r in self.inferred.items() if r == raw}
        if parsed.absolute is None and len(parsed.episodes) == 1:
            out.add((parsed.season or 1, parsed.episodes[0]))
        return {a for a in out if a != raw and a not in self.raw}

    @classmethod
    def from_episodes(cls, episodes: Iterable[dict]) -> "EpisodeMap":
        m = cls()
        for ep in episodes or []:
            s, e = _int(ep.get("Season")), _int(ep.get("Episode"))
            if s is None or e is None or s <= 0:
                continue
            m.raw.add((s, e))
            i_s, i_e = _int(ep.get("Inferred Season")), _int(ep.get("Inferred Episode"))
            if i_s is not None and i_e is not None and (i_s, i_e) != (s, e):
                m.inferred[(i_s, i_e)] = (s, e)
        m.ordered = sorted(m.raw)
        return m

    def translate(self, parsed: Parsed) -> list[tuple[int, int]]:
        if parsed.absolute is not None:
            n = parsed.absolute
            if self.ordered and 1 <= n <= len(self.ordered):
                return [self.ordered[n - 1]]
            if self.ordered and (1, n) in self.raw:
                return [(1, n)]
            return []
        out = []
        for e in parsed.episodes:
            pair = (parsed.season or 1, e)
            if pair in self.raw:
                out.append(pair)
            elif pair in self.inferred:
                out.append(self.inferred[pair])
            else:
                out.append(pair)       # not on TMDB yet (or TMDB numbers it differently)
        return out


@dataclass
class Library:
    """What's on disk, per title."""
    episodes: dict[str, dict[str, list]] = field(default_factory=dict)   # sid -> code -> [path, mtime]
    movies: dict[str, list] = field(default_factory=dict)                # sid -> [path, mtime]
    unmatched: list[list] = field(default_factory=list)                  # [[title, files], ...]
    files: int = 0
    matched: int = 0
    aliases: dict[str, dict[str, str]] = field(default_factory=dict)     # sid -> other code -> code

    def has(self, show_id: str, season, episode) -> bool:
        s, e = _int(season), _int(episode)
        if s is None or e is None:
            return False
        c = code(s, e)
        return c in self.episodes.get(str(show_id), {}) or c in self.aliases.get(str(show_id), {})

    def shown(self, show_id: str, c: str) -> str:
        """The code as the calendar shows it (an alias such as the app's
        split-season "S2E9" for TMDB's "S1E34"), else ``c`` itself."""
        for alt, target in self.aliases.get(str(show_id), {}).items():
            if target == c:
                return alt
        return c

    def has_movie(self, show_id: str) -> bool:
        return str(show_id) in self.movies

    def count(self, show_id: str) -> int:
        return len(self.episodes.get(str(show_id), {})) or (1 if str(show_id) in self.movies else 0)

    def recent(self, limit: int = 8) -> list[tuple[float, str, str, str]]:
        """(mtime, show_id, code or "", path), newest first."""
        items = [(float(m), sid, c, p) for sid, eps in self.episodes.items() for c, (p, m) in eps.items()]
        items += [(float(m), sid, "", p) for sid, (p, m) in self.movies.items()]
        items.sort(reverse=True)
        return items[:limit]

    def to_json(self) -> dict:
        return {"episodes": self.episodes, "movies": self.movies, "unmatched": self.unmatched,
                "files": self.files, "matched": self.matched, "aliases": self.aliases}

    @classmethod
    def from_json(cls, raw: dict | None) -> "Library":
        raw = raw or {}
        try:
            return cls(episodes={str(k): {str(c): list(v) for c, v in (eps or {}).items()}
                                 for k, eps in (raw.get("episodes") or {}).items()},
                       movies={str(k): list(v) for k, v in (raw.get("movies") or {}).items()},
                       unmatched=[list(x) for x in raw.get("unmatched") or []],
                       files=int(raw.get("files") or 0), matched=int(raw.get("matched") or 0),
                       aliases={str(k): {str(a): str(c) for a, c in (v or {}).items()}
                                for k, v in (raw.get("aliases") or {}).items()})
        except (TypeError, ValueError, AttributeError):
            return cls()


class Matcher:
    def __init__(self, titles: Sequence[Title]):
        self.index: dict[tuple[str, str], list[Title]] = {}
        for t in titles:
            for name in t.names:
                for key in name_keys(name):
                    bucket = self.index.setdefault((t.kind, key), [])
                    if t not in bucket:
                        bucket.append(t)
        self._cache: dict[tuple, Title | None] = {}

    def find(self, parsed: Parsed) -> Title | None:
        kind = "tv" if parsed.kind == EPISODE else "movie"
        memo = (kind, parsed.title.lower(), parsed.year)
        if memo in self._cache:
            return self._cache[memo]
        found = None
        for key in file_keys(parsed.title):
            candidates = self.index.get((kind, key))
            if not candidates:
                continue
            if kind == "movie":
                found = _best_movie(candidates, parsed.year)
            else:
                found = candidates[0]
            if found:
                break
        self._cache[memo] = found
        return found


def _best_movie(candidates: list[Title], year: int | None) -> Title | None:
    if year is None:
        return candidates[0]
    known = [t for t in candidates if t.year]
    close = [t for t in known if abs(t.year - year) <= 1]
    if close:
        return min(close, key=lambda t: abs(t.year - year))
    unknown = [t for t in candidates if not t.year]
    return unknown[0] if unknown else None


def build_library(files: Iterable[tuple[str, float, Parsed | None]], titles: Sequence[Title],
                  episodes_for: Callable[[Title], Iterable[dict]], unmatched_limit: int = 30) -> Library:
    """``files`` are (path, mtime, parsed); ``episodes_for(title)`` gives TMDB's
    episode list for a show (only asked for shows that have files)."""
    matcher = Matcher(titles)
    lib = Library()
    maps: dict[str, EpisodeMap] = {}
    misses: Counter = Counter()
    for path, mtime, parsed in files:
        lib.files += 1
        if parsed is None:
            continue
        title = matcher.find(parsed)
        if title is None:
            misses[parsed.title.strip()] += 1
            continue
        if parsed.kind == MOVIE:
            lib.matched += 1
            prev = lib.movies.get(title.show_id)
            if prev is None or mtime > prev[1]:
                lib.movies[title.show_id] = [path, mtime]
            continue
        if title.show_id not in maps:
            try:
                maps[title.show_id] = EpisodeMap.from_episodes(episodes_for(title))
            except Exception:
                maps[title.show_id] = EpisodeMap()
        pairs = maps[title.show_id].translate(parsed)
        if not pairs:
            misses[f"{parsed.title.strip()} (episode {parsed.absolute})"] += 1
            continue
        lib.matched += 1
        eps = lib.episodes.setdefault(title.show_id, {})
        for s, e in pairs:
            c = code(s, e)
            if c not in eps or mtime > eps[c][1]:
                eps[c] = [path, mtime]
            for alt in maps[title.show_id].aliases((s, e), parsed):
                lib.aliases.setdefault(title.show_id, {})[code(*alt)] = c
    lib.unmatched = [[t, n] for t, n in misses.most_common(unmatched_limit)]
    return lib


@dataclass(frozen=True)
class Waiting:
    """Out, not watched, and not in your folders yet."""
    show_id: str
    name: str
    label: str          # "S02E05" (as the calendar shows it) or "" for a movie
    aired: object       # date

    @property
    def kind(self) -> str:
        return "tv" if self.label else "movie"


def _shown(ep: dict) -> str:
    s = _int(ep.get("Inferred Season")) or _int(ep.get("Season")) or 1
    e = _int(ep.get("Inferred Episode")) or _int(ep.get("Episode")) or 0
    return f"S{s:02d}E{e:02d}"


def missing_episodes(show_id: str, name: str, episodes: Iterable[dict], watched: set[str],
                     lib: Library, today, days: int = 21) -> list[Waiting]:
    """Episodes that aired in the last ``days`` days, aren't ticked on the
    calendar and aren't on disk."""
    from datetime import date as _date, timedelta

    from .planner import _ticked

    since = today - timedelta(days=days)
    out = []
    for ep in episodes or []:
        try:
            air = _date.fromisoformat(str(ep.get("Air Date"))[:10])
        except ValueError:
            continue
        s, e = _int(ep.get("Season")), _int(ep.get("Episode"))
        if not s or s <= 0 or e is None or not (since <= air <= today):
            continue
        if _ticked(air, watched) or lib.has(show_id, s, e):
            continue
        out.append(Waiting(show_id, name, _shown(ep), air))
    return out


def pretty_path(path: str, root: str = "") -> str:
    """The path below its library folder, for display."""
    try:
        rel = os.path.relpath(path, root) if root else path
    except ValueError:
        rel = path
    return rel if not rel.startswith("..") else path
