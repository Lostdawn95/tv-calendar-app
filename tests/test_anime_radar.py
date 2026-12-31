"""📡 Anime radar: AniList lists, change memory, headlines, the panel."""
from __future__ import annotations

import json
from datetime import date, datetime

import pandas as pd
import pytest

from tv_calendar.api import anime_radar as api
from tv_calendar.domain.watchlist import WatchlistIndex
from tv_calendar.sync import anime_radar as mem

TODAY = date(2026, 12, 25)


def media(id, title, *, romaji=None, fmt="TV", status="NOT_YET_RELEASED", pop=1000, trending=1,
          start=(None, None, None), season=None, trailer=None, prequel=None, prequel_pop=0, poster="https://x/p.jpg"):
    y, m, d = start
    edges = []
    if prequel:
        edges.append({"relationType": "PREQUEL",
                      "node": {"id": id + 100000, "type": "ANIME", "popularity": prequel_pop,
                               "title": {"english": prequel, "romaji": None}}})
    return {"id": id, "idMal": id + 5, "siteUrl": f"https://anilist.co/anime/{id}",
            "title": {"english": title, "romaji": romaji or title}, "format": fmt, "status": status,
            "popularity": pop, "trending": trending, "startDate": {"year": y, "month": m, "day": d},
            "season": season, "seasonYear": y, "episodes": None, "averageScore": None, "genres": ["Action"],
            "bannerImage": None, "coverImage": {"large": poster, "extraLarge": poster, "color": None},
            "studios": {"nodes": [{"name": "MAPPA"}]}, "description": "A <i>story</i>.<br>",
            "trailer": {"id": trailer, "site": "youtube"} if trailer else None,
            "nextAiringEpisode": None, "relations": {"edges": edges}}


JJK = media(500, "JUJUTSU KAISEN Season 4", pop=31000, start=(2027, 10, None), trailer="jjk1",
            prequel="JUJUTSU KAISEN Season 3", prequel_pop=200000)
CSM_MOVIE = media(510, "Chainsaw Man: Assassins Arc", fmt="MOVIE", pop=34000, start=(2027, None, None),
                  prequel="Chainsaw Man", prequel_pop=300000)
SMALL = media(520, "Tiny Show", pop=300, start=(2027, 4, None))
BIG_NEW = media(530, "Kagurabachi", pop=40000, start=(2027, 4, 3), trailer="kg1")
AIRING = media(540, "Black Clover Season 2", status="RELEASING", pop=120000, trending=92,
               start=(2026, 10, 3), prequel="Black Clover", prequel_pop=500000)


def body(announced=(), fresh=(), trending=()):
    return {"data": {"announced": {"media": list(announced)}, "fresh": {"media": list(fresh)},
                     "trending": {"media": list(trending)}}}


def watchlist(*names):
    return WatchlistIndex(pd.DataFrame([{"Name": n, "TMDB ID": i + 1, "Type": "tv"} for i, n in enumerate(names)]))


# ---------------------------------------------------------------- entries
def test_entry_fields():
    radar = api.parse_radar(body([JJK, CSM_MOVIE, BIG_NEW], [SMALL], [AIRING]))
    jjk, csm, kg = radar.announced
    assert jjk.kind == "sequel" and jjk.kind_label == "🔁 New season"
    assert csm.kind == "movie" and csm.kind_label == "🎬 Movie"
    assert kg.kind == "new" and kg.kind_label == "✨ New anime"
    assert jjk.clout == 200000 and kg.clout == 40000
    assert jjk.when_text() == "Oct 2027" and jjk.date_key == "2027-10"
    assert csm.when_text() == "2027" and csm.date_key == "2027"
    assert kg.start == date(2027, 4, 3) and kg.countdown(TODAY) == "in 99 days"
    assert jjk.synopsis == "A story."
    assert jjk.trailer == "jjk1" and jjk.studios == ["MAPPA"]
    assert [e.id for e in radar.all()] == [500, 510, 530, 520, 540]
    assert radar.trending[0].released


def test_fetch_radar_raises_on_errors(monkeypatch):
    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"errors": [{"message": "Too Many Requests"}]}

    monkeypatch.setattr(api.http, "post", lambda *a, **k: R())
    api.fetch_radar.cache_clear()
    with pytest.raises(RuntimeError):
        api.fetch_radar()


