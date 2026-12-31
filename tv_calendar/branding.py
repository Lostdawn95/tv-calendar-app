from __future__ import annotations

"""Self-contained icons for the network, genre and franchise filters.

WHY THIS EXISTS
---------------
Every filter icon used to be a hotlink to ``upload.wikimedia.org``. Those URLs
are not stable: Wikimedia renames files, changes thumbnail sizes, and deletes
re-uploaded images, so the icons silently turned into broken-image boxes over
time — with no error anywhere, because a dead <img> is not an exception.

These icons are generated here as inline SVG data URIs instead. They are part
of the page itself, so they:

* cannot 404, be renamed, or be deleted by anyone else;
* need no network request, so they render instantly and work offline;
* survive any change to a third party's site or CDN.

DESIGN
------
They are deliberately *typographic badges* — a wordmark in the brand's colour —
rather than redrawn copies of the trademarked logos. A short label on a
coloured pill is instantly recognisable as a filter button, which is all these
need to do, and it avoids reproducing anyone's logo artwork.

This module imports nothing from the project so it can sit at the very bottom
of the dependency graph and be used from ``constants.py``.
"""

from urllib.parse import quote

# Approximate advance width per character at font-size 13, bold sans.
_CHAR_WIDTH = 8.0
_PADDING = 9.0
_HEIGHT = 26.0


def _svg_icon(label: str, background: str, foreground: str = "#ffffff",
              radius: float = 6.0, letter_spacing: float = 0.4,
              font_size: float = 13.0) -> str:
    """A rounded pill carrying ``label``, as a data URI.

    Sized to the text so short labels ("N", "FX") stay compact and longer ones
    ("MARVEL") don't clip. ``preserveAspectRatio`` is left at its default so the
    existing fixed-height style dicts scale these correctly.
    """
    width = max(_HEIGHT, len(label) * (_CHAR_WIDTH * font_size / 13.0) + _PADDING * 2)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {width:.0f} {_HEIGHT:.0f}" width="{width:.0f}" height="{_HEIGHT:.0f}">'
        f'<rect width="{width:.0f}" height="{_HEIGHT:.0f}" rx="{radius}" fill="{background}"/>'
        f'<text x="{width / 2:.1f}" y="{_HEIGHT / 2 + 0.5:.1f}" '
        f'font-family="Helvetica,Arial,sans-serif" font-size="{font_size}" '
        f'font-weight="700" letter-spacing="{letter_spacing}" fill="{foreground}" '
        f'text-anchor="middle" dominant-baseline="middle">{label}</text>'
        f'</svg>'
    )
    return "data:image/svg+xml;utf8," + quote(svg, safe="")


def _svg_raw(body: str, width: float = 26.0, height: float = 26.0) -> str:
    """Wrap hand-written SVG shapes into a data URI (for non-text marks)."""
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}">{body}</svg>'
    )
    return "data:image/svg+xml;utf8," + quote(svg, safe="")


# ---------------------------------------------------------------------------
# Networks — colours are the brands' familiar ones, so the row stays scannable
# ---------------------------------------------------------------------------
NETFLIX = _svg_icon("N", "#000000", "#e50914", font_size=16)
HBO = _svg_icon("HBO", "#000000", "#ffffff")
AMAZON = _svg_icon("prime", "#00a8e1", "#ffffff", font_size=12)
DISNEY = _svg_icon("D+", "#113ccf", "#ffffff", font_size=14)
AMC = _svg_icon("AMC", "#0a0a0a", "#e4b400")
HULU = _svg_icon("hulu", "#1ce783", "#0b0c0f", font_size=12)
APPLE = _svg_icon("tv+", "#111111", "#ffffff", font_size=14)
CW = _svg_icon("CW", "#00843d", "#ffffff", font_size=14)
FX = _svg_icon("FX", "#0a0a0a", "#ffffff", font_size=15)
HISTORY = _svg_icon("HIST", "#1b1b1b", "#c8a951", font_size=11)

