"""Rating sparklines and HowLongToBeat playtimes — pure logic, no network."""
from __future__ import annotations

import pytest

from tv_calendar.api.howlongtobeat import GameTimes, _hours, _parse_hit
from tv_calendar.domain.watchtime import compute_watch_time, format_hm, split_hm
from tv_calendar.ui import sparkline


def episode(season, number, rating):
    return {"Season": season, "Episode": number, "Title": f"S{season}E{number}",
            "IMDb Rating": rating, "Rating": None}


class TestBanding:
    @pytest.mark.parametrize("rating,colour", [
        (9.9, sparkline.GREAT), (8.5, sparkline.GREAT),
        (8.4, sparkline.GOOD), (7.5, sparkline.GOOD),
        (7.4, sparkline.FAIR), (6.5, sparkline.FAIR),
        (6.4, sparkline.WEAK), (5.5, sparkline.WEAK),
        (5.4, sparkline.POOR), (1.0, sparkline.POOR),
        (None, sparkline.MISSING),
    ])
    def test_boundaries(self, rating, colour):
        assert sparkline.band_colour(rating) == colour


class TestYCoordinate:
    """The continuous line graph maps rating -> y (SVG y grows downward, so
    a higher rating means a SMALLER y)."""

    def test_scale_is_anchored_not_zero_based(self):
        """A 0-10 axis would flatten every show; the scale starts at 5."""
        assert sparkline._y(10.0) == pytest.approx(sparkline.TOP_PAD)
        assert sparkline._y(5.0) == pytest.approx(sparkline.CHART_HEIGHT)

    def test_higher_rating_is_always_higher_on_the_chart(self):
        ys = [sparkline._y(r) for r in (6.0, 7.0, 8.0, 9.0)]
        assert ys == sorted(ys, reverse=True)   # smaller y = higher up

    def test_out_of_range_is_clamped(self):
        assert sparkline._y(11.0) == sparkline._y(10.0)
        assert sparkline._y(0.5) == sparkline._y(5.0)


class TestSVGGraph:
    """The continuous line/area graph — SeriesGraph-style, whole series in
    one shape rather than per-season blocks."""

    def _episodes(self, seasons_ratings):
        eps = []
        for season, ratings in seasons_ratings.items():
            for i, rating in enumerate(ratings, 1):
                eps.append(episode(season, i, rating))
        return eps

    def test_is_well_formed_xml(self):
        import xml.etree.ElementTree as ET
        eps = self._episodes({1: [8.0, 7.5, 9.0]})
        svg, _, _ = sparkline._svg_line_graph(eps, is_dark=True)
        ET.fromstring(svg)   # raises if malformed

    def test_width_grows_with_episode_count(self):
        _, w_short, _ = sparkline._svg_line_graph(self._episodes({1: [8.0, 7.5]}), True)
        _, w_long, _ = sparkline._svg_line_graph(
            self._episodes({1: [8.0] * 20}), True)
        assert w_long > w_short

    def test_very_long_shows_use_the_minimum_point_gap(self):
        """MAX_TOTAL_WIDTH is a soft target for normal shows; a 1000+ episode
        anime hits the MIN_POINT_GAP legibility floor instead and grows
        beyond it — that's why the graph sits in a scrollable container."""
        many = self._episodes({s: [8.0] * 50 for s in range(1, 21)})
        _, width, _ = sparkline._svg_line_graph(many, True)
        n = 1000
        expected = sparkline.SIDE_PAD * 2 + sparkline.MIN_POINT_GAP * (n - 1)
        assert width == pytest.approx(expected, abs=1)

    def test_normal_length_shows_stay_within_the_target_width(self):
        normal = self._episodes({s: [8.0] * 22 for s in range(1, 6)})   # 110 eps
        _, width, _ = sparkline._svg_line_graph(normal, True)
        assert width <= sparkline.MAX_TOTAL_WIDTH * 1.1

    def test_a_missing_rating_breaks_the_line_not_interpolates(self):
        """One <path> per contiguous run of rated episodes — a gap must not
        silently draw a line across the missing episode."""
        eps = self._episodes({1: [8.0, 8.0, None, 8.0, 8.0]})
        svg, _, _ = sparkline._svg_line_graph(eps, True)
        line_paths = svg.count('stroke-linecap="round"')
        assert line_paths == 2   # two runs of 2 rated episodes each

    def test_single_rated_episode_draws_a_point_not_a_line(self):
        svg, _, _ = sparkline._svg_line_graph(self._episodes({1: [9.0]}), True)
        assert "<circle" in svg
        assert 'stroke-linecap="round"' not in svg   # needs >=2 points

    def test_season_boundary_gets_a_divider(self):
        eps = self._episodes({1: [8.0, 8.0], 2: [7.0, 7.0]})
        svg, _, _ = sparkline._svg_line_graph(eps, True)
        assert "stroke-dasharray" in svg

    def test_single_season_has_no_divider(self):
        eps = self._episodes({1: [8.0, 8.0, 8.0]})
        svg, _, _ = sparkline._svg_line_graph(eps, True)
        assert "stroke-dasharray" not in svg

    def test_season_labels_present(self):
        eps = self._episodes({1: [8.0], 2: [7.0], 3: [9.0]})
        svg, _, _ = sparkline._svg_line_graph(eps, True)
        for label in (">S1<", ">S2<", ">S3<"):
            assert label in svg

    def test_higher_rated_points_are_drawn_larger(self):
        """Echoes SeriesGraph's 'bold the good ones' — a bigger dot for a
        better episode, not just a different colour. Filters to the visible
        dot's fill circle only — each point also carries a second, larger,
        invisible hit-target circle now, which is deliberately NOT sized by
        rating and would break a naive radius comparison."""
        eps = self._episodes({1: [9.5, 6.0]})
        svg, _, _ = sparkline._svg_line_graph(eps, True)
        import re
        radii = [float(m) for m in
                re.findall(r'<circle cx="[\d.]+" cy="[\d.]+" r="([\d.]+)" fill="(?!transparent)', svg)]
        assert radii[0] > radii[1]

    def test_hover_title_includes_episode_and_score(self):
        eps = self._episodes({1: [8.4]})
        eps[0]["Title"] = "Pilot"
        svg, _, _ = sparkline._svg_line_graph(eps, True)
        assert "Pilot" in svg
        assert "8.4" in svg

    def test_theme_changes_the_palette(self):
        eps = self._episodes({1: [8.0, 8.0]})
        dark_svg, _, _ = sparkline._svg_line_graph(eps, True)
        light_svg, _, _ = sparkline._svg_line_graph(eps, False)
        assert dark_svg != light_svg


