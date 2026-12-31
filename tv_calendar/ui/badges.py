from __future__ import annotations

"""One place for every small marker, logo and badge in the UI.

Before this module the same three icons were drawn with a different inline
style dict in each panel — the upcoming list hardcoded ``height: 20px`` while
``constants.py`` declared 30px style dicts for the very same images, and the
network logo used a third size again. Icons on one row therefore sat at
different heights and never quite lined up.

Everything here renders against one scale (:data:`ICON_HEIGHT`) with one
vertical alignment, so a Rotten Tomatoes icon, a network logo and a Netflix
badge are the same height wherever they appear — the upcoming panel, My
Library, Up Next.

Callers pass data and get components; nothing here does I/O.
"""

from typing import Any, Iterable

from dash import html

from .. import config
from ..api.watch_providers import Provider

# --------------------------------------------------------------------------
# The one scale
# --------------------------------------------------------------------------
#: Every inline marker is this tall. Change it here and the whole app follows.
ICON_HEIGHT = "20px"

#: Provider logos are square-ish and read better slightly smaller than the
#: wordmark-shaped network logos, which need width to stay legible.
PROVIDER_HEIGHT = "22px"
NETWORK_MAX_WIDTH = "80px"

#: Shared row wrapper: markers sit on a baseline with consistent spacing.
MARKER_ROW_STYLE = {
    "display": "flex",
    "alignItems": "center",
    "gap": "6px",
    "flexWrap": "wrap",
}

_ICON_IMG_STYLE = {
    "height": ICON_HEIGHT,
    "width": "auto",
    "objectFit": "contain",
    "verticalAlign": "middle",
    "display": "block",
}

_ICON_LINK_STYLE = {"display": "inline-flex", "alignItems": "center"}

_PROVIDER_IMG_STYLE = {
    "height": PROVIDER_HEIGHT, "width": PROVIDER_HEIGHT,
    "objectFit": "cover", "borderRadius": "5px", "display": "block",
}

# --------------------------------------------------------------------------
# The same styles, as CSS classes
#
# PERF: an inline ``style={...}`` is serialised into the JSON of EVERY
# component that uses it. These markers appear hundreds of times per Upcoming
# render (291 marker rows, 241 icon links, 165 icon images on real data), so
# their style dicts alone were ~60 KiB of each refresh. A class name is a few
# bytes; the rules live once in the page stylesheet (ui/assets_css.py pulls in
# BADGE_CSS below). The CSS is GENERATED from the very dicts above, so the
# two cannot drift and the rendered look is identical.
#
# Specificity: a class rule loses to a stylesheet rule only if that rule is
# more specific AND sets the same property. Nothing in the page stylesheet or
# Bootstrap sets display/size/alignment on these elements (Bootstrap's
# ``img {vertical-align: middle}`` is lower specificity and the same value),
# and colours on links are deliberately left alone here.
# --------------------------------------------------------------------------
MARKER_ROW_CLASS = "tvc-marker-row"
ICON_LINK_CLASS = "tvc-icon-link"
ICON_IMG_CLASS = "tvc-icon-img"
NETWORK_IMG_CLASS = "tvc-network-img"
PROVIDER_IMG_CLASS = "tvc-provider-img"


def _css_decls(style: dict) -> str:
    """``{"alignItems": "center"}`` -> ``align-items: center;``"""
    import re

    def kebab(key: str) -> str:
        return re.sub(r"(?<!^)([A-Z])", r"-\1", key).lower()

    return " ".join(f"{kebab(key)}: {value};" for key, value in style.items())


BADGE_CSS = "\n".join([
    f".{MARKER_ROW_CLASS} {{ {_css_decls(MARKER_ROW_STYLE)} }}",
    f".{ICON_LINK_CLASS} {{ {_css_decls(_ICON_LINK_STYLE)} }}",
    f".{ICON_IMG_CLASS} {{ {_css_decls(_ICON_IMG_STYLE)} }}",
    f".{NETWORK_IMG_CLASS} {{ {_css_decls({**_ICON_IMG_STYLE, 'maxWidth': NETWORK_MAX_WIDTH})} }}",
    f".{PROVIDER_IMG_CLASS} {{ {_css_decls(_PROVIDER_IMG_STYLE)} }}",
])


def marker_row(children: Any) -> html.Div:
    """A row of markers on the shared baseline (class twin of
    ``html.Div(children, style=MARKER_ROW_STYLE)``)."""
    return html.Div(children, className=MARKER_ROW_CLASS)


