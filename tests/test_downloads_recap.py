"""💾 Downloads tracker and 📼 Recap before a premiere."""
from __future__ import annotations

import os
from datetime import date, timedelta

import pytest

from tv_calendar.domain import downloads as dl
from tv_calendar.domain import recap as rc
from tv_calendar.domain.media_names import EPISODE, MOVIE, parse_name, parse_path
from tv_calendar.infra import media_scan


# ---------------------------------------------------------------------------
# File names
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("path, kind, title, season, eps, absolute, year", [
    (r"D:\TV\The Boys\Season 5\The.Boys.S05E03.1080p.WEB.h264-GRP.mkv", EPISODE, "The Boys", 5, (3,), None, None),
    (r"D:\TV\Show.Name.S01E01E02.mkv", EPISODE, "Show Name", 1, (1, 2), None, None),
    (r"D:\TV\Show Name S01E01-E03 720p.mkv", EPISODE, "Show Name", 1, (1, 2, 3), None, None),
    (r"D:\TV\show name 1x05.avi", EPISODE, "show name", 1, (5,), None, None),
    (r"D:\A\[SubsPlease] Black Clover - 172 (1080p) [A1B2C3D4].mkv", EPISODE, "Black Clover", None, (172,), 172, None),
    (r"D:\A\[Erai-raws] Dandadan S2 - 05 [1080p].mkv", EPISODE, "Dandadan", 2, (5,), None, None),
    (r"D:\M\Project.Hail.Mary.2026.2160p.WEB-DL.DDP5.1.mkv", MOVIE, "Project Hail Mary", None, (), None, 2026),
    (r"D:\M\Dune Part Three (2026)\movie.mkv", MOVIE, "Dune Part Three", None, (), None, 2026),
    (r"D:\M\Blade Runner 2049 (2017).mkv", MOVIE, "Blade Runner 2049", None, (), None, 2017),
    (r"D:\M\2001.A.Space.Odyssey.1968.1080p.BluRay.mkv", MOVIE, "2001 A Space Odyssey", None, (), None, 1968),
    (r"D:\TV\Blue Box\Season 2\S02E05.mkv", EPISODE, "Blue Box", 2, (5,), None, None),
    (r"D:\TV\Doctor.Who.2005.S01E01.mkv", EPISODE, "Doctor Who", 1, (1,), None, None),
])
def test_parse_release_names(path, kind, title, season, eps, absolute, year):
    p = parse_path(path, "D:\\")
    assert p is not None
    assert (p.kind, p.title, p.season, p.episodes, p.absolute, p.year) == (kind, title, season, eps, absolute, year)


def test_parse_ignores_non_video_and_nameless():
    assert parse_path(r"D:\TV\notes.txt") is None
    assert parse_name("movie") is None


# ---------------------------------------------------------------------------
# The parallel walk
# ---------------------------------------------------------------------------
def _touch(path, size=10):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x" * size)


def test_scan_finds_videos_in_deep_trees(tmp_path):
    root = tmp_path / "media"
    _touch(str(root / "TV" / "Show" / "Season 1" / "Show.S01E01.mkv"))
    _touch(str(root / "TV" / "Show" / "Season 1" / "Show.S01E02.MP4"))
    _touch(str(root / "a" / "b" / "c" / "d" / "e" / "Deep.Movie.2020.mkv"))
    _touch(str(root / "TV" / "Show" / "Season 1" / "Show.S01E01.srt"))       # not a video
    _touch(str(root / "M" / "Movie.2020" / "Sample" / "movie-sample.mkv"))  # a release sample
    _touch(str(root / "$RECYCLE.BIN" / "Gone.S01E01.mkv"))                   # skipped folder
    for workers in (1, 8):
        res = media_scan.scan([str(root), str(root / "TV"), str(tmp_path / "nope")], workers=workers)
        names = sorted(os.path.basename(f.path) for f in res.files)
        assert names == ["Deep.Movie.2020.mkv", "Show.S01E01.mkv", "Show.S01E02.MP4"]
        assert all(f.root == os.path.normpath(str(root)) for f in res.files)
        assert res.missing_roots == [str(tmp_path / "nope")]
        assert res.folders >= 9 and not res.cancelled