# ---------------------------------------------------------------- memory
def test_first_run_is_a_silent_snapshot(tmp_path):
    f = tmp_path / "tv_shows.yaml"
    radar = api.parse_radar(body([JJK, BIG_NEW], [SMALL]))
    assert mem.observe(radar, watchlist(), TODAY, data_file=f) == []
    data = json.loads(mem.store_path(f).read_text(encoding="utf-8"))
    assert data["baseline"] == TODAY.isoformat() and data["max_id"] == 530
    assert set(data["seen"]) == {"500", "530", "520"}


def test_changes_are_recorded_once(tmp_path):
    f = tmp_path / "tv_shows.yaml"
    mem.observe(api.parse_radar(body([JJK, BIG_NEW], [SMALL])), watchlist(), TODAY, data_file=f)

    jjk_dated = media(500, "JUJUTSU KAISEN Season 4", pop=31000, start=(2027, 10, 2), trailer="jjk2",
                      prequel="JUJUTSU KAISEN Season 3", prequel_pop=200000)
    new_movie = media(600, "Chainsaw Man: Assassins Arc", fmt="MOVIE", pop=900, start=(2027, None, None),
                      prequel="Chainsaw Man", prequel_pop=300000)
    new_small = media(601, "Obscure", pop=50)
    climbing_old = media(400, "Old Entry", pop=90000)       # older id: not "new"
    radar = api.parse_radar(body([jjk_dated, BIG_NEW, climbing_old], [new_small, new_movie]))
    found = mem.observe(radar, watchlist(), date(2026, 12, 26), data_file=f)
    kinds = sorted((ev["kind"], ev["id"]) for ev in found)
    assert kinds == [("date", 500), ("new", 600), ("trailer", 500)]
    assert mem.observe(radar, watchlist(), date(2026, 12, 26), data_file=f) == []
    events = mem.recent_events(f, date(2026, 12, 27))
    assert len(events) == 3
    assert mem.badges_by_id(events)[500]["kind"] == "date"


def test_year_only_date_is_not_news_but_small_yours_is(tmp_path):
    f = tmp_path / "tv_shows.yaml"
    show = media(700, "Little Show Season 2", pop=500, prequel="Little Show", prequel_pop=900)
    mem.observe(api.parse_radar(body([show])), watchlist("Little Show"), TODAY, data_file=f)
    year_only = media(700, "Little Show Season 2", pop=500, start=(2027, None, None),
                      prequel="Little Show", prequel_pop=900)
    assert mem.observe(api.parse_radar(body([year_only])), watchlist("Little Show"), TODAY, data_file=f) == []
    dated = media(700, "Little Show Season 2", pop=500, start=(2027, 7, None), prequel="Little Show", prequel_pop=900)
    found = mem.observe(api.parse_radar(body([dated])), watchlist("Little Show"), TODAY, data_file=f)
    assert [(ev["kind"], ev["yours"]) for ev in found] == [("date", "Little Show")]
    # ...but nobody cares about a small show you don't watch
    assert mem.observe(api.parse_radar(body([media(700, "Little Show Season 2", pop=500, start=(2027, 7, 1),
                                                    prequel="Little Show", prequel_pop=900)])),
                       watchlist(), TODAY, data_file=f) == []


def test_notify_sends_once_and_retries_failures(tmp_path):
    f = tmp_path / "tv_shows.yaml"
    mem.observe(api.parse_radar(body([JJK])), watchlist(), TODAY, data_file=f)
    mem.observe(api.parse_radar(body([JJK], [media(900, "Dandadan Movie", fmt="MOVIE", pop=14000, trailer="dd",
                                                   prequel="DAN DA DAN Season 3", prequel_pop=60000)])),
                watchlist("Dan Da Dan Season 3"), TODAY, data_file=f)
    head = api.Headline(title="Dan Da Dan Movie Reveals Teaser", url="https://n/1", source="ANN",
                        published=datetime(2026, 12, 25, 9), yours="Dan Da Dan Season 3")
    assert mem.notify([head], TODAY, datetime(2026, 12, 25, 12), send=lambda t: False, data_file=f) == 0
    sent = []
    n = mem.notify([head], TODAY, datetime(2026, 12, 25, 12), send=lambda t: sent.append(t) or True, data_file=f)
    assert n == 2 and len(sent) == 1
    text = sent[0]
    assert "🆕" in text and "Dandadan Movie" in text and "youtube.com/watch?v=dd" in text
    assert "you watch Dan Da Dan Season 3" in text and "📰" in text and "https://n/1" in text
    assert mem.notify([head], TODAY, datetime(2026, 12, 25, 12), send=lambda t: sent.append(t) or True, data_file=f) == 0


