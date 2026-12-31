"""
Watch progress: how far through a season you actually are.

The ``Watched`` column stores a comma-separated list of ``dd/mm/YYYY`` dates —
one per episode marked watched in the calendar. Joining those against an
episode list gives three numbers worth showing:

* **watched** — episodes of this season you have ticked
* **aired**   — episodes of this season whose air date has passed
* **total**   — episodes the season is expected to have

"7 of 9 aired" is the number that answers *am I behind?*; ``total`` is what
answers *how much is left?*. Both are surfaced.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable

from ..infra.logging_setup import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class SeasonProgress:
    """Progress through one season."""

    season: int
    watched: int
    aired: int
    total: int

    @property
    def pct_of_aired(self) -> float:
        return (self.watched / self.aired * 100.0) if self.aired else 0.0

    @property
    def pct_of_total(self) -> float:
        return (self.watched / self.total * 100.0) if self.total else 0.0

    @property
    def is_caught_up(self) -> bool:
        return self.aired > 0 and self.watched >= self.aired

    @property
    def behind_by(self) -> int:
        return max(0, self.aired - self.watched)


def parse_watched_dates(raw: Any) -> set[str]:
    """The ``Watched`` cell as a set of ``dd/mm/YYYY`` strings."""
    if raw is None:
        return set()
    text = str(raw).strip()
    if not text or text.lower() in {"nan", "none"}:
        return set()
    return {part.strip() for part in text.split(",") if part.strip()}


def _episode_date(episode: dict) -> date | None:
    """Episode air date, accepting both formats used in the codebase."""
    raw = episode.get("Air Date")
    if not raw or str(raw) in {"N/A", "Unknown", "nan"}:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(raw).strip(), fmt).date()
        except ValueError:
            continue
    return None


def season_progress(
    episodes: Iterable[dict],
    watched_dates: set[str],
    season: int | None = None,
    today: date | None = None,
) -> SeasonProgress:
    """Progress for one season (or across all episodes when ``season`` is None)."""
    today = today or date.today()
    watched = aired = total = 0

    for episode in episodes:
        if season is not None:
            episode_season = episode.get("Inferred Season", episode.get("Season"))
            try:
                if int(episode_season) != int(season):
                    continue
            except (TypeError, ValueError):
                continue

        total += 1
        air_date = _episode_date(episode)
        if air_date is None:
            continue
        if air_date <= today:
            aired += 1
            if air_date.strftime("%d/%m/%Y") in watched_dates:
                watched += 1

    return SeasonProgress(
        season=int(season) if season is not None else 0,
        watched=watched, aired=aired, total=total,
    )


def progress_bar(
    progress: SeasonProgress,
    is_dark: bool = False,
    width: str = "100%",
):
    """A compact progress bar: filled by watched, ghosted to aired.

    Deliberately small — one 6px rail plus a short caption — so it reads at a
    glance inside an existing list row without competing with the title.
    """
    from dash import html

    if progress.total <= 0 and progress.aired <= 0:
        return html.Div()

    denominator = max(progress.total, progress.aired, 1)
    watched_pct = min(100.0, progress.watched / denominator * 100.0)
    aired_pct = min(100.0, progress.aired / denominator * 100.0)

    # Colours are unchanged; they now live in PROGRESS_BAR_CSS (below) as one
    # class per colour, so each bar ships class names instead of four full
    # style dicts. Only the per-show widths stay inline. See ui/badges.py for
    # why inline styles were the biggest part of the Upcoming payload.
    if progress.is_caught_up:
        state, caption = "done", "Caught up"
    elif progress.behind_by:
        state, caption = "behind", f"{progress.behind_by} to watch"
    else:
        state, caption = "todo", "Not started"

    theme = "dark" if is_dark else "light"
    rail_style = {} if width == "100%" else {'width': width}

    return html.Div([
        html.Div([
            # aired-but-unwatched sits under the watched fill
            html.Div(className=f"tvc-pb-seg tvc-pb-ghost-{theme}",
                     style={'width': f'{aired_pct:.1f}%'}),
            html.Div(className=f"tvc-pb-seg tvc-pb-fill-{state}",
                     style={'width': f'{watched_pct:.1f}%'}),
        ], className=f"tvc-pb-rail tvc-pb-rail-{theme}", style=rail_style),
        html.Div([
            html.Span(
                f"{progress.watched}/{progress.aired} aired"
                + (f" · {progress.total} total" if progress.total > progress.aired else ""),
                className=f"tvc-pb-label tvc-pb-label-{theme}",
            ),
            html.Span(caption, className=f"tvc-pb-caption tvc-pb-caption-{state}"),
        ], className="tvc-row-between-mt2"),
    ], className="tvc-pb")


#: The stylesheet for :func:`progress_bar`, injected once by ui/assets_css.py
#: (kept beside the function so the two are edited together; plain text, so
#: the domain layer still imports nothing from Dash at module level).
#: Values are exactly the inline styles the bar used to carry:
#: fill / caption colours  done #4caf50 · behind #ff9800 · todo #2196f3 (#888 caption)
#: rail #e0e0e0 / #3a3a3a, ghost #c4c4c4 / #555555, label #666666 / #bbbbbb.
PROGRESS_BAR_CSS = """
.tvc-pb { margin-top: 4px; }
.tvc-pb-rail { position: relative; width: 100%; height: 6px; border-radius: 3px; overflow: hidden; }
.tvc-pb-rail-light { background-color: #e0e0e0; }
.tvc-pb-rail-dark { background-color: #3a3a3a; }
.tvc-pb-seg { position: absolute; left: 0; top: 0; height: 100%; border-radius: 3px; transition: width 0.3s ease; }
.tvc-pb-ghost-light { background-color: #c4c4c4; }
.tvc-pb-ghost-dark { background-color: #555555; }
.tvc-pb-fill-done { background-color: #4caf50; }
.tvc-pb-fill-behind { background-color: #ff9800; }
.tvc-pb-fill-todo { background-color: #2196f3; }
.tvc-pb-label { font-size: 10px; }
.tvc-pb-label-light { color: #666666; }
.tvc-pb-label-dark { color: #bbbbbb; }
.tvc-pb-caption { font-size: 10px; font-weight: bold; }
.tvc-pb-caption-done { color: #4caf50; }
.tvc-pb-caption-behind { color: #ff9800; }
.tvc-pb-caption-todo { color: #888; }
.tvc-row-between-mt2 { display: flex; justify-content: space-between; margin-top: 2px; }
"""