# ---------------------------------------------------------------------------
# Franchises / genres
# ---------------------------------------------------------------------------
MARVEL = _svg_icon("MARVEL", "#ed1d24", "#ffffff", font_size=11)
DC = _svg_icon("DC", "#0078f0", "#ffffff", font_size=14)
STAR_WARS = _svg_icon("STAR WARS", "#000000", "#ffe81f", font_size=9.5)
AVP = _svg_icon("AVP", "#1b2a2f", "#7fd4c1")
MIDDLE_EARTH = _svg_icon("LOTR", "#2b2118", "#d4af37", font_size=11)
JURASSIC = _svg_icon("JURASSIC", "#c8a415", "#111111", font_size=9.5)

# ---------------------------------------------------------------------------
# Sites
# ---------------------------------------------------------------------------
MAL = _svg_icon("MAL", "#2e51a2", "#ffffff", font_size=12)
TMDB = _svg_icon("TMDB", "#01b4e4", "#0d253f", font_size=11)

#: Rotten Tomatoes: a simple round mark rather than a wordmark, so it reads at
#: the small sizes the marker rows use.
ROTTEN_TOMATO = _svg_raw(
    '<circle cx="13" cy="14" r="10" fill="#fa320a"/>'
    '<path d="M13 4c2-2 5-2 6-1-1 2-3 3-4 3z" fill="#5aa02c"/>'
    '<circle cx="9.5" cy="12" r="1.8" fill="#ffffff" opacity="0.35"/>'
)

#: "Upcoming / other" — a forward arrow, replacing an emoji CDN hotlink.
UPCOMING = _svg_raw(
    '<rect width="26" height="26" rx="6" fill="#5a5f73"/>'
    '<path d="M8 8l8 5-8 5z" fill="#ffffff"/>'
    '<rect x="17" y="8" width="2" height="10" rx="1" fill="#ffffff"/>'
)


# ---------------------------------------------------------------------------
# Rotten Tomatoes freshness marks
#
# These were hotlinked too, and the "Verified Hot"/"Certified Fresh" files in
# particular live on Wikipedia (not Commons) under non-free licences — exactly
# the images most likely to be deleted or renamed. Drawn locally instead.
# ---------------------------------------------------------------------------
def _splat(fill: str, accent: str) -> str:
    """The 'fresh' style round mark."""
    return _svg_raw(
        f'<circle cx="13" cy="14" r="10" fill="{fill}"/>'
        f'<path d="M13 4c2-2 5-2 6-1-1 2-3 3-4 3z" fill="{accent}"/>'
        f'<circle cx="9.5" cy="12" r="1.8" fill="#ffffff" opacity="0.3"/>'
    )


def _spill(fill: str) -> str:
    """The 'rotten' style splat mark."""
    return _svg_raw(
        f'<path d="M13 3l3 5 5-2-1 5 4 3-4 3 1 5-5-2-3 5-3-5-5 2 1-5-4-3 4-3-1-5 5 2z" '
        f'fill="{fill}"/>'
        f'<circle cx="13" cy="14" r="3" fill="#2b1a00" opacity="0.4"/>'
    )


#: Audience score marks
STALE = _spill("#5c8a2f")                       # 0-59%
HOT = _splat("#fa320a", "#5aa02c")              # 60-89%
VERIFIED_HOT = _splat("#e8145b", "#ffd24d")     # 90-100%

#: Critic score marks
ROTTEN = _spill("#0ea800")                      # 0-59%
FRESH = _splat("#fa320a", "#5aa02c")            # 60-79%
CERTIFIED_FRESH = _splat("#c8102e", "#ffd24d")  # 80-100%

# ---------------------------------------------------------------------------
# Misc marks that were also hotlinked
# ---------------------------------------------------------------------------
YOUTUBE = _svg_raw(
    '<rect x="1" y="5" width="24" height="16" rx="5" fill="#ff0000"/>'
    '<path d="M11 10l6 3-6 3z" fill="#ffffff"/>'
)

