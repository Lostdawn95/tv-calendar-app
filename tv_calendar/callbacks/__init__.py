"""Callback registration.

Each module owns one area of the UI and exposes ``register(app)``. The order
below matches the order the callbacks were defined in the original single-file
module, which matters only for readability — Dash resolves the dependency graph
itself.
"""
from __future__ import annotations

import dash

from . import (
    app_control,
    boxoffice,
    calendar_cb,
    calendar_search,
    countdown,
    deals,
    diagnostics,
    downloads,
    episodes,
    excel_edit,
    filler,
    genre,
    health,
    home_releases,
    igdb,
    library,
    mal,
    mcu_phases,
    notifications,
    youtube_trailers,
    panels,
    ratings,
    recap,
    screen_radar,
    search,
    stats,
    steam_wishlist,
    trailer_links,
    tvshows,
    upcoming,
    upnext,
    watch_panels,
)

_MODULES = (
    mal,
    screen_radar,
    excel_edit,
    panels,
    episodes,
    search,
    upcoming,
    genre,
    calendar_cb,
    ratings,
    boxoffice,
    tvshows,
    stats,
    library,
    diagnostics,
    upnext,
    igdb,
    notifications,
    countdown,
    mcu_phases,
    youtube_trailers,
    home_releases,
    trailer_links,
    steam_wishlist,
    calendar_search,
    app_control,
    watch_panels,
    filler,
    health,
    downloads,
    recap,
    deals,
)


def register_all(app: dash.Dash) -> None:
    """Attach every callback module to ``app``."""
    for module in _MODULES:
        module.register(app)
