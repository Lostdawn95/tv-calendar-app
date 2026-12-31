"""YouTube trailer grid: pure formatting, no I/O."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tv_calendar.domain.youtube_trailers import (
    format_duration,
    format_relative_time,
    format_view_count,
)


class TestFormatViewCount:
    @pytest.mark.parametrize("count,expected", [
        (0, "0 views"),
        (1, "1 view"),
        (999, "999 views"),
        (2000, "2K views"),
        (4700, "4.7K views"),
        (5000, "5K views"),
        (30000, "30K views"),
        (1_500_000, "1.5M views"),
        (2_000_000_000, "2B views"),
    ])
    def test_matches_youtube_convention(self, count, expected):
        assert format_view_count(count) == expected

    def test_none_renders_a_placeholder_not_zero(self):
        """Missing stats (a failed videos.list batch) must not lie and
        claim the video has zero views."""
        assert format_view_count(None) == "— views"

    def test_unparseable_input_does_not_raise(self):
        assert format_view_count("not a number") == "— views"

    def test_accepts_a_string_digit(self):
        """The real API returns viewCount as a JSON string, not an int."""
        assert format_view_count("2000") == "2K views"


class TestFormatRelativeTime:
    def test_minutes(self):
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        ts = (now - timedelta(minutes=14)).isoformat().replace("+00:00", "Z")
        assert format_relative_time(ts, now) == "14 minutes ago"

    def test_singular_minute(self):
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        ts = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        assert format_relative_time(ts, now) == "1 minute ago"

    def test_hours(self):
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        ts = (now - timedelta(hours=2)).isoformat().replace("+00:00", "Z")
        assert format_relative_time(ts, now) == "2 hours ago"

    def test_days(self):
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        ts = (now - timedelta(days=3)).isoformat().replace("+00:00", "Z")
        assert format_relative_time(ts, now) == "3 days ago"

    def test_months(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        ts = (now - timedelta(days=60)).isoformat().replace("+00:00", "Z")
        assert "month" in format_relative_time(ts, now)

    def test_years(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        ts = (now - timedelta(days=400)).isoformat().replace("+00:00", "Z")
        assert "year" in format_relative_time(ts, now)

    def test_just_published(self):
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        ts = now.isoformat().replace("+00:00", "Z")
        assert format_relative_time(ts, now) == "just now"

    def test_empty_timestamp_does_not_raise(self):
        assert format_relative_time("") == ""

    def test_garbage_timestamp_does_not_raise(self):
        assert format_relative_time("not a date") == ""


class TestFormatDuration:
    def test_minutes_seconds(self):
        assert format_duration("PT1M46S") == "1:46"

    def test_seconds_only_still_shows_minutes_zero(self):
        assert format_duration("PT0M55S") == "0:55"

    def test_pads_seconds_under_ten(self):
        assert format_duration("PT4M6S") == "4:06"

    def test_hours(self):
        assert format_duration("PT1H5M3S") == "1:05:03"

    def test_empty_returns_empty_not_a_fake_zero(self):
        """An empty duration means the data wasn't available — must not
        render as '0:00', which would claim a real zero-length video."""
        assert format_duration("") == ""

    def test_unparseable_returns_empty(self):
        assert format_duration("not a duration") == ""

    def test_hours_only_no_minutes_or_seconds(self):
        assert format_duration("PT2H") == "2:00:00"


class TestChannelUploadsPlaylistId:
    def test_resolves_from_handle(self, monkeypatch):
        import tv_calendar.api.youtube as yt
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            assert params["forHandle"] == "IGN"
            return {"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UUXXXX"}}}]}
        monkeypatch.setattr(yt, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        assert yt.get_channel_uploads_playlist_id("IGN") == "UUXXXX"

    def test_unknown_handle_returns_none(self, monkeypatch):
        import tv_calendar.api.youtube as yt
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            return {"items": []}
        monkeypatch.setattr(yt, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        assert yt.get_channel_uploads_playlist_id("NoSuchChannel") is None


class TestChannelTrailerVideos:
    def _mock(self, monkeypatch, playlist_items, video_stats):
        import tv_calendar.api.youtube as yt
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            if "channels" in url:
                return {"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UUXXXX"}}}]}
            if "playlistItems" in url:
                return {"items": playlist_items, "nextPageToken": None}
            if "videos" in url:
                return {"items": video_stats}
            return {}
        monkeypatch.setattr(yt, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        return yt

    def test_filters_to_titles_containing_trailer_or_teaser(self, monkeypatch):
        items = [
            {"snippet": {"title": "Golden Axe - Official Trailer", "publishedAt": "2026-01-01T00:00:00Z",
                        "resourceId": {"videoId": "v1"}, "thumbnails": {"high": {"url": "x"}}}},
            {"snippet": {"title": "Behind the Scenes Podcast", "publishedAt": "2026-01-01T00:00:00Z",
                        "resourceId": {"videoId": "v2"}, "thumbnails": {"high": {"url": "x"}}}},
            {"snippet": {"title": "Zero Hour - Official Teaser", "publishedAt": "2026-01-01T00:00:00Z",
                        "resourceId": {"videoId": "v3"}, "thumbnails": {"high": {"url": "x"}}}},
        ]
        yt = self._mock(monkeypatch, items, [])
        videos = yt.get_channel_trailer_videos("IGN")
        titles = [v["title"] for v in videos]
        assert "Golden Axe - Official Trailer" in titles
        assert "Zero Hour - Official Teaser" in titles
        assert "Behind the Scenes Podcast" not in titles

    def test_filter_is_case_insensitive(self, monkeypatch):
        items = [{"snippet": {"title": "SOMETHING OFFICIAL TRAILER", "publishedAt": "2026-01-01T00:00:00Z",
                              "resourceId": {"videoId": "v1"}, "thumbnails": {"high": {"url": "x"}}}}]
        yt = self._mock(monkeypatch, items, [])
        assert len(yt.get_channel_trailer_videos("IGN")) == 1

    def test_attaches_view_count_and_duration(self, monkeypatch):
        items = [{"snippet": {"title": "X Trailer", "publishedAt": "2026-01-01T00:00:00Z",
                              "resourceId": {"videoId": "v1"}, "thumbnails": {"high": {"url": "x"}}}}]
        stats = [{"id": "v1", "statistics": {"viewCount": "2000"}, "contentDetails": {"duration": "PT1M46S"}}]
        yt = self._mock(monkeypatch, items, stats)
        video = yt.get_channel_trailer_videos("IGN")[0]
        assert video["view_count"] == "2000"
        assert video["duration"] == "PT1M46S"
        assert video["url"] == "https://www.youtube.com/watch?v=v1"

    def test_unresolvable_channel_returns_none(self, monkeypatch):
        import tv_calendar.api.youtube as yt
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            return {"items": []}
        monkeypatch.setattr(yt, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        assert yt.get_channel_trailer_videos("NoSuchChannel") is None

    def test_no_matching_trailers_returns_empty_tuple_not_none(self, monkeypatch):
        """Distinguishes 'channel found, nothing matches right now' from
        'the fetch itself failed' — the UI shows a different message for
        each (see build_trailer_grid's videos=None vs videos=[] handling)."""
        items = [{"snippet": {"title": "Just A Regular Video", "publishedAt": "2026-01-01T00:00:00Z",
                              "resourceId": {"videoId": "v1"}, "thumbnails": {"high": {"url": "x"}}}}]
        yt = self._mock(monkeypatch, items, [])
        result = yt.get_channel_trailer_videos("IGN")
        assert result == tuple()
        assert result is not None

    def test_total_failure_returns_none_not_raises(self, monkeypatch):
        import tv_calendar.api.youtube as yt
        from tv_calendar.infra.cache import invalidate_all

        def boom(*a, **k):
            raise ConnectionError("down")
        monkeypatch.setattr(yt, "http", type("H", (), {"get_json": staticmethod(boom)}))
        invalidate_all()
        assert yt.get_channel_trailer_videos("IGN") is None

    def test_missing_video_stats_does_not_crash_the_whole_fetch(self, monkeypatch):
        """The videos.list batch call failing shouldn't lose the trailers
        already found — just their stats (build_trailer_grid then shows
        '— views' rather than crashing)."""
        import tv_calendar.api.youtube as yt
        from tv_calendar.infra.cache import invalidate_all

        def fake_get_json(url, params=None, **k):
            if "channels" in url:
                return {"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UUXXXX"}}}]}
            if "playlistItems" in url:
                return {"items": [{"snippet": {"title": "X Trailer", "publishedAt": "2026-01-01T00:00:00Z",
                                               "resourceId": {"videoId": "v1"},
                                               "thumbnails": {"high": {"url": "x"}}}}],
                       "nextPageToken": None}
            if "videos" in url:
                raise ConnectionError("stats call failed")
            return {}
        monkeypatch.setattr(yt, "http", type("H", (), {"get_json": staticmethod(fake_get_json)}))
        invalidate_all()
        videos = yt.get_channel_trailer_videos("IGN")
        assert len(videos) == 1
        assert videos[0]["view_count"] is None