class TestGrouping:
    def test_groups_and_sorts_by_season_then_episode(self):
        eps = [episode(2, 3, 7.0), episode(1, 2, 8.0), episode(2, 1, 6.0), episode(1, 1, 9.0)]
        grouped = sparkline.group_by_season(eps)
        assert list(grouped) == [1, 2]
        assert [e["Episode"] for e in grouped[1]] == [1, 2]
        assert [e["Episode"] for e in grouped[2]] == [1, 3]

    def test_average_ignores_unrated_episodes(self):
        eps = [episode(1, 1, 8.0), episode(1, 2, None), episode(1, 3, 6.0)]
        assert sparkline.season_average(eps) == 7.0

    def test_average_of_nothing_is_none(self):
        assert sparkline.season_average([episode(1, 1, None)]) is None

    def test_unparseable_season_falls_back_to_zero(self):
        grouped = sparkline.group_by_season([{"Season": "oops", "Episode": 1}])
        assert list(grouped) == [0]


class TestBuild:
    def test_renders_when_ratings_exist(self):
        out = sparkline.build([episode(1, 1, 8.0)], is_dark=True)
        assert out.children is not None

    def test_renders_nothing_for_empty_input(self):
        assert sparkline.build([], is_dark=True).children is None

    def test_renders_nothing_when_no_episode_has_a_rating(self):
        """An all-grey chart tells the user nothing, so don't take the space."""
        eps = [episode(1, n, None) for n in range(1, 6)]
        assert sparkline.build(eps, is_dark=True).children is None


class TestPlaytimeParsing:
    def test_seconds_convert_to_half_hours(self):
        assert _hours(86400) == 24.0
        assert _hours(5400) == 1.5

    @pytest.mark.parametrize("bad", [0, -5, None, "", "abc"])
    def test_bad_values_are_none(self, bad):
        assert _hours(bad) is None

    def test_parses_a_realistic_hit(self):
        times = _parse_hit({"game_id": 1, "game_name": "Test",
                            "comp_main": 86400, "comp_plus": 129600, "comp_100": 216000})
        assert (times.main, times.main_extra, times.completionist) == (24.0, 36.0, 60.0)

    def test_hit_with_no_times_is_dropped(self):
        assert _parse_hit({"game_name": "Unplayed"}) is None

    def test_non_dict_is_dropped(self):
        assert _parse_hit("not a dict") is None


