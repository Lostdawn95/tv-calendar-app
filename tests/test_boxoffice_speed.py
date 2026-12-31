"""Movie Box Office: each button's rows are cached, so only the first click
waits on the network. Before, every click refetched ~110 TMDB records for Marvel
(~1.2 s) and crawled the Box Office Mojo franchises one film at a time with a
0.3 s pause (7-11 s)."""
from __future__ import annotations

import pandas as pd

from tv_calendar import func
from tv_calendar.callbacks import boxoffice
from tv_calendar.infra import cache


def test_marvel_rows_are_fetched_once_then_served_from_cache(monkeypatch):
    calls = []
    monkeypatch.setattr(func, "fetch_marvel_movies_tmdb_only",
                        lambda: calls.append(1) or [{"id": 1}, {"id": 2}])
    monkeypatch.setattr(boxoffice, "get_movie_details", lambda mid: {
        "id": mid, "title": f"Film {mid}", "release_date": "2019-04-26", "budget": 100,
        "revenue": 300, "profit": 200, "poster_path": "/p.jpg"})
    cache.invalidate_all()

    first = boxoffice.studio_rows("marvel")
    second = boxoffice.studio_rows("marvel")

    assert len(calls) == 1
    assert [r["title"] for r in first] == [r["title"] for r in second] == ["Film 1 (2019)", "Film 2 (2019)"]
    cache.invalidate_all()


def test_franchise_lookups_run_in_parallel_without_the_old_pause(monkeypatch):
    import time
    from tv_calendar.api import boxoffice as bo

    class Resp:
        status_code = 200
        text = "<table><tr><th>#</th></tr>" + "".join(
            f"<tr><td>{i}</td><td>Film {i}</td></tr>" for i in range(12)) + "</table>"

    monkeypatch.setattr(bo.http, "get", lambda *a, **kw: Resp())

    def slow_record(name):
        time.sleep(0.1)
        return {"Name": name, "Date": "2020-01-01", "Budget": 1, "Worldwide Gross": 2, "Profit": 1,
                "Poster URL": None, "TMDb URL": "u"}

    monkeypatch.setattr(bo, "_franchise_record", slow_record)
    t = time.time()
    df = bo.get_franchise_movies_df("Star Wars")
    assert len(df) == 12
    assert time.time() - t < 0.6          # 12 x 0.1 s one by one would be 1.2 s+


def test_box_office_buttons_all_have_a_source():
    assert set(boxoffice.BOX_OFFICE_STUDIOS) == {"marvel", "dc", "starwars", "avp", "jurassic", "middleearth"}
