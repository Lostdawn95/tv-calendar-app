"""Read a video file's name (and its folders) as an episode or a movie.

Handles the usual release styles::

    The.Boys.S05E03.1080p.WEB.h264-GRP.mkv           -> The Boys, S5 E3
    Show.Name.S01E01E02.mkv / S01E01-E02              -> two episodes
    show name 1x05.mkv                                -> S1 E5
    [SubsPlease] Black Clover - 172 (1080p) [A1B2].mkv -> Black Clover, episode 172 (absolute)
    [Erai-raws] Dandadan S2 - 05 [1080p].mkv          -> Dandadan, S2 E5
    Project.Hail.Mary.2026.2160p.WEB-DL.mkv           -> Project Hail Mary (2026), a movie
    Dune Part Three (2026)/movie.mkv                  -> from the folder name

When the file name has only the numbers ("S02E05.mkv", "Episode 5.mkv"),
the show's name is taken from the nearest folder that isn't a season folder.

Pure functions: no disk access.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PureWindowsPath

VIDEO_EXTS = frozenset({".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".m2ts",
                        ".webm", ".flv", ".mpg", ".mpeg", ".divx", ".ogm", ".rmvb", ".vob"})

EPISODE, MOVIE = "episode", "movie"


@dataclass(frozen=True)
class Parsed:
    kind: str                       # EPISODE | MOVIE
    title: str                      # as found, cleaned of dots/underscores
    season: int | None = None       # None with an absolute number
    episodes: tuple[int, ...] = ()
    absolute: int | None = None     # anime-style "Show - 172"
    year: int | None = None


_GROUP = re.compile(r"^\s*(\[[^\]]*\]\s*|\([^)]*\)\s*)+")          # [SubsPlease] at the start
_TAGS = re.compile(r"[\[(][^\])]*[\])]")                         # [1080p] (WEB) [ABCD1234]
_SEP = re.compile(r"[._]+")
_SXE = re.compile(r"\bS(\d{1,2})\s?E(\d{1,4})((?:\s?-?\s?E\d{1,4})*)\b", re.I)
_SXE_MORE = re.compile(r"E(\d{1,4})", re.I)
_NXN = re.compile(r"\b(\d{1,2})x(\d{1,3})\b", re.I)
_SEASON_DASH = re.compile(r"\bS(?:eason\s?)?(\d{1,2})\s+-\s+(\d{1,4})(?:v\d)?\b", re.I)
_ABSOLUTE = re.compile(r"\s-\s(\d{1,4})(?:v\d)?(?=\s|$)")
_EP_WORD = re.compile(r"\b(?:Episode|Ep)\s?(\d{1,4})\b", re.I)
_YEAR = re.compile(r"(?<!\d)(19[2-9]\d|20[0-4]\d)(?!\d)")
_QUALITY = re.compile(
    r"\b(2160p|1080p|720p|480p|4k|uhd|web[- ]?dl|webrip|web|bluray|blu[- ]?ray|bdrip|brrip|hdtv|"
    r"dvdrip|remux|x264|x265|h ?264|h ?265|hevc|10bit|hdr|dv|atmos|ddp?5 ?1|aac|proper|repack|"
    r"extended|unrated|imax|multi|dubbed|subbed)\b", re.I)
_SEASON_DIR = re.compile(r"^(season|series|s)\s?\d{1,2}$|^specials?$|^(extras?|featurettes?)$", re.I)


def _clean(text: str) -> str:
    text = _SEP.sub(" ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" -–—")


_BRACKET_YEAR = re.compile(r"[\[(]((?:19|20)\d{2})[\])]")


def _strip_tags(stem: str) -> str:
    """Drop [group]/(1080p) tags, but keep a bracketed year: "Dune (2026)"."""
    stem = _BRACKET_YEAR.sub(r" \1 ", stem)
    return _TAGS.sub(" ", _GROUP.sub("", stem))


def _show_title(text: str, index: int) -> str:
    """The text before the episode marker, minus a trailing year ("Show 2024 S01E02")."""
    title = _clean(text[:index])
    m = re.search(r"\s(19|20)\d{2}$", title)
    if m and len(title) > 5:
        title = title[:m.start()]
    return _clean(title)


def _folder_title(parents: tuple[str, ...]) -> str:
    for name in reversed(parents):
        cleaned = _clean(_strip_tags(name))
        if cleaned and not _SEASON_DIR.match(cleaned):
            return cleaned
    return ""


def parse_name(stem: str, parents: tuple[str, ...] = ()) -> Parsed | None:
    """``stem`` is the file name without its extension; ``parents`` the folder
    names above it, outermost first."""
    raw = _strip_tags(stem)
    text = _clean(raw)
    if not text:
        return None

    m = _SXE.search(text)
    if m:
        eps = [int(m.group(2))] + [int(e) for e in _SXE_MORE.findall(m.group(3) or "")]
        if len(eps) == 2 and "-" in (m.group(3) or "") and eps[1] > eps[0]:
            eps = list(range(eps[0], eps[1] + 1))
        title = _show_title(text, m.start()) or _folder_title(parents)
        return Parsed(EPISODE, title, int(m.group(1)), tuple(eps)) if title else None

    m = _SEASON_DASH.search(text)
    if m:
        title = _show_title(text, m.start()) or _folder_title(parents)
        return Parsed(EPISODE, title, int(m.group(1)), (int(m.group(2)),)) if title else None

    m = _NXN.search(text)
    if m and not _QUALITY.search(m.group(0)):
        title = _show_title(text, m.start()) or _folder_title(parents)
        return Parsed(EPISODE, title, int(m.group(1)), (int(m.group(2)),)) if title else None

    m = _ABSOLUTE.search(" " + _clean(raw) + " ")
    if m:
        number = int(m.group(1))
        before = _clean((" " + _clean(raw))[:m.start()])
        if before and not _YEAR.fullmatch(str(number)):
            return Parsed(EPISODE, _show_title(before, len(before)), None, (number,), absolute=number)

    m = _EP_WORD.search(text)
    if m:
        title = _show_title(text, m.start()) or _folder_title(parents)
        if title:
            return Parsed(EPISODE, title, None, (int(m.group(1)),), absolute=int(m.group(1)))

    # A movie: "Title Year quality..." (the last plausible year wins: "2001 A Space Odyssey 1968").
    years = list(_YEAR.finditer(text))
    q = _QUALITY.search(text)
    for y in reversed(years):
        if y.start() == 0:
            continue
        if q and y.start() > q.start():
            continue
        title = _clean(text[:y.start()])
        if title:
            return Parsed(MOVIE, title, year=int(y.group(1)))
    if q and q.start() > 0:
        return Parsed(MOVIE, _clean(text[:q.start()]))
    # Nothing in the name: a generic file inside a "Movie (2026)" folder.
    if parents:
        folder = parse_name(parents[-1]) if not _SEASON_DIR.match(_clean(parents[-1])) else None
        if folder and folder.kind == MOVIE and folder.year:
            return folder
    return None


def parse_path(path: str, root: str = "") -> Parsed | None:
    """Parse a full path; folders between ``root`` and the file give context."""
    p = PureWindowsPath(path)
    if p.suffix.lower() not in VIDEO_EXTS:
        return None
    parts = p.parts[:-1]
    if root:
        root_parts = PureWindowsPath(root).parts
        if tuple(x.lower() for x in parts[:len(root_parts)]) == tuple(x.lower() for x in root_parts):
            parts = parts[len(root_parts):]
    return parse_name(p.stem, tuple(parts[-3:]))


def is_sample(path: str, size: int | None = None) -> bool:
    """Release samples / trailers riding along in a download folder."""
    name = PureWindowsPath(path).stem.lower()
    if re.search(r"(^|[ ._\-\[(])(sample|trailer|teaser)([ ._\-\])]|$)", name):
        return True
    return size is not None and 0 < size < 20 * 1024 * 1024 and "sample" in path.lower()