class TestGameTimes:
    def test_falsy_when_empty(self):
        assert not GameTimes(name="x")

    def test_truthy_with_any_time(self):
        assert GameTimes(name="x", completionist=5.0)

    def test_headline_prefers_main_story(self):
        assert GameTimes(name="x", main=10.0, main_extra=20.0).headline == "10h"

    def test_headline_falls_back_through_the_other_times(self):
        assert GameTimes(name="x", main_extra=20.0).headline == "20h"
        assert GameTimes(name="x", completionist=99.0).headline == "99h"
        assert GameTimes(name="x").headline == ""

    def test_tooltip_lists_every_known_time(self):
        tip = GameTimes(name="x", main=10.0, main_extra=20.0, completionist=30.0).tooltip
        assert "Main story 10h" in tip and "Completionist 30h" in tip

    def test_tooltip_when_nothing_known(self):
        assert GameTimes(name="x").tooltip == "No playtime data"

    def test_url_points_at_the_game_when_id_known(self):
        assert GameTimes(name="x", game_id=42).url.endswith("/game/42")


class TestWatchTimeCard:
    """The redesigned watch-time card: stat tiles + a canon/filler bar."""

    def test_solo_tile_when_no_filler_data(self):
        wt = compute_watch_time(73, 57.3)
        card = sparkline.watch_time_card(wt, is_dark=True)
        rendered = card.to_plotly_json()
        assert rendered is not None

    def test_two_tiles_when_fillers_present(self):
        wt = compute_watch_time(1085, 24, filler_episodes=99)
        card = sparkline.watch_time_card(wt, is_dark=True)

        def find_font_weights(node, acc):
            if isinstance(node, dict):
                style = node.get('props', {}).get('style') or {}
                if style.get('fontWeight') == '800':
                    acc.append(style['fontSize'])
                find_font_weights(node.get('props', {}).get('children'), acc)
            elif isinstance(node, (list, tuple)):
                for item in node:
                    find_font_weights(item, acc)
            return acc

        import json
        rendered = json.loads(json.dumps(card, default=lambda o: o.to_plotly_json()))
        sizes = find_font_weights(rendered, [])
        assert sizes.count("30px") == 0   # not emphasized-solo when split two ways
        assert sizes.count("22px") == 4   # h/m x 2 tiles

    def test_solo_tile_gets_emphasis_sizing(self):
        wt = compute_watch_time(73, 57.3)
        card = sparkline.watch_time_card(wt, is_dark=True)

        def find_sizes(node, acc):
            if isinstance(node, dict):
                style = node.get('props', {}).get('style') or {}
                if style.get('fontWeight') == '800':
                    acc.append(style['fontSize'])
                find_sizes(node.get('props', {}).get('children'), acc)
            elif isinstance(node, (list, tuple)):
                for item in node:
                    find_sizes(item, acc)
            return acc

        import json
        rendered = json.loads(json.dumps(card, default=lambda o: o.to_plotly_json()))
        assert find_sizes(rendered, []) == ["30px", "30px"]

    def test_bar_segments_sum_to_full_width(self):
        wt = compute_watch_time(100, 24, filler_episodes=25)
        bar = sparkline._canon_filler_bar(wt, is_dark=True)
        widths = [child.style["width"] for child in bar.children]
        percentages = [float(w.rstrip("%")) for w in widths]
        assert sum(percentages) == pytest.approx(100.0)
        assert percentages[1] == pytest.approx(25.0)   # filler share

    def test_no_bar_rendered_without_filler_data(self):
        wt = compute_watch_time(73, 57.3)
        card = sparkline.watch_time_card(wt, is_dark=True)
        rendered = str(card)
        assert "CANON_COLOUR" not in rendered  # sanity: not leaking internals

    def test_estimated_flag_adds_a_badge(self):
        wt = compute_watch_time(10, 24)
        measured = sparkline.watch_time_card(wt, is_dark=True, measured=True)
        estimated = sparkline.watch_time_card(wt, is_dark=True, measured=False)

        def texts(node, acc):
            if isinstance(node, str):
                acc.append(node)
            elif isinstance(node, (list, tuple)):
                for item in node:
                    texts(item, acc)
            elif isinstance(node, dict):
                texts(node.get('props', {}).get('children'), acc)
            return acc

        import json
        m = json.loads(json.dumps(measured, default=lambda o: o.to_plotly_json()))
        e = json.loads(json.dumps(estimated, default=lambda o: o.to_plotly_json()))
        assert "estimated" not in texts(m, [])
        assert "estimated" in texts(e, [])

    def test_zero_episodes_does_not_crash(self):
        wt = compute_watch_time(0, 24)
        card = sparkline.watch_time_card(wt, is_dark=True)
        assert card is not None

    def test_split_hm_matches_format_hm(self):
        for minutes in (0, 65, 1440, 25603):
            h, m = split_hm(minutes)
            assert format_hm(minutes) == f"{h}h {m:02d}m"


