"""🎬 Movie & TV radar: TMDB lists, your titles, memory, tracking, the panel."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from tv_calendar.api import screen_radar as api
from tv_calendar.domain import screen_track as track
from tv_calendar.domain.watchlist import WatchlistIndex
from tv_calendar.sync import screen_radar as mem

TODAY = date.today()
SOON = (TODAY + timedelta(days=40)).isoformat()
LATER = (TODAY + timedelta(days=400)).isoformat()
PAST = (TODAY - timedelta(days=400)).isoformat()


def result(id, title, *, media="movie", day=SOON, pop=50.0, genres=(28,), lang="en", country=("US",), poster="/p.jpg"):
    key = "title" if media == "movie" else "name"
    date_key = "release_date" if media == "movie" else "first_air_date"
    return {"id": id, key: title, date_key: day, "popularity": pop, "genre_ids": list(genres),
            "original_language": lang, "origin_country": list(country), "poster_path": poster,
            "backdrop_path": "/b.jpg", "overview": f"About {title}", "media_type": media}


def watchlist(*rows):
    """rows: (name, tmdb id, type)."""
    return WatchlistIndex(pd.DataFrame([{"Name": n, "TMDB ID": i, "Type": t} for n, i, t in rows]))


def _text(component) -> str:
    return json.dumps(component.to_plotly_json(), default=str, ensure_ascii=False)


# ---------------------------------------------------------------- entries
def test_entry_from_result_and_labels():
    e = api.entry_from_result(result(1, "Big Film", day=SOON, pop=123.4, genres=(28, 878)), "movie", "movie")
    assert (e.key, e.kind_label, e.popularity, e.genres) == ("movie:1", "🎬 Movie", 123.4, ["Action", "Sci-Fi"])
    assert e.poster.endswith("/w342/p.jpg") and e.banner.endswith("/w1280/b.jpg")
    assert e.url == "https://www.themoviedb.org/movie/1"
    assert e.countdown(TODAY) == "in 40 days" and not e.released
    assert api.entry_from_result(result(2, "Old", day=PAST), "movie", "movie").released
    undated = api.entry_from_result(result(3, "Someday", day=""), "movie", "movie")
    assert undated.when_text() == "Date TBA" and undated.countdown(TODAY) is None
    s = api.entry_from_result(result(4, "Show", media="tv"), "tv", "season")
    s.season = 3
    assert s.kind_label == "🔁 Season 3" and s.url.endswith("/tv/4/season/3")


def test_anime_and_daytime_tv_are_left_out():
    assert not api.keep_result(result(1, "Anime", media="tv", genres=(16, 10759), lang="ja", country=("JP",)), "tv")
    assert not api.keep_result(result(2, "Talk", media="tv", genres=(10767,)), "tv")
    assert not api.keep_result(result(3, "Soap", media="tv", genres=(18, 10766)), "tv")
    assert not api.keep_result(result(4, "No poster", poster=None), "movie")
    assert api.keep_result(result(5, "Invincible", media="tv", genres=(16, 10759)), "tv")      # US animation stays
    assert api.keep_result(result(6, "Film", genres=(16,), lang="en"), "movie")


def test_next_season():
    premiere = {"next_episode_to_air": {"season_number": 3, "episode_number": 1, "air_date": SOON}}
    assert api.next_season(premiere, TODAY) == (3, SOON)
    mid = {"next_episode_to_air": {"season_number": 3, "episode_number": 5, "air_date": SOON}}
    assert api.next_season(mid, TODAY) is None
    announced = {"last_episode_to_air": {"season_number": 2},
                 "seasons": [{"season_number": 1, "air_date": PAST}, {"season_number": 2, "air_date": PAST},
                             {"season_number": 3, "air_date": None}]}
    assert api.next_season(announced, TODAY) == (3, "")
    ended = {"last_episode_to_air": {"season_number": 2},
             "seasons": [{"season_number": 1, "air_date": PAST}, {"season_number": 2, "air_date": PAST}]}
    assert api.next_season(ended, TODAY) is None


def test_calendar_rows_skip_anime_games_and_duplicates():
    frame = pd.DataFrame([
        {"Name": "The Rookie", "TMDB ID": 79744.0, "Type": "tv", "Anime": "not anime"},
        {"Name": "The Rookie", "TMDB ID": 79744.0, "Type": "tv", "Anime": "not anime"},
        {"Name": "Dan Da Dan", "TMDB ID": 240411.0, "Type": "tv", "Anime": "anime"},
        {"Name": "Avengers: Doomsday", "TMDB ID": 1003596.0, "Type": "movie", "Anime": "not anime"},
        {"Name": "Some Game", "TMDB ID": None, "Type": "game", "Anime": "not anime"},
    ])
    assert api.calendar_rows(frame) == (((79744, "The Rookie"),), ((1003596, "Avengers: Doomsday"),))


def test_fetch_yours_next_seasons_and_next_films(monkeypatch):
    shows = {
        10: {"id": 10, "name": "The Rookie", "popularity": 170, "genres": [{"id": 80}], "poster_path": "/r.jpg",
             "next_episode_to_air": {"season_number": 9, "episode_number": 1, "air_date": SOON},
             "seasons": [{"season_number": 9, "poster_path": "/r9.jpg"}]},
        11: {"id": 11, "name": "Mid Show", "popularity": 50, "poster_path": "/m.jpg",
             "next_episode_to_air": {"season_number": 2, "episode_number": 4, "air_date": SOON}},
    }
    films = {20: {"id": 20, "title": "Avengers: Doomsday", "belongs_to_collection": {"id": 900, "name": "The Avengers Collection"}}}
    coll = {900: {"parts": [result(20, "Avengers: Doomsday", day=PAST), result(21, "Avengers: Secret Wars", day=LATER),
                            result(22, "Avengers 7", day=""), result(19, "The Avengers", day=PAST)]}}
    monkeypatch.setattr(api, "tv_details", lambda i: shows[i])
    monkeypatch.setattr(api, "movie_details", lambda i: films[i])
    monkeypatch.setattr(api, "collection", lambda i: coll[i])
    api.fetch_yours.cache_clear()
    got = api.fetch_yours(((10, "The Rookie"), (11, "Mid Show")), ((20, "Avengers: Doomsday"),))
    by = {e.title: e for e in got}
    assert set(by) == {"The Rookie", "Avengers: Secret Wars", "Avengers 7"}
    assert (by["The Rookie"].season, by["The Rookie"].date, by["The Rookie"].yours) == (9, SOON, "The Rookie")
    assert by["The Rookie"].poster.endswith("/r9.jpg")                      # the season's own poster
    assert by["Avengers: Secret Wars"].yours == "Avengers: Doomsday"
    assert by["Avengers: Secret Wars"].collection == "The Avengers Collection"
    assert by["Avengers 7"].date == ""                                      # undated: 👁 Track
    api.fetch_yours.cache_clear()


# ---------------------------------------------------------------- news
def test_tags():
    assert "date" in api.tag_headline("'Bridgerton' Season 5 Sets Premiere Date On Netflix")
    assert "renewed" in api.tag_headline("'The Pitt' Renewed For Season 4 At HBO Max")
    assert "cancelled" in api.tag_headline("'Frisco King' Cancelled After One Season")
    assert "trailer" in api.tag_headline("'Avengers: Secret Wars' First Look Teaser Revealed")
    assert "new" in api.tag_headline("Netflix Greenlights 'Narnia' Series Order")
    assert api.tag_headline("Donnie Wahlberg's First TV Series Role Was On An Emmy-Winning Legal Drama") == []


def _headline(title, source="Deadline"):
    from tv_calendar.api.anime_radar import Headline
    return Headline(title=title, url="https://x/" + str(abs(hash(title))), source=source,
                    published=datetime.now(), tags=api.tag_headline(title))


def test_annotate_keeps_news_and_titles_and_matches_full_names_only():
    mayor = api.entry_from_result(result(30, "Mayor of Kingstown", media="tv", pop=61), "tv", "season")
    heads = [_headline("'Mayor of Kingstown' Renewed For Season 6"),
             _headline("'Bridgerton' Season 5 Sets Premiere Date On Netflix"),
             _headline("Donnie Wahlberg's First TV Series Role Was On An Emmy-Winning Legal Drama"),
             _headline("A Surprising Jedi On A Star Wars TV Series"),
             _headline("HBO's 'Harry Potter' Premiere Adds Flashback")]
    out = api.annotate(heads, [mayor], ["Star Wars: The Mandalorian and Grogu", "Harry Potter"])
    titles = {h.title: h for h in out}
    assert "Donnie Wahlberg's First TV Series Role Was On An Emmy-Winning Legal Drama" not in titles   # no tag, no title
    assert titles["'Mayor of Kingstown' Renewed For Season 6"].big                                              # news about a big title
    assert titles["HBO's 'Harry Potter' Premiere Adds Flashback"].yours == "Harry Potter"
    assert "A Surprising Jedi On A Star Wars TV Series" not in titles          # "Star Wars" alone isn't your film
    assert not titles["'Bridgerton' Season 5 Sets Premiere Date On Netflix"].big


def test_feed_thumbnails_from_media_content_and_enclosure():
    from tv_calendar.api.anime_radar import parse_feed
    xml = b"""<?xml version="1.0"?><rss xmlns:media="http://search.yahoo.com/mrss/"><channel>
      <item><title>'The Pitt' Renewed</title><link>https://a/1</link><category>News</category>
        <media:content url="https://img/1.jpg" medium="image"/></item>
      <item><title>Show Cancelled</title><link>https://a/2</link><enclosure url="https://img/2.png" type="image/png"/></item>
      <item><title>Song Of The Year</title><link>https://a/3</link><category>Music</category></item>
    </channel></rss>"""
    got = parse_feed("Deadline", xml, keep=api.keep_story, tagger=api.tag_headline)
    assert [(h.title, h.thumb) for h in got] == [("'The Pitt' Renewed", "https://img/1.jpg"),
                                                 ("Show Cancelled", "https://img/2.png")]
    assert got[0].tags == ["renewed"]


# ---------------------------------------------------------------- memory
def _e(id, title, *, media="movie", kind="movie", day=SOON, pop=50.0, yours="", season=0):
    e = api.entry_from_result(result(id, title, media=media, day=day, pop=pop), media, kind)
    e.yours, e.season, e.date = yours, season, day
    return e


def test_observe_first_run_is_a_snapshot_then_new_and_dated(tmp_path):
    f = tmp_path / "tv.yaml"
    film = _e(1, "Film", day=SOON)
    assert mem.observe([film], TODAY, f) == []                               # snapshot
    moved = _e(1, "Film", day=LATER)
    fresh = _e(2, "Newcomer", pop=80)
    tiny = _e(3, "Tiny", pop=2)
    got = mem.observe([moved, fresh, tiny], TODAY, f)
    kinds = {(ev["kind"], ev["title"]) for ev in got}
    assert kinds == {("date", "Film"), ("new", "Newcomer")}                  # tiny films aren't news
    assert next(ev for ev in got if ev["kind"] == "date")["old_when"] == SOON
    assert mem.observe([moved, fresh, tiny], TODAY, f) == []                 # nothing twice


def test_a_season_of_yours_is_new_only_for_a_show_you_already_had(tmp_path):
    f = tmp_path / "tv.yaml"
    rookie9 = _e(10, "The Rookie", media="tv", kind="season", season=9, yours="The Rookie", pop=5)
    mem.observe([rookie9], TODAY, f)                                         # snapshot
    rookie10 = _e(10, "The Rookie", media="tv", kind="season", season=10, day="", yours="The Rookie", pop=5)
    added_show = _e(11, "Fallout", media="tv", kind="season", season=3, day="", yours="Fallout", pop=5)
    got = mem.observe([rookie9, rookie10, added_show], TODAY, f)
    assert [(ev["kind"], ev["title"], ev["id"]) for ev in got] == [("new", "The Rookie", "tv:10:s10")]
    dated = _e(11, "Fallout", media="tv", kind="season", season=3, day=SOON, yours="Fallout", pop=5)
    got = mem.observe([dated], TODAY, f)
    assert [(ev["kind"], ev["title"]) for ev in got] == [("date", "Fallout")]


def test_notify_sends_only_yours_added_and_real_news_about_your_shows(tmp_path):
    f = tmp_path / "tv.yaml"
    mem.observe([_e(1, "Film"), _e(5, "Your Show", media="tv", kind="season", season=2, day="", yours="Your Show")],
                TODAY, f)
    mem.observe([_e(1, "Film", day=LATER), _e(2, "Big New Film", pop=90),
                 _e(5, "Your Show", media="tv", kind="season", season=2, day=SOON, yours="Your Show")], TODAY, f)
    yours_news = _headline("'Your Show' Renewed For Season 3")
    yours_news.yours = "Your Show"
    chatter = _headline("'Your Show' Star Talks About Her Dog")
    chatter.yours = "Your Show"
    sent = []
    n = mem.notify([yours_news, chatter], TODAY, send=lambda text: sent.append(text) or True, data_file=f)
    assert n == 1 + 1 and len(sent) == 1
    assert "Your Show" in sent[0] and "Renewed" in sent[0]
    assert "Big New Film" not in sent[0] and "Her Dog" not in sent[0] and ">Film<" not in sent[0]
    assert mem.notify([yours_news], TODAY, send=lambda text: sent.append(text) or True, data_file=f) == 0


# ---------------------------------------------------------------- 👁 tracking / ➕
def test_plus_adds_series_and_dated_films_tracks_undated_films(tmp_path):
    f = tmp_path / "tv.yaml"
    entries = {"tv:5": _e(5, "The Pitt", media="tv", kind="season", season=3),
               "movie:6": _e(6, "Dated Film", day=SOON),
               "movie:7": _e(7, "Undated Film", day="", yours="Older Film")}
    wl = watchlist(("Some Show", 1, "tv"))
    msg, style, entry, redraw = track.plus("tv:5", "The Pitt", TODAY, f, wl, look=entries.get)
    assert entry == {"show_name": "The Pitt", "media_type": "tv", "tmdb_id": 5, "is_anime": False} and redraw
    msg, style, entry, redraw = track.plus("movie:6", "Dated Film", TODAY, f, wl, look=entries.get)
    assert entry["media_type"] == "movie" and entry["raw_release_date"] == SOON
    msg, style, entry, redraw = track.plus("movie:7", "Undated Film", TODAY, f, wl, look=entries.get)
    assert entry is None and msg.startswith("👁 Tracking") and redraw
    assert track.tracked(f)["movie:7"]["status"] == track.WAITING
    msg, *_ = track.plus("movie:7", "Undated Film", TODAY, f, wl, look=entries.get)
    assert msg.startswith("👁 Stopped") and "movie:7" not in track.tracked(f)


def test_plus_knows_whats_on_the_calendar_and_ignores_id_clashes(tmp_path):
    f = tmp_path / "tv.yaml"
    wl = watchlist(("Dated Film", 6, "movie"), ("A Show", 8, "tv"))
    msg, style, entry, _ = track.plus("movie:6", "Dated Film", TODAY, f, wl, look=lambda k: _e(6, "Dated Film"))
    assert entry is None and "already on your calendar" in msg
    # a film whose TMDB id equals a calendar *show's* id is not that show
    msg, style, entry, _ = track.plus("movie:8", "Other Film", TODAY, f, wl, look=lambda k: _e(8, "Other Film"))
    assert entry is not None


def test_check_adds_tracked_films_once_they_have_a_date(tmp_path):
    f = tmp_path / "tv.yaml"
    track.track(_e(7, "Undated Film", day=""), TODAY, f)
    writes = []
    got = track.check(TODAY, f, write=lambda name, entry: writes.append((name, entry)) or (True, "ok", False),
                      watchlist=watchlist(), details=lambda i: result(7, "Undated Film", day=""))
    assert got == [] and writes == []
    got = track.check(TODAY, f, write=lambda name, entry: writes.append((name, entry)) or (True, "ok", False),
                      watchlist=watchlist(), details=lambda i: result(7, "Undated Film", day=LATER))
    assert writes == [("Undated Film", {"show_name": "Undated Film", "media_type": "movie", "tmdb_id": 7,
                                        "is_anime": False, "raw_release_date": LATER,
                                        "url": "https://www.themoviedb.org/movie/7"})]
    assert track.tracked(f)["movie:7"]["status"] == track.ADDED
    assert [ev["kind"] for ev in got] == ["added"] and mem.last_change["stamp"] > 0


# ---------------------------------------------------------------- panel
def _radar():
    return api.ScreenRadar(
        movies=[_e(100, "Avengers: Secret Wars", pop=104), _e(101, "Zelda", pop=34), _e(102, "Tiny", pop=3)],
        series=[_e(200, "Neuromancer", media="tv", kind="new", pop=7)],
        returning=[_e(300, "The Pitt", media="tv", kind="season", season=3, pop=61),
                   _e(301, "The Rookie", media="tv", kind="season", season=9, pop=170)],
        trending=[_e(400, "Avengers: Doomsday", day=PAST, pop=1200), _e(401, "Harry Potter", media="tv", kind="show", day=PAST)])


def test_panel_sections_buttons_and_yours():
    from tv_calendar.ui.screen_radar import build_screen_radar

    yours = [_e(301, "The Rookie", media="tv", kind="season", season=9, yours="The Rookie", pop=170),
             _e(500, "Avengers 7", day="", yours="Avengers: Doomsday", pop=20)]
    wl = watchlist(("The Rookie", 301, "tv"), ("Avengers: Doomsday", 400, "movie"))
    out = _text(build_screen_radar(_radar(), yours, [], wl, [], TODAY, datetime.now()))
    for part in ("tvc-spot", "🔗 For you", "⏳ Most awaited films", "🔥 Trending now", "📺 Coming back", "✨ New series"):
        assert part in out, part
    assert "screen|movie:101|Zelda" in out and "screen|tv:300|The Pitt" in out       # ➕ films and shows
    assert "screen|movie:500|Avengers 7" in out and "👁 Track" in out                  # undated film of yours
    assert "screen|tv:301|" not in out and "✓ On your calendar" in out                # your season: its row has it
    assert out.count("The Rookie") >= 1 and "Next after Avengers: Doomsday" in out
    # 🎬 Films only: no series sections
    films = _text(build_screen_radar(_radar(), yours, [], wl, [], TODAY, datetime.now(), show="movie"))
    assert "📺 Coming back" not in films and "✨ New series" not in films and "⏳ Most awaited films" in films
    shows = _text(build_screen_radar(_radar(), yours, [], wl, [], TODAY, datetime.now(), show="tv"))
    assert "⏳ Most awaited films" not in shows and "📺 Coming back" in shows and "🔥 Trending now" in shows


def test_panel_badges_new_section_and_tracking_strip():
    from tv_calendar.ui.screen_radar import build_screen_radar

    events = [{"day": TODAY.isoformat(), "kind": "new", "id": "movie:101", "title": "Zelda", "key": "new|movie:101"},
              {"day": TODAY.isoformat(), "kind": "date", "id": "movie:100", "title": "Avengers: Secret Wars",
               "old_when": SOON, "key": "date|movie:100|x"}]
    tracking = {"movie:900": {"title": "Batman III", "status": track.WAITING, "since": TODAY.isoformat(), "when": "Date TBA"}}
    out = _text(build_screen_radar(_radar(), [], [], watchlist(), events, TODAY, datetime.now(), tracking=tracking))
    assert "🆕 New on the radar" in out and "📅 Date moved" in out
    assert "👁 Tracking" in out and "screen|movie:900|Batman III|strip" in out
    assert "⭐ Date announced" in out or "⭐ New on the radar" in out                  # a change is the spotlight


def test_layout_has_the_button_and_window():
    from tv_calendar.ui import mobile, page_flip
    from tv_calendar.ui.layout import build_layout

    text = str(build_layout(calendar_grid=[]))
    assert "'open-screen-radar-btn'" in text and "'screen-radar-modal'" in text and "'screen-radar-show'" in text
    assert page_flip.STAGE_WINDOWS["open-screen-radar-btn"] == "screen-radar-modal"
    assert "open-screen-radar-btn" in mobile.TOOLBAR_ORDER


def test_updates_feed_lists_only_your_titles(tmp_path):
    from tv_calendar.domain import updates_feed

    f = tmp_path / "tv.yaml"
    mem.observe([_e(1, "Film"), _e(5, "Your Show", media="tv", kind="season", season=2, day="", yours="Your Show")], TODAY, f)
    mem.observe([_e(1, "Film", day=LATER),
                 _e(5, "Your Show", media="tv", kind="season", season=2, day=SOON, yours="Your Show")], TODAY, f)
    items = [i for i in updates_feed.collect(f, TODAY) if i.icon == "🎬"]
    assert [(i.name, i.headline) for i in items] == [("Your Show", "Date announced")]