# --------------------------------------------------------------------------
# Link icons (TMDB / Rotten Tomatoes / MyAnimeList)
# --------------------------------------------------------------------------
def link_icon(src: str, href: str, title: str) -> html.A:
    """An external-link icon at the shared scale."""
    from ..branding import served_url

    return html.A(
        html.Img(src=served_url(src), className=ICON_IMG_CLASS, title=title, alt=title),
        href=href, target="_blank",
        className=ICON_LINK_CLASS,
    )


def tmdb_icon(href: str) -> html.A:
    return link_icon(config.TMDB, href, "View on TMDB")


def rt_icon(href: str) -> html.A:
    return link_icon(config.RottenTomato, href, "View on Rotten Tomatoes")


def mal_icon(href: str) -> html.A:
    # NB: the constant is MALImage. The original code referenced a
    # non-existent ``config.MAL`` here, which raised AttributeError and took
    # the whole upcoming panel down whenever an anime row resolved a MAL link
    # with the 🌸 filter enabled.
    return link_icon(config.MALImage, href, "View on MyAnimeList")


# --------------------------------------------------------------------------
# Network logo
# --------------------------------------------------------------------------
def network_logo(logo_url: str | None, muted: str, show_label: bool = True) -> Any:
    """The broadcasting network's logo, aligned to the same baseline as the rest."""
    if not logo_url:
        return html.Div()

    children: list[Any] = []
    if show_label:
        children.append(html.Span("Network:", style={
            "fontSize": "12px", "color": muted, "fontWeight": "bold",
        }))
    children.append(html.Img(src=logo_url, className=NETWORK_IMG_CLASS))
    return marker_row(children)


# --------------------------------------------------------------------------
# Streaming providers
# --------------------------------------------------------------------------
def provider_badge(provider: Provider) -> Any:
    """One streaming service, as a logo chip that links out to the offer."""
    tooltip = f"{provider.name} — {provider.offer_label}"
    image = html.Img(
        src=provider.logo_url, title=tooltip, alt=provider.name,
        className=PROVIDER_IMG_CLASS,
    ) if provider.logo_url else html.Span(provider.name, style={
        "fontSize": "10px", "fontWeight": "bold", "color": "#fff",
        "backgroundColor": "#444", "borderRadius": "5px", "padding": "2px 6px",
    })

    if not provider.link:
        return image
    return html.A(image, href=provider.link, target="_blank",
                  title=tooltip,
                  className=ICON_LINK_CLASS)


def provider_badges(providers: Iterable[Provider], muted: str = "#888",
                    limit: int | None = None, show_label: bool = False) -> Any:
    """A row of provider logos, capped so a widely-licensed title stays tidy.

    Renders an empty ``Div`` when nothing is available, which is the common case
    for a title that hasn't been released yet — no "not streaming" noise.
    """
    providers = list(providers)
    if not providers:
        return html.Div()

    limit = limit if limit is not None else getattr(config, "WATCH_PROVIDER_LIMIT", 4)
    visible, overflow = providers[:limit], providers[limit:]

    children: list[Any] = []
    if show_label:
        children.append(html.Span("Watch:", style={
            "fontSize": "12px", "color": muted, "fontWeight": "bold",
        }))
    children.extend(provider_badge(p) for p in visible)
    if overflow:
        children.append(html.Span(
            f"+{len(overflow)}",
            title=", ".join(p.name for p in overflow),
            style={"fontSize": "10px", "fontWeight": "bold", "color": muted},
        ))
    return marker_row(children)


# --------------------------------------------------------------------------
# "Already on your list" marker
# --------------------------------------------------------------------------
TRACKED_GREEN = "#2ecc71"


def tracked_badge(entry, compact: bool = False):
    """A green tick marking a title that's already in the workbook.

    ``entry`` is a :class:`~tv_calendar.domain.watchlist.TrackedEntry`, or
    ``None`` for a title that isn't on the list — in which case nothing is
    rendered at all. Absence of the badge is the "not added yet" signal; a
    second grey badge on every other row would just be noise.
    """
    if entry is None:
        return html.Span()

    if compact:
        return html.Span("✓", title=entry.label, style={
            "color": TRACKED_GREEN, "fontWeight": "bold", "fontSize": "13px",
            "marginLeft": "6px", "flexShrink": "0",
        })

    return html.Span(f"✓ {entry.label}", title=f"{entry.name} is already in your workbook",
                     style={
                         "fontSize": "10px", "fontWeight": "bold",
                         "color": TRACKED_GREEN,
                         "border": f"1px solid {TRACKED_GREEN}",
                         "borderRadius": "10px",
                         "padding": "1px 7px",
                         "whiteSpace": "nowrap",
                         "flexShrink": "0",
                         "backgroundColor": "rgba(46, 204, 113, 0.12)",
                     })
