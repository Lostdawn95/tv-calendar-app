"""Forgiving title matching for the 🍿 Watch Planner and 🍥 Filler Guide boxes.

What "smart" means here:

* accents and punctuation don't matter: "shippuden" finds "Shippūden",
  "spiderman" finds "Spider-Man";
* words can be partial ("nar" -> Naruto) and in any order;
* small typos are forgiven ("shuppiden" -> Shippuden, "frieran" -> Frieren);
* every word you type has to match something, so "naruto" finds Naruto and
  Naruto Shippūden but not One Piece;
* the closest titles come first: an exact title, then titles that start with
  what you typed, then the rest, with shorter titles ahead of longer ones.

Pure functions, no network.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Callable, Iterable, Sequence, TypeVar

T = TypeVar("T")

#: Words too common to count as a match on their own.
_FILLERS = {"the", "a", "an", "of", "and", "no", "to", "in", "wa", "ga"}
#: How alike two words must be to count as a typo of each other.
TYPO_RATIO = 0.75


#: Collection words: "Naruto Films" / "Naruto OVAs" rank below the series
#: itself unless you typed one of these.
_EXTRAS = {"film", "ova", "special"}     # as :func:`tokens` spells them


def normalise(text: str) -> str:
    text = re.sub(r"['’‘`]", "", str(text or "")).replace("×", " x ")   # Hunter × Hunter
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


#: Words that mean the same thing in titles ("Naruto movie" -> "Naruto Films").
_SAME = {"films": "film", "movie": "film", "movies": "film", "ovas": "ova", "oad": "ova",
         "oads": "ova", "specials": "special"}


def tokens(text: str) -> list[str]:
    return [_SAME.get(w, w) for w in normalise(text).split()]


def _word_score(q: str, words: Sequence[str]) -> float:
    best = 0.0
    for w in words:
        if w == q:
            return 3.0
        if len(q) >= 2 and w.startswith(q):
            best = max(best, 2.0)
        elif len(q) >= 4 and len(w) >= 4:
            ratio = SequenceMatcher(None, q, w).ratio()
            if ratio >= TYPO_RATIO:
                best = max(best, 1.5 * ratio)
    return best


def mostly_latin(name: str) -> bool:
    """False for names mostly in another script. "劇場版 NARUTO-ナルト-" would
    otherwise shrink to just "naruto" and pass as an exact match."""
    letters = [c for c in str(name or "") if c.isalpha()]
    if not letters:
        return False
    latin = sum(1 for c in letters if unicodedata.normalize("NFKD", c)[0].isascii())
    return latin / len(letters) >= 0.6


def score(query: str, names: Iterable[str]) -> float:
    """How well ``query`` matches the best of ``names`` (0 = not at all)."""
    q_words = tokens(query)
    if not q_words:
        return 0.0
    q_joined = "".join(q_words)
    best = 0.0
    for name in names:
        if not mostly_latin(name):
            continue
        words = tokens(name)
        if not words:
            continue
        joined = "".join(words)
        total = 0.0
        ok = True
        for q in q_words:
            s = _word_score(q, words)
            if s == 0 and q not in _FILLERS:
                ok = False
                break
            total += s
        if not ok:
            # "spiderman" vs "spider man": compare without the spaces.
            if len(q_joined) >= 4 and q_joined in joined:
                total = 2.0 * len(q_words)
            else:
                continue
        if joined == q_joined:
            total += 5
        elif joined.startswith(q_joined):
            total += 2
        elif q_joined in joined:
            total += 1
        total -= 0.15 * max(0, len(words) - len(q_words))   # closer length first
        if (set(words) & _EXTRAS) and not (set(q_words) & _EXTRAS):
            total -= 0.6                                       # the series before its films
        total = max(total, 0.01)                               # matched: never drop it
        best = max(best, total)
    return max(best, 0.0) if best else 0.0


def rank(query: str, items: Iterable[T], names: Callable[[T], Iterable[str]],
         limit: int | None = None, bonus: Callable[[T], float] | None = None) -> list[T]:
    """``items`` that match ``query``, best first (ties keep their order)."""
    scored = []
    for i, item in enumerate(items):
        s = score(query, names(item))
        if s <= 0:
            continue
        if bonus is not None:
            s += bonus(item)
        scored.append((-s, i, item))
    scored.sort(key=lambda t: (t[0], t[1]))
    out = [item for _, _, item in scored]
    return out[:limit] if limit else out


def fallback_queries(query: str) -> list[str]:
    """Extra, looser searches for when a site's own search finds too little:
    each longer word on its own (longest first), so "naruto shuppiden" still
    reaches Naruto Shippūden through "naruto"."""
    words = [w for w in tokens(query) if len(w) >= 4 and w not in _FILLERS]
    if len(words) < 2:
        return []
    return sorted(dict.fromkeys(words), key=len, reverse=True)[:2]