class TestVideoCard:
    """The simplified card: a plain link to the video, image + upload time
    + view count, nothing else."""

    def _video(self):
        return {"video_id": "vid1", "title": "Golden Axe - Official Trailer (2026)",
                "url": "https://www.youtube.com/watch?v=vid1", "thumbnail_url": "https://img/x.jpg",
                "duration": "PT1M46S", "view_count": 2000,
                "published_at": "2026-08-20T09:46:00Z"}

    def _render(self, node):
        import json
        return json.loads(json.dumps(node, default=lambda o: o.to_plotly_json()))

    def _texts(self, node, acc=None):
        acc = [] if acc is None else acc
        if isinstance(node, str):
            acc.append(node)
        elif isinstance(node, (list, tuple)):
            for item in node:
                self._texts(item, acc)
        elif isinstance(node, dict):
            self._texts(node.get("props", {}).get("children"), acc)
        return acc

    def test_card_is_a_plain_link_to_the_video(self):
        from tv_calendar.ui import youtube_trailers as ui
        card = ui._video_card(self._video(), True)
        assert card.__class__.__name__ == "A"
        assert card.href == "https://www.youtube.com/watch?v=vid1"
        assert card.target == "_blank"

    def test_card_shows_image_time_and_views(self):
        from tv_calendar.ui import youtube_trailers as ui
        card = ui._video_card(self._video(), True)
        rendered = self._render(card)
        texts = self._texts(rendered)
        assert any("ago" in t for t in texts)
        assert any("views" in t or "view" in t for t in texts)

        def find_img(node):
            if isinstance(node, dict):
                if node.get("type") == "Img":
                    return node.get("props", {})
                return find_img(node.get("props", {}).get("children"))
            elif isinstance(node, (list, tuple)):
                for item in node:
                    found = find_img(item)
                    if found:
                        return found
            return None

        img = find_img(rendered)
        assert img is not None
        assert img["src"] == "https://img/x.jpg"

    def test_grid_renders_one_card_per_video(self):
        from tv_calendar.ui import youtube_trailers as ui
        videos = [self._video(), {**self._video(), "video_id": "vid2",
                                   "url": "https://www.youtube.com/watch?v=vid2"}]
        grid = ui.build_trailer_grid(videos, True)
        assert len(grid.children) == 2

    def test_modal_has_no_leftover_player_wiring(self):
        """The old theater-mode Store isn't part of the layout any more --
        there's nothing for it to feed since there's no in-app player."""
        from tv_calendar.ui import youtube_trailers as ui
        modal = ui.get_youtube_modal_layout()
        ids = []

        def collect(node):
            if hasattr(node, "id"):
                ids.append(getattr(node, "id"))
            for child in getattr(node, "children", []) or []:
                if hasattr(child, "children") or hasattr(child, "id"):
                    collect(child)
        collect(modal)
        assert "youtube-videos-cache" not in ids
        assert "youtube-theater-close-btn" not in ids
