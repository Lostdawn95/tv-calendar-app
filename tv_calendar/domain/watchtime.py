from __future__ import annotations

"""Watch-time math: episode count and runtime in, a clean total out.

Deliberately not per-episode precision. TMDB's per-episode runtime endpoint
would mean one HTTP call per episode — fine for a 24-episode season, ruinous
for something like One Piece at 1000+. This instead uses the show's own
*average* episode runtime (one call, already fetched by
``api.tmdb.get_media_profile``) times the episode count, which is the same
approximation every "total watch time" figure you'll find anywhere online
uses. Filler minutes are computed at that same average rate, since the filler
list gives episode *numbers*, never individual durations.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class WatchTime:
    """One title's total runtime, and optionally its filler share."""

    total_episodes: int
    total_minutes: int
    minutes_per_episode: float
    filler_episodes: int | None = None
    filler_minutes: int | None = None

    @property
    def has_filler_data(self) -> bool:
        return self.filler_episodes is not None

    @property
    def canon_episodes(self) -> int | None:
        if self.filler_episodes is None:
            return None
        return max(0, self.total_episodes - self.filler_episodes)

    @property
    def filler_share(self) -> float | None:
        if not self.has_filler_data or self.total_episodes <= 0:
            return None
        return self.filler_episodes / self.total_episodes


def split_hm(total_minutes: int | float) -> tuple[int, int]:
    """``725`` -> ``(12, 5)``. Used where hours and minutes need independent
    styling (a big hour number, a smaller minute suffix) rather than one
    formatted string — :func:`format_hm` covers the plain-string case."""
    total_minutes = max(0, round(total_minutes))
    return divmod(total_minutes, 60)


def format_hm(total_minutes: int | float) -> str:
    """``725`` -> ``"12h 05m"``. Minutes zero-padded so a run of these lines
    up in a column; hours are not, since three-digit totals are common for
    long-running anime and padding them would just add noise."""
    total_minutes = max(0, round(total_minutes))
    hours, minutes = divmod(total_minutes, 60)
    return f"{hours}h {minutes:02d}m"


def compute_watch_time(total_episodes: int, minutes_per_episode: float,
                       filler_episodes: int | None = None) -> WatchTime:
    """Build a :class:`WatchTime` from an episode count and a per-episode
    average. ``filler_episodes`` is omitted (not zero) when no filler data
    was found at all, which is what lets the UI distinguish "no fillers"
    from "couldn't check"."""
    total_episodes = max(0, int(total_episodes))
    minutes_per_episode = max(0.0, float(minutes_per_episode))
    total_minutes = round(total_episodes * minutes_per_episode)

    filler_minutes = None
    if filler_episodes is not None:
        filler_episodes = max(0, min(int(filler_episodes), total_episodes))
        filler_minutes = round(filler_episodes * minutes_per_episode)

    return WatchTime(
        total_episodes=total_episodes,
        total_minutes=total_minutes,
        minutes_per_episode=minutes_per_episode,
        filler_episodes=filler_episodes,
        filler_minutes=filler_minutes,
    )


def format_watch_time(watch_time: WatchTime) -> str:
    """The headline string.

    Plain title:   "12h 05m total · 17 episodes"
    Anime, fillers found:
                   "379h 40m total · 1000 episodes  (fillers: 41h 15m · 91 eps, 9%)"
    Anime, filler lookup came back empty/unavailable: same as plain — no
    bracket implying "zero fillers confirmed" when it's really "unknown".
    """
    episode_word = "episode" if watch_time.total_episodes == 1 else "episodes"
    headline = (f"{format_hm(watch_time.total_minutes)} total · "
                f"{watch_time.total_episodes} {episode_word}")

    if not watch_time.has_filler_data or not watch_time.filler_episodes:
        return headline

    pct = round((watch_time.filler_share or 0) * 100)
    filler_word = "ep" if watch_time.filler_episodes == 1 else "eps"
    bracket = (f"fillers: {format_hm(watch_time.filler_minutes or 0)} · "
              f"{watch_time.filler_episodes} {filler_word}, {pct}%")
    return f"{headline}  ({bracket})"