def test_top_folders_walks_nested_folders_once(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    got = media_scan.top_folders([str(tmp_path / "a" / "b"), str(tmp_path / "a"), "", str(tmp_path / "a")])
    assert got == [os.path.normpath(str(tmp_path / "a"))]


def test_scan_can_be_cancelled(tmp_path):
    import threading

    _touch(str(tmp_path / "x" / "A.S01E01.mkv"))
    stop = threading.Event()
    stop.set()
    res = media_scan.scan([str(tmp_path)], cancel=stop)
    assert res.cancelled


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------
def test_keys_meet_across_spellings():
    assert dl.file_keys("The Office US")[0] in dl.name_keys("The Office (US)")
    assert "doctorwho" in dl.name_keys("Doctor Who (2005)")
    assert "office" in dl.name_keys("The Office (US)")
    assert dl.title_key("Law & Order") == dl.title_key("Law and Order")
    assert dl.name_keys("進撃の巨人") == set()          # other scripts are skipped


EPS = [  # one TMDB season split into two cours by the app
    {"Season": 1, "Episode": n, "Inferred Season": 1 if n <= 12 else 2,
     "Inferred Episode": n if n <= 12 else n - 12, "Air Date": "2025-01-01"} for n in range(1, 25)
]


def test_episode_map_translates_split_seasons_and_absolute_numbers():
    m = dl.EpisodeMap.from_episodes(EPS)
    assert m.translate(parse_name("Show S01E05")) == [(1, 5)]
    assert m.translate(parse_name("Show S02E03")) == [(1, 15)]           # the app's 2nd cour
    assert m.translate(parse_name("[Grp] Show - 20 (1080p)")) == [(1, 20)]
    assert m.translate(parse_name("[Grp] Show - 99 (1080p)")) == []      # past TMDB's list
    assert m.translate(parse_name("Show S03E01")) == [(3, 1)]            # not on TMDB yet
    # The calendar may show TMDB's S1E15 as the app's S2E3: both count.
    assert m.aliases((1, 15), parse_name("[Grp] Show - 15")) == {(2, 3)}
    assert m.aliases((1, 5), parse_name("Show S01E05")) == set()          # (1, 5) is real TMDB


def test_library_has_split_season_aliases():
    lib = dl.build_library([(r"D:\Show.S02E03.mkv", 1.0, parse_name("Show S02E03"))],
                           [dl.Title("tv-1", "tv", ("Show",))], lambda t: EPS)
    assert lib.has("tv-1", 1, 15) and lib.has("tv-1", 2, 3)
    assert lib.shown("tv-1", "S1E15") == "S2E3"
    assert dl.Library.from_json(lib.to_json()).has("tv-1", 2, 3)


def test_build_library_matches_episodes_and_movies():
    titles = [dl.Title("tv-1", "tv", ("Attack on Titan", "Shingeki no Kyojin")),
              dl.Title("movie-2", "movie", ("Dune: Part Three",), 2026),
              dl.Title("movie-3", "movie", ("Dune",), 2021)]
    files = [(r"D:\A\[SubsPlease] Shingeki no Kyojin - 14 (1080p).mkv", 100.0),
             (r"D:\A\Attack.on.Titan.S01E02.mkv", 200.0),
             (r"D:\M\Dune.Part.Three.2026.2160p.mkv", 300.0),
             (r"D:\M\Dune.1984.1080p.mkv", 50.0),                      # the old film: not yours
             (r"D:\X\Random.Show.S01E01.mkv", 10.0)]
    lib = dl.build_library(((p, m, parse_path(p, "D:\\")) for p, m in files), titles, lambda t: EPS)
    assert lib.files == 5 and lib.matched == 3
    assert lib.has("tv-1", 1, 14) and lib.has("tv-1", 1, 2) and not lib.has("tv-1", 1, 3)
    assert lib.has_movie("movie-2") and not lib.has_movie("movie-3")
    assert dict((t, n) for t, n in lib.unmatched) == {"Dune": 1, "Random Show": 1}
    assert lib.recent(1)[0][1] == "movie-2"
    again = dl.Library.from_json(lib.to_json())
    assert again.episodes == lib.episodes and again.movies == lib.movies


def test_missing_episodes_skips_watched_and_downloaded():
    today = date(2026, 12, 22)
    eps = [{"Season": 2, "Episode": n, "Air Date": (today - timedelta(days=d)).isoformat()}
           for n, d in ((1, 30), (2, 14), (3, 7), (4, 0), (5, -7))]
    lib = dl.Library(episodes={"tv-9": {"S2E3": ["x", 1.0]}})
    watched = {(today - timedelta(days=13)).strftime("%d/%m/%Y")}   # ticked the day after E2 aired
    got = dl.missing_episodes("tv-9", "Show", eps, watched, lib, today, days=21)
    assert [w.label for w in got] == ["S02E04"]


# ---------------------------------------------------------------------------
# The service (on a temp data file)
# ---------------------------------------------------------------------------
@pytest.fixture
def service(tmp_path, monkeypatch):
    from tv_calendar.sync import downloads as svc

    monkeypatch.setattr(svc.config, "DATA_FILE", str(tmp_path / "shows.yaml"))
    svc.reset_for_tests()
    yield svc
    svc.reset_for_tests()


def test_service_scans_matches_and_remembers(tmp_path, service, monkeypatch):
    media = tmp_path / "media"
    _touch(str(media / "Black Clover" / "[SubsPlease] Black Clover - 3 (1080p).mkv"))
    _touch(str(media / "Black Clover" / "Black.Clover.S01E02.mkv"))
    titles = [dl.Title("tv-73223", "tv", ("Black Clover",))]
    monkeypatch.setattr(service, "collect_titles", lambda: titles)
    monkeypatch.setattr(service, "_episodes_for", lambda t: [
        {"Season": 1, "Episode": n, "Air Date": "2017-10-03"} for n in range(1, 11)])

    assert service.folders() == [] and service.status()["running"] is False
    service.scan_now()                              # no folders: nothing happens
    assert service.version() == 0

    monkeypatch.setattr(service, "request_scan", lambda: None)
    assert service.set_folders([f' "{media}" ', "", str(media)]) == [str(media)]
    st = service.scan_now()
    assert st["scanned_at"] and st["running"] is False
    lib = service.library()
    assert lib.has("tv-73223", 1, 2) and lib.has("tv-73223", 1, 3) and lib.matched == 2
    assert service.version() == 1
    assert service.store_path().exists()

    # The saved result is there after a restart, before any scan.
    service.reset_for_tests()
    assert service.folders() == [str(media)]
    assert service.library().has("tv-73223", 1, 3)

    # A show added to the list is matched from memory, without a new walk.
    saved = list(titles)
    titles.clear()
    service.scan_now()
    assert not service.library().has("tv-73223", 1, 3)
    _touch(str(media / "Frieren" / "Frieren.S01E01.mkv"))       # not walked yet
    titles.extend(saved + [dl.Title("tv-209867", "tv", ("Frieren",))])
    assert service.rematch_if_list_changed() is True
    assert service.library().has("tv-73223", 1, 3)
    assert not service.library().has("tv-209867", 1, 1)         # needs a scan
    assert service.rematch_if_list_changed() is False           # same list: nothing to do

    assert service.set_folders([]) == []
    assert service.library().files == 0


# ---------------------------------------------------------------------------
# Calendar badges
# ---------------------------------------------------------------------------
def test_calendar_badges():
    from tv_calendar.ui import calendar_view as cv

    lib = dl.Library(episodes={"tv-5": {"S2E1": ["p", 1.0]}}, movies={"movie-7": ["p", 2.0]})
    eps = [{"Season": 2, "Episode": 1}, {"Season": 2, "Episode": 2}]
    assert cv._on_disk(lib, "tv-5", eps) == (1, 2)
    assert cv._on_disk(lib, "tv-6", eps) is None
    assert cv._on_disk(None, "tv-5", eps) is None

    first = {"TMDB ID": 1399.0, "Season": 2, "Episode": 1}
    assert cv._recap_key(["premiere"], first, 2, "Game of Thrones") == "1399|2|1|2|Game of Thrones"
    assert cv._recap_key(["series_premiere"], first, 1, "X") is None
    assert cv._recap_key(["finale"], first, 2, "X") is None

    show = {"marks": ["premiere"], "recap": "1399|2|1|2|Game of Thrones", "disk": (2, 2), "media_type": "tv"}
    parts = cv._mark_badges(show)
    kinds = [getattr(p, "className", "") for p in parts]
    assert kinds == ["tvc-ev-mark tvc-ev-mark--premiere", "tvc-ev-recap", "tvc-ev-disk"]
    assert parts[1].id == {"type": "recap-btn", "index": "1399|2|1|2|Game of Thrones"}
    assert cv._disk_badge({"disk": (1, 3), "media_type": "tv"})[0].children == "💾 1/3"
    assert cv._mark_badges({"is_new_episode": True, "disk": (1, 1), "media_type": "movie"})[1].children == "💾"


# ---------------------------------------------------------------------------
# Widget
# ---------------------------------------------------------------------------
def test_waiting_lists_aired_unwatched_and_new_movies():
    from tv_calendar.callbacks import downloads as cb

    today = date(2026, 12, 22)
    rows = {
        "tv-1": {"Name": "Airing", "Type": "tv", "Updatable": "yes", "TMDB ID": 1, "Watched": ""},
        "tv-2": {"Name": "Ended", "Type": "tv", "Updatable": "no", "TMDB ID": 2, "Watched": ""},
        "movie-3": {"Name": "New Film", "Type": "movie", "Start date": "10/12/2026", "Watched": ""},
        "movie-4": {"Name": "Old Film", "Type": "movie", "Start date": "10/01/2020", "Watched": ""},
    }
    eps = {1: [{"Season": 1, "Episode": 4, "Air Date": "2026-12-20"}]}
    got = cb.waiting(rows, dl.Library(), today, episodes_for=lambda tid: eps.get(tid, []))
    assert [(w.name, w.label) for w in got] == [("Airing", "S01E04"), ("New Film", "")]
    lib = dl.Library(episodes={"tv-1": {"S1E4": ["p", 1.0]}}, movies={"movie-3": ["p", 1.0]})
    assert cb.waiting(rows, lib, today, episodes_for=lambda tid: eps.get(tid, [])) == []


def test_widget_body_states():
    from datetime import datetime

    from tv_calendar.ui import downloads_panel as view

    now = datetime(2026, 12, 22, 12, 0)
    empty = str(view.body({"folders": []}, dl.Library(), {}, [], now.date(), now))
    assert "Add the folders" in empty
    busy = str(view.body({"folders": ["D:\\"], "running": True, "progress": (120, 3400)},
                         dl.Library(), {}, [], now.date(), now))
    assert "Scanning" in busy and "3,400" in busy
    lib = dl.Library(episodes={"tv-1": {"S1E2": ["D:\\a.mkv", now.timestamp() - 120]}},
                     unmatched=[["Mystery", 4]], files=10, matched=1)
    done = str(view.body({"folders": ["D:\\"], "scanned_at": "2026-12-22T11:50:00", "seconds": 1.2,
                          "folders_listed": 30, "missing": ["E:\\gone"]},
                         lib, {"tv-1": "Show"}, [dl.Waiting("tv-1", "Show", "S01E03", now.date())],
                         now.date(), now))
    for text in ("10 min ago", "S01E02", "S01E03", "Mystery", "Can't open", "gone", "Not downloaded yet"):
        assert text in done, text


def test_layout_has_widget_and_recap_window():
    import pandas as pd

    from tv_calendar.ui.layout import build_layout

    text = str(build_layout(calendar_grid=pd.DataFrame().to_dict()))
    for ident in ("toggle-downloads", "collapse-downloads", "downloads-folders", "downloads-version",
                  "recap-modal", "recap-content"):
        assert ident in text, ident


# ---------------------------------------------------------------------------
# 📼 Recap
# ---------------------------------------------------------------------------
REC_EPS = [{"Season": 1, "Episode": n, "Title": f"Ep {n}", "Air Date": f"2024-0{(n + 1) // 2}-0{n % 9 + 1}",
            "Overview": f"Story {n}", "Inferred Season": 1 if n <= 8 else 2,
            "Inferred Episode": n if n <= 8 else n - 8} for n in range(1, 13)]


def test_previous_episodes_handles_split_seasons():
    last, premiere, before = rc.previous_episodes(REC_EPS, 1, 9, 2)
    assert [e.raw for e in last] == [(1, 6), (1, 7), (1, 8)]
    assert premiere.raw == (1, 9) and before == 8
    last, premiere, _ = rc.previous_episodes(REC_EPS, 2, 1, 3)      # not on TMDB yet
    assert premiere is None and last[-1].raw == (1, 12)


def test_recap_gap_text():
    r = rc.Recap("Show", 1, 2, premiere=date(2026, 4, 10))
    r.last = [rc.RecapEpisode(1, 8, "End", date(2024, 1, 5), "", (1, 8))]
    assert r.gap_text() == "Season 1 ended 2 years, 3 months before this premiere"
    r.last = [rc.RecapEpisode(1, 8, "End", date(2026, 4, 1), "", (1, 8))]
    assert r.gap_text() == "Season 1 ended 9 days before this premiere"
    assert "search_query=Show+season+1+recap" in r.search_url


def test_recap_videos_prefers_real_recaps(monkeypatch):
    rc.recap_videos.cache_clear()
    monkeypatch.setattr(rc.config, "YT_API_KEY", "k", raising=False)
    items = [{"id": {"videoId": "a"}, "snippet": {"title": "Severance trailer", "channelTitle": "X",
                                                   "thumbnails": {"medium": {"url": "ta"}}}},
             {"id": {"videoId": "b"}, "snippet": {"title": "Severance Season 1 Recap &amp; Explained",
                                                   "channelTitle": "Y", "thumbnails": {}}}]
    monkeypatch.setattr(rc.http, "get_json", lambda *a, **k: {"items": items})
    vids = rc.recap_videos("Severance", 1)
    assert [v.video_id for v in vids] == ["b", "a"]
    assert vids[0].title == "Severance Season 1 Recap & Explained"
    assert vids[0].url.endswith("watch?v=b")
    rc.recap_videos.cache_clear()


def test_recap_window_render_and_click_guard(monkeypatch):
    import dash
    from dash._callback_context import context_value
    from dash._utils import AttributeDict
    from dash.exceptions import PreventUpdate

    from tv_calendar.callbacks import recap as cb

    assert cb.parse_key("95396|2|1|2|Severance: Part II") == (95396, 2, 1, 2, "Severance: Part II")
    assert cb.parse_key("nonsense") is None
    recap = rc.Recap("Severance", 95396, 2, premiere=date(2025, 1, 17),
                     last=[rc.RecapEpisode(1, 9, "The We We Are", date(2022, 4, 8), "Mark wakes up.", (1, 9))],
                     season_overview="Lumon.", videos=[rc.Video("b", "Recap", "Y", "t")])
    monkeypatch.setattr(cb, "build_recap", lambda *a: recap)
    title, body = cb.render("95396|2|1|2|Severance")
    text = str(body)
    assert title == "📼 Recap · Severance"
    for s in ("The We We Are", "Mark wakes up.", "Lumon.", "watch?v=b", "Finale", "2 years, 9 months"):
        assert s in text, s

    app = dash.Dash(__name__)
    cb.register(app)
    fn = next(v for k, v in app.callback_map.items() if "recap-modal" in k)["callback"]
    key = {"type": "recap-btn", "index": "95396|2|1|2|Severance"}
    import json
    prop = json.dumps(key, separators=(",", ":")) + ".n_clicks"
    context_value.set(AttributeDict(triggered_inputs=[{"prop_id": prop, "value": 0}]))
    with pytest.raises(PreventUpdate):
        fn.__wrapped__([0])