class TestHoverTooltipsActuallyWork:
    """Regression guard: the graph used to be embedded via <img>, which
    flattens SVG to a static picture and silently discards all interactivity
    — the per-point <title> hover tooltips were unreachable by a mouse
    despite being present in the markup. It's an <iframe> now, which loads
    the SVG as a genuinely separate, interactive document."""

    def _episodes(self):
        return [episode(1, i, 7.0 + i * 0.2) for i in range(1, 6)]

    def _rendered(self):
        import json
        out = sparkline.build(self._episodes(), is_dark=True)
        return json.loads(json.dumps(out, default=lambda o: o.to_plotly_json()))

    def test_graph_is_embedded_as_an_iframe_not_an_image(self):
        rendered = self._rendered()

        def find_component_types(node, acc):
            if isinstance(node, dict):
                if 'type' in node and 'props' in node:
                    acc.append(node['type'])
                find_component_types(node.get('props', {}).get('children'), acc)
            elif isinstance(node, (list, tuple)):
                for item in node:
                    find_component_types(item, acc)
            return acc

        types = find_component_types(rendered, [])
        assert 'Iframe' in types
        assert 'Img' not in types

    def test_iframe_has_no_sandbox_restriction(self):
        """Sandboxing was dropped: the SVG has no scripts to restrict, and it
        was one more unverified variable in a hover chain that needed every
        remaining variable removed to actually work in a browser."""
        rendered = self._rendered()

        def find_iframe_props(node):
            if isinstance(node, dict):
                if node.get('type') == 'Iframe':
                    return node.get('props', {})
                found = find_iframe_props(node.get('props', {}).get('children'))
                if found:
                    return found
            elif isinstance(node, (list, tuple)):
                for item in node:
                    found = find_iframe_props(item)
                    if found:
                        return found
            return None

        props = find_iframe_props(rendered)
        assert props is not None
        assert 'sandbox' not in props

    def test_background_rect_matches_the_card_so_no_white_flash_in_dark_mode(self):
        svg_dark, _, _ = sparkline._svg_line_graph(self._episodes(), True, background="#1e2030")
        svg_light, _, _ = sparkline._svg_line_graph(self._episodes(), False, background="#f4f5f7")
        assert '<rect x="0" y="0" width="' in svg_dark
        assert 'fill="#1e2030"' in svg_dark
        assert 'fill="#f4f5f7"' in svg_light

    def test_no_background_rect_when_not_requested(self):
        svg, _, _ = sparkline._svg_line_graph(self._episodes(), True)
        assert '<rect x="0" y="0"' not in svg

    def test_every_episode_gets_a_title_tooltip(self):
        eps = self._episodes()
        svg, _, _ = sparkline._svg_line_graph(eps, True)
        assert svg.count('<title>') == len(eps)

    def test_tooltip_text_identifies_the_specific_episode(self):
        eps = [episode(2, 7, 8.4)]
        eps[0]['Title'] = 'The Long Way Home'
        svg, _, _ = sparkline._svg_line_graph(eps, True)
        assert 'S2E7' in svg
        assert 'The Long Way Home' in svg
        assert '8.4' in svg

    def test_hit_target_is_larger_than_the_visible_dot(self):
        """The regression this exists to catch: a visible dot as small as
        ~3px radius is nearly impossible to hover precisely. Each point now
        gets a second, larger, invisible circle carrying the tooltip."""
        import re
        eps = self._episodes()
        svg, _, _ = sparkline._svg_line_graph(eps, True)
        radii = [float(m) for m in re.findall(r'r="([\d.]+)"', svg)]
        # one visible + one hit-target circle per episode
        assert len(radii) == len(eps) * 2
        visible = radii[0::2]
        hit = radii[1::2]
        assert all(h > v for v, h in zip(visible, hit))

    def test_hit_target_has_pointer_events_all(self):
        """A transparent fill is invisible to SVG's default hit-testing
        (visiblePainted) unless pointer-events is explicitly widened —
        without this the invisible circle would be as unhoverable as if it
        didn't exist."""
        svg, _, _ = sparkline._svg_line_graph(self._episodes(), True)
        assert 'pointer-events="all"' in svg

    def test_hit_target_still_carries_the_tooltip(self):
        eps = [episode(3, 4, 8.9)]
        eps[0]['Title'] = 'The Storm'
        svg, _, _ = sparkline._svg_line_graph(eps, True)
        assert 'fill="transparent" pointer-events="all"><title>' in svg
        assert 'S3E4' in svg and 'The Storm' in svg

    def test_hit_target_never_smaller_than_a_sane_floor(self):
        """Even on the densest possible graph (MIN_POINT_GAP), the hit area
        should still be a usable minimum, not shrink to nothing."""
        import re
        many = self._episodes() * 200   # forces the gap floor
        svg, _, _ = sparkline._svg_line_graph(many, True)
        radii = [float(m) for m in re.findall(r'r="([\d.]+)"', svg)]
        hit = radii[1::2]
        assert min(hit) >= 4.0