def test_notify_off_without_telegram(tmp_path, monkeypatch):
    f = tmp_path / "tv_shows.yaml"
    mem.reset_for_tests()
    assert mem.pings_ready() is False
    assert mem.notify([], TODAY, data_file=f) == 0


# ---------------------------------------------------------------- headlines
ANN_RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Jujutsu Kaisen Season 4 Anime Reveals Trailer, October 2027 Debut</title>
 <link>https://ann/jjk</link><pubDate>Thu, 24 Dec 2026 10:00:00 -0500</pubDate><category>Anime</category>
 <description>The &lt;b&gt;official&lt;/b&gt; site...</description></item>
<item><title>Some Manga Ends</title><link>https://ann/m</link><pubDate>Thu, 24 Dec 2026 09:00:00 -0500</pubDate>
 <category>Manga</category></item>
<item><title>Tiny Anime Casts Someone</title><link>https://ann/t</link><pubDate>Wed, 23 Dec 2026 09:00:00 -0500</pubDate>
 <category>Anime</category></item>
</channel></rss>"""
MAL_RSS = b"""<?xml version="1.0"?><rss xmlns:media="http://search.yahoo.com/mrss/"><channel>
<item><title>'Jujutsu Kaisen' Season 4 Reveals Trailer, October 2027 Debut</title>
 <link>https://mal/1?_location=rss</link><pubDate>Thu, 24 Dec 2026 16:00:00 +0000</pubDate>
 <media:thumbnail>https://cdn.myanimelist.net/x.jpg</media:thumbnail></item>
<item><title>Light Novel 'Something' Concludes</title><link>https://mal/2</link>
 <pubDate>Thu, 24 Dec 2026 16:00:00 +0000</pubDate></item>
<item><title>'Chainsaw Man' Movie Announced</title><link>https://mal/3</link>
 <pubDate>Fri, 25 Dec 2026 06:00:00 +0000</pubDate></item>