NO_IMAGE = _svg_raw(
    '<rect width="120" height="160" rx="8" fill="#2a2c3d"/>'
    '<path d="M30 96l18-22 14 16 10-10 18 22z" fill="#4a4d63"/>'
    '<circle cx="44" cy="60" r="8" fill="#4a4d63"/>'
    '<text x="60" y="132" font-family="Helvetica,Arial,sans-serif" font-size="11" '
    'fill="#767a8f" text-anchor="middle">No image</text>',
    width=120, height=160,
)


# ---------------------------------------------------------------------------
# Anime studios — the row beneath the network filter. Picked from what
# actually shows up in real tracked libraries (MAPPA: Jujutsu Kaisen, Hell's
# Paradise; Toei: One Piece, Bleach; Bones: My Hero Academia, Gachiakuta;
# Madhouse: Frieren) plus ufotable, added to round the five out with the
# "gorgeous, spectacle-driven" studio the other four don't represent.
# ---------------------------------------------------------------------------
MAPPA = _svg_icon("MAPPA", "#e63946", "#ffffff", font_size=12)
TOEI = _svg_icon("TOEI", "#0a3d91", "#ffffff", font_size=12)
BONES = _svg_icon("BONES", "#1c1c1c", "#f2a900", font_size=10.5)
MADHOUSE = _svg_icon("MADHOUSE", "#2b2118", "#e0b84c", font_size=8.5)
UFOTABLE = _svg_icon("ufotable", "#00695c", "#ffffff", font_size=9.5)


# ---------------------------------------------------------------------------
# Serving a repeated icon once, by URL
#
# PERF: a data URI is embedded IN FULL every time a component uses it. The
# TMDB / Rotten Tomatoes / MAL marks appear on nearly every Upcoming card
# (~80 cards), so the same ~500-character string was shipped ~165 times per
# render — ~80 KiB of every Upcoming refresh, re-sent on each tick/add/theme.
#
# ``served_url`` hands back a short same-origin URL for the SAME SVG instead;
# the app's own server answers it (route registered in ``app.create_app``)
# with a year-long immutable cache header, so the browser fetches each icon
# once. This keeps every property the data URIs were chosen for above: it is
# generated here, never a third-party hotlink, cannot be renamed or deleted
# by anyone else, and works offline. The name is a hash of the SVG text, so a
# changed icon gets a new URL and can never be served stale.
#
# Off until the app registers the route (``enable_served_icons``): anything
# that renders components without the app — tests, tools — keeps getting the
# original data URI, so nothing can show a broken image.
# ---------------------------------------------------------------------------
ICON_ROUTE = "/_tvc/icon/"
_SERVED_ICONS: dict[str, str] = {}
_served_enabled = False


def enable_served_icons(enabled: bool = True) -> None:
    """Called once by ``create_app`` after it registers :data:`ICON_ROUTE`."""
    global _served_enabled
    _served_enabled = bool(enabled)


def served_url(data_uri: str) -> str:
    """A same-origin URL for an SVG data URI, or ``data_uri`` itself when
    serving is off or the value isn't one of our SVG data URIs."""
    prefix = "data:image/svg+xml;utf8,"
    if not _served_enabled or not isinstance(data_uri, str) or not data_uri.startswith(prefix):
        return data_uri
    from hashlib import sha1
    from urllib.parse import unquote

    svg = unquote(data_uri[len(prefix):])
    name = sha1(svg.encode("utf-8")).hexdigest()[:16] + ".svg"
    _SERVED_ICONS.setdefault(name, svg)
    return ICON_ROUTE + name


def served_svg(name: str) -> str | None:
    """The SVG text registered under ``name`` (the route's lookup)."""
    return _SERVED_ICONS.get(name)
