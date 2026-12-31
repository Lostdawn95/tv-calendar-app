"""Icons must stay self-contained.

The filter icons were originally hotlinks to ``upload.wikimedia.org``, which
silently rotted as files were renamed, resized and deleted. These tests are a
regression guard: if anyone reintroduces a remote image URL, this fails.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from urllib.parse import unquote

import pytest

from tv_calendar import branding, config

ICON_NAMES = [
    "NETFLIX", "HBO", "AMAZON", "DISNEY", "AMC", "HULU", "APPLE", "CW", "FX",
    "HISTORY", "MARVEL", "DC", "STAR_WARS", "AVP", "MIDDLE_EARTH", "JURASSIC",
    "MAL", "TMDB", "ROTTEN_TOMATO", "UPCOMING", "STALE", "HOT", "VERIFIED_HOT",
    "ROTTEN", "FRESH", "CERTIFIED_FRESH", "YOUTUBE", "NO_IMAGE",
]

#: Every icon the UI actually reads, by its ``config`` name.
CONFIG_ICONS = [
    "MarvelImage", "DCUImage", "DisneyImage", "NetflixImage", "HBOImage",
    "HuluImage", "FXImage", "AmazonImage", "CWImage", "AMCImage", "AppleImage",
    "HistoryImage", "MALImage", "StarWarsImage", "AvPImage", "MiddleEarthImage",
    "JurassicImage", "UpcomingMoviesImage", "RottenTomato", "TMDB", "YOUTUBE",
    "NoImageFound", "STALE", "HOT", "VERIFIED_HOT", "ROTTEN", "FRESH",
    "CERTIFIED_FRESH",
]


@pytest.mark.parametrize("name", ICON_NAMES)
class TestGeneratedIcons:
    def test_is_a_data_uri(self, name):
        assert getattr(branding, name).startswith("data:image/svg+xml;utf8,")

    def test_svg_is_well_formed(self, name):
        """A malformed SVG renders as a broken image with no error anywhere."""
        svg = unquote(getattr(branding, name).split(",", 1)[1])
        ET.fromstring(svg)          # raises if invalid

    def test_stays_small_enough_to_inline(self, name):
        assert len(getattr(branding, name)) < 2000


@pytest.mark.parametrize("name", CONFIG_ICONS)
def test_no_icon_is_a_remote_url(name):
    """The regression guard: no icon may depend on a third party staying up."""
    value = getattr(config, name)
    assert not value.startswith("http"), f"{name} is hotlinked again: {value[:60]}"
    assert value.startswith("data:"), f"{name} is not a local data URI"


class TestIconGeneration:
    def test_label_is_embedded_in_the_svg(self):
        svg = unquote(branding._svg_icon("TEST", "#000000").split(",", 1)[1])
        assert "TEST" in svg

    def test_width_grows_with_label_length(self):
        short = unquote(branding._svg_icon("N", "#000").split(",", 1)[1])
        long = unquote(branding._svg_icon("MARVEL", "#000").split(",", 1)[1])
        assert float(ET.fromstring(long).get("width")) > float(ET.fromstring(short).get("width"))

    def test_hash_colours_are_escaped(self):
        """An unescaped '#' truncates the data URI at the fragment marker."""
        uri = branding._svg_icon("X", "#ff0000")
        assert "#" not in uri.split(",", 1)[1]