</channel></rss>"""


def test_feeds_are_filtered_tagged_and_deduped():
    ann = api.parse_feed("ANN", ANN_RSS)
    mal = api.parse_feed("MAL", MAL_RSS)
    assert [h.url for h in ann] == ["https://ann/jjk", "https://ann/t"]
    assert [h.url for h in mal] == ["https://mal/1", "https://mal/3"]
    assert set(ann[0].tags) >= {"season", "trailer", "date"} and mal[1].tags == ["film"]
    assert ann[0].summary.startswith("The official")
    merged = api.dedupe(ann + mal)
    urls = [h.url for h in merged]
    assert "https://mal/1" in urls and "https://ann/jjk" not in urls       # one JJK story, the one with a picture
    assert urls[0] == "https://mal/3"                                       # newest first


def test_doctype_feed_is_refused():
    with pytest.raises(ValueError):
        api.parse_feed("ANN", b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss/>')


def test_annotate_marks_big_and_yours():
    radar = api.parse_radar(body([JJK, CSM_MOVIE, SMALL]))
    heads = api.dedupe(api.parse_feed("ANN", ANN_RSS) + api.parse_feed("MAL", MAL_RSS))
    api.annotate(heads, radar, ["Chainsaw Man"])
    by = {h.url: h for h in heads}
    assert by["https://mal/1"].big and by["https://mal/1"].match.id == 500 and by["https://mal/1"].yours is None
    assert by["https://mal/3"].yours == "Chainsaw Man" and by["https://mal/3"].big
    assert not by["https://ann/t"].big and by["https://ann/t"].match is None


def test_same_story_in_two_languages_is_shown_once():
    sword = media(950, "Tensei Shitara Ken Deshita 3rd Season", pop=3600,
                  prequel="Reincarnated as a Sword Season 2", prequel_pop=61000)
    radar = api.parse_radar(body([], [sword]))
    heads = [api.Headline(title="'Tensei shitara Ken deshita' Third Season in Production", url="https://mal/9",
                          source="MAL", published=datetime(2026, 12, 23, 7), thumb="https://cdn/x.jpg",
                          tags=api.tag_headline("'Tensei shitara Ken deshita' Third Season in Production")),
             api.Headline(title="Reincarnated as a Sword Anime Gets 3rd Season", url="https://ann/9", source="ANN",
                          published=datetime(2026, 12, 23, 12),
                          tags=api.tag_headline("Reincarnated as a Sword Anime Gets 3rd Season"))]
    assert heads[0].tags == ["season"]                    # "in production" of a season isn't a new anime
    out = api.annotate(heads, radar)
    assert [h.url for h in out] == ["https://ann/9"] and out[0].big


def test_for_you_orders_by_what_is_known_of_the_date():
    a = api.entry_from_media(media(1, "A", start=(2027, None, None)))
    b = api.entry_from_media(media(2, "B", start=(2027, 4, None)))
    c = api.entry_from_media(media(3, "C"))
    d = api.entry_from_media(media(4, "D", start=(2027, 1, 18)))
    assert [e.title for e in sorted([a, b, c, d], key=lambda e: e.sort_date)] == ["D", "B", "A", "C"]


def test_title_keys_core_names():
    assert "jujutsu kaisen" in api.title_keys("Jujutsu Kaisen: The Culling Game Part 2")
    assert "frieren" in api.title_keys("Frieren: Beyond Journey's End Season 2")
    assert api.title_keys("Love") == set() and api.title_keys("Dune") == set()


# ---------------------------------------------------------------- panel
def _text(component) -> str:
    return json.dumps(component.to_plotly_json(), default=str, ensure_ascii=False)


def test_radar_panel_sections():
    from tv_calendar.ui.anime_radar import build_radar

    radar = api.parse_radar(body([JJK, BIG_NEW], [CSM_MOVIE, SMALL], [AIRING]))
    heads = api.annotate(api.dedupe(api.parse_feed("MAL", MAL_RSS)), radar, ["Jujutsu Kaisen"])
    events = [{"day": "2026-12-24", "id": 530, "kind": "trailer", "key": "trailer|530|kg1", "title": "Kagurabachi"}]
    out = _text(build_radar(radar, heads, watchlist("JUJUTSU KAISEN", "Black Clover"), events, TODAY,
                            datetime(2026, 12, 25, 12)))
    for part in ("tvc-spot", "🔗 For you", "🆕 Just announced", "⏳ Most awaited", "🔥 Trending now",
                 "📰 Headlines", "⭐ Big news", "▶ New trailer", "Continues JUJUTSU KAISEN"):
        assert part in out, part
    assert "Chainsaw Man: Assassins Arc" in out and "Tiny Show" not in out     # small fresh entries stay out
    assert "radar|530|Kagurabachi" in out                                       # ➕ for a new series
    assert "radar|500|" not in out and "On your calendar" in out                # a TV season of yours is already there
    assert "radar|510|" in out                                                  # 👁 for an undated film
    assert "anilist.co/anime/530" in out.split("tvc-spot-title")[1][:80]        # the change is the spotlight


def test_radar_panel_when_everything_is_down():
    from tv_calendar.ui.anime_radar import build_radar
    out = _text(build_radar(None, [], watchlist(), [], TODAY))
    assert "couldn't reach AniList" in out


def test_updates_feed_lists_radar_changes(tmp_path):
    from tv_calendar.domain import updates_feed

    f = tmp_path / "tv_shows.yaml"
    mem.observe(api.parse_radar(body([JJK])), watchlist(), TODAY, data_file=f)
    mem.observe(api.parse_radar(body([JJK], [media(800, "Kaiju No. 8 Season 3", pop=20000, start=(2027, 7, None),
                                                   trailer="k8", prequel="Kaiju No. 8", prequel_pop=150000)])),
                watchlist(), TODAY, data_file=f)
    items = [i for i in updates_feed.collect(f, TODAY) if i.key.startswith("r|")]
    assert len(items) == 1
    it = items[0]
    assert it.icon == "🌸" and it.headline == "Just announced" and it.name == "Kaiju No. 8 Season 3"
    assert "Jul 2027" in it.detail and it.href == "https://anilist.co/anime/800" and it.image


def test_coming_up_hides_quiet_premieres():
    from tv_calendar.ui import anime_chart as chart

    def rec(title, pop, start):
        return {"title": title, "title_english": title, "popularity": pop, "start_date": start,
                "url": f"https://anilist.co/{title}", "format": "TV"}
    recs = [rec("Loud One", 40000, "2027-01-05"), rec("Quiet One", 400, "2027-01-06"),
            rec("My Quiet Show", 300, "2027-01-07")]
    wl = watchlist("My Quiet Show")
    hidden = _text(chart.build_coming_up(recs, "tv", wl, TODAY, show_quiet=False))
    assert "Loud One" in hidden and "My Quiet Show" in hidden and "Quiet One" not in hidden
    assert "1 quiet one hidden" in hidden
    shown = _text(chart.build_coming_up(recs, "tv", wl, TODAY, show_quiet=True))
    assert "Quiet One" in shown


def test_modal_opens_on_the_radar(monkeypatch):
    from tv_calendar.callbacks import mal

    monkeypatch.setattr(api, "fetch_radar", lambda: api.parse_radar(body([JJK, BIG_NEW], [CSM_MOVIE], [AIRING])))
    monkeypatch.setattr(api, "fetch_news", lambda: api.parse_feed("MAL", MAL_RSS))
    out = _text(mal._render_radar())
    assert "⏳ Most awaited" in out and "📰 Headlines" in out

    def boom():
        raise RuntimeError("down")
    monkeypatch.setattr(api, "fetch_radar", boom)
    out = _text(mal._render_radar())
    assert "AniList didn't answer" in out and "📰 Headlines" in out


# ---------------------------------------------------------------- 👁 track / ➕ add
from tv_calendar.domain import anime_track as track  # noqa: E402

UNDATED = media(1200, "Kagurabachi", pop=40000, start=(2027, None, None))
DATED = media(1200, "Kagurabachi", pop=40000, start=(2027, 4, 3))
MOVIE_DATED = media(1300, "Dandadan Movie", fmt="MOVIE", pop=14000, start=(2028, 3, 10),
                    prequel="DAN DA DAN Season 3", prequel_pop=60000)


def _found(e):
    return (777, e.title, "") if e.title == "Kagurabachi" else (None, "", "")


def test_plus_tracks_undated_and_adds_dated(tmp_path, monkeypatch):
    f = tmp_path / "tv_shows.yaml"
    undated = api.entry_from_media(UNDATED)
    monkeypatch.setattr(track, "lookup", lambda i: undated)
    msg, kind, entry, redraw = track.plus(1200, "Kagurabachi", TODAY, f, watchlist(), match=_found)
    assert entry is None and redraw and "Tracking" in msg and kind == "info"
    assert track.waiting_ids(f) == {1200}
    # a second click stops tracking
    msg, _, entry, _ = track.plus(1200, "Kagurabachi", TODAY, f, watchlist(), match=_found)
    assert "Stopped tracking" in msg and track.waiting_ids(f) == set()

    monkeypatch.setattr(track, "lookup", lambda i: api.entry_from_media(DATED))
    msg, _, entry, _ = track.plus(1200, "Kagurabachi", TODAY, f, watchlist(), match=_found)
    assert entry == {"show_name": "Kagurabachi", "media_type": "tv", "tmdb_id": 777, "is_anime": True,
                     "mal_url": "https://myanimelist.net/anime/1205"}
    # a film with a date goes straight on its release day, even without TMDB
    monkeypatch.setattr(track, "lookup", lambda i: api.entry_from_media(MOVIE_DATED))
    _, _, entry, _ = track.plus(1300, "Dandadan Movie", TODAY, f, watchlist(), match=_found)
    assert entry["media_type"] == "movie" and entry["raw_release_date"] == "2028-03-10" and entry["tmdb_id"] is None


def test_dated_series_tmdb_lacks_is_tracked_and_on_calendar_is_refused(tmp_path, monkeypatch):
    f = tmp_path / "tv_shows.yaml"
    monkeypatch.setattr(track, "lookup", lambda i: api.entry_from_media(DATED))
    msg, _, entry, _ = track.plus(1200, "Kagurabachi", TODAY, f, watchlist(), match=lambda e: (None, "", ""))
    assert entry is None and "TMDB doesn't list it yet" in msg and track.waiting_ids(f) == {1200}
    track.untrack(1200, f)
    msg, _, entry, _ = track.plus(1200, "Kagurabachi", TODAY, f, watchlist("Kagurabachi"), match=_found)
    assert entry is None and "already on your calendar" in msg


def test_background_check_adds_once_a_date_appears(tmp_path, monkeypatch):
    f = tmp_path / "tv_shows.yaml"
    track.track(api.entry_from_media(UNDATED), TODAY, data_file=f)
    written = []

    def write(name, entry):
        written.append((name, entry["tmdb_id"]))
        return True, "ok", False

    monkeypatch.setattr(api, "fetch_media", lambda ids: {1200: api.entry_from_media(UNDATED)})
    assert track.check(TODAY, f, write=write, match=_found, watchlist=watchlist()) == []
    assert written == [] and track.waiting_ids(f) == {1200}

    monkeypatch.setattr(api, "fetch_media", lambda ids: {1200: api.entry_from_media(DATED)})
    before = mem.last_change["stamp"]
    events = track.check(date(2027, 1, 2), f, write=write, match=_found, watchlist=watchlist())
    assert written == [("Kagurabachi", 777)]
    assert [ev["kind"] for ev in events] == ["added"] and mem.last_change["stamp"] > before
    assert track.waiting_ids(f) == set() and track.tracked(f)["1200"]["status"] == "added"
    # and it's announced
    sent = []
    mem.notify([], date(2027, 1, 2), send=lambda t: sent.append(t) or True, data_file=f)
    assert "✅" in sent[0] and "added to your calendar" in sent[0]
    # nothing more to do next time
    assert track.check(date(2027, 1, 3), f, write=write, match=_found, watchlist=watchlist()) == []
    assert len(written) == 1


def test_tmdb_match_checks_the_name(monkeypatch):
    e = api.entry_from_media(media(1400, "Kagurabachi", start=(2027, 4, 3)))
    monkeypatch.setattr(track.http, "get_json", lambda url, params=None, **k: {"results": [
        {"id": 1, "name": "Some Other Show", "original_name": "Other", "genre_ids": [16]},
        {"id": 2, "name": "KAGURABACHI", "original_name": "カグラバチ", "genre_ids": [16], "first_air_date": "2027-04-03"}]})
    assert track.tmdb_match(e)[:2] == (2, "KAGURABACHI")
    monkeypatch.setattr(track.http, "get_json", lambda url, params=None, **k: {"results": [
        {"id": 1, "name": "Some Other Show", "original_name": "Other", "genre_ids": [16]}]})
    assert track.tmdb_match(e) == (None, "", "")


def test_poster_buttons():
    from tv_calendar.ui.anime_radar import build_radar

    radar = api.parse_radar(body([UNDATED, MOVIE_DATED, media(1500, "Dated Show", pop=30000, start=(2027, 2, 1))]))
    tracking = {"1200": {"title": "Kagurabachi", "status": "waiting", "since": "2026-12-20", "when": "2027",
                         "poster": "https://x/p.jpg", "url": "https://anilist.co/anime/1200"}}
    out = _text(build_radar(radar, [], watchlist(), [], TODAY, tracking=tracking))
    assert "radar|1200|Kagurabachi" in out and "👁 Tracking" in out                 # followed
    assert "radar|1300|Dandadan Movie" in out and "radar|1500|Dated Show" in out    # ➕ (films too)
    assert "tvc-rc-act--add" in out and "➕ Add" in out and "radar|1200|Kagurabachi|strip" in out
    plain = _text(build_radar(radar, [], watchlist(), [], TODAY))
    assert "tvc-rc-act--track" in plain and "👁 Track" in plain and "👁 Tracking" not in plain


def test_coming_up_sorts_by_hype_by_default():
    from tv_calendar.ui import anime_chart as chart

    def rec(title, pop, start):
        return {"title": title, "title_english": title, "popularity": pop, "start_date": start,
                "url": f"https://anilist.co/{title}", "format": "TV"}
    recs = [rec("Early Small", 6000, "2027-01-02"), rec("Late Big", 70000, "2027-02-10")]
    hype = _text(chart.build_coming_up(recs, "tv", watchlist(), TODAY))
    assert "Most hyped first" in hype and hype.index("Late Big") < hype.index("Early Small")
    timeline = _text(chart.build_coming_up(recs, "tv", watchlist(), TODAY, sort="date"))
    assert timeline.index("Early Small") < timeline.index("Late Big") and "Most hyped" not in timeline


def test_sort_control_defaults_to_hype():
    from tv_calendar.ui import layout
    import inspect
    src = inspect.getsource(layout)
    assert "id='anime-chart-sort'" in src and "value='hype', inline=True, persistence='hype-default'" in src


def test_season_of_a_show_on_the_calendar(tmp_path, monkeypatch):
    f = tmp_path / "tv_shows.yaml"
    frieren = media(1600, "Frieren Season 3", pop=50000, start=(2027, 10, 2),
                    prequel="Frieren: Beyond Journey's End", prequel_pop=300000)
    wl = watchlist("Frieren: Beyond Journey's End")
    on_row = lambda e: (5, "Frieren: Beyond Journey's End", "")
    wl = WatchlistIndex(pd.DataFrame([{"Name": "Frieren: Beyond Journey's End", "TMDB ID": 5, "Type": "tv"}]))
    monkeypatch.setattr(track, "lookup", lambda i: api.entry_from_media(frieren))
    msg, _, entry, _ = track.plus(1600, "Frieren Season 3", TODAY, f, wl, match=on_row)
    assert entry is None and "that row shows the new season" in msg
    # tracked while undated; once dated, it's announced, not added twice
    track.track(api.entry_from_media(media(1600, "Frieren Season 3", pop=50000,
                                           prequel="Frieren: Beyond Journey's End", prequel_pop=300000)), TODAY, data_file=f)
    monkeypatch.setattr(api, "fetch_media", lambda ids: {1600: api.entry_from_media(frieren)})
    written = []
    events = track.check(TODAY, f, write=lambda n, e: written.append(n) or (True, "", False), match=on_row, watchlist=wl)
    assert written == [] and events[0]["on_row"] and track.waiting_ids(f) == set()
    sent = []
    mem.notify([], TODAY, send=lambda t: sent.append(t) or True, data_file=f)
    assert "row shows it" in sent[0]

def test_the_one_piece_remake_is_not_one_piece(monkeypatch):
    from tv_calendar.ui.anime_radar import build_radar

    remake = media(1700, "THE ONE PIECE", fmt="ONA", pop=36000, start=(2027, 2, 4))
    sakamoto = media(1701, "SAKAMOTO DAYS Season 2", pop=37000, start=(2027, 1, 18))
    wl = watchlist("One Piece", "SAKAMOTO DAYS")
    radar = api.parse_radar(body([remake, sakamoto]))
    e, s = radar.announced
    assert mem.yours_for(e, wl) is None and mem.yours_for(s, wl) == "SAKAMOTO DAYS"
    out = _text(build_radar(radar, [], wl, [], TODAY))
    assert "radar|1700|THE ONE PIECE" in out and "Continues One Piece" not in out
    # and TMDB's old "One Piece" isn't taken for it
    monkeypatch.setattr(track.http, "get_json", lambda url, params=None, **k: {"results": [
        {"id": 37854, "name": "One Piece", "original_name": "ONE PIECE", "genre_ids": [16]},
        {"id": 999, "name": "The One Piece", "original_name": "THE ONE PIECE", "genre_ids": [16]}]})
    assert track.tmdb_match(e)[0] == 999
    entry, why = track.calendar_entry(e, wl)
    assert entry is not None and entry["tmdb_id"] == 999


def test_the_one_piece_next_to_one_piece_on_the_calendar():
    """Both on the calendar: "One Piece" (first row) and "THE ONE PIECE" (the
    remake) share a loose name key, but each is found by its exact name."""
    from tv_calendar.ui.anime_radar import build_radar

    wl = WatchlistIndex(pd.DataFrame([{"Name": "One Piece", "TMDB ID": 37854, "Type": "tv"},
                                      {"Name": "THE ONE PIECE", "TMDB ID": 241709, "Type": "tv"}]))
    assert wl.find_exact("THE ONE PIECE").name == "THE ONE PIECE"
    assert wl.find_exact("The One Piece").name == "THE ONE PIECE"
    assert wl.find_exact("One Piece").name == "One Piece"
    assert wl.find_series_exact("THE ONE PIECE Season 2").name == "THE ONE PIECE"
    assert wl.find_series_exact("One Piece Film Red").name == "One Piece"
    remake = media(171630, "THE ONE PIECE", fmt="ONA", pop=78000, start=(2027, 2, 4))
    out = _text(build_radar(api.parse_radar(body([remake], [], [])), [], wl, [], TODAY, datetime(2026, 12, 25, 12)))
    assert "radar|171630|" not in out and "On your calendar" in out