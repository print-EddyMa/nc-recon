"""Recent-event suggestions (ops/collect/incidents.py): offline, no network."""
from __future__ import annotations

import os
import sys

from fastapi.testclient import TestClient

from terratriage.ops.collect import incidents

HERE = os.path.dirname(os.path.abspath(__file__))


def _lsr(typetext, county, lon, lat, valid, city="2 N Town", remark=""):
    return {"properties": {"typetext": typetext, "county": county, "lon": lon, "lat": lat, "valid": valid,
                           "city": city, "remark": remark}}


def test_storm_reports_group_damage_by_county_and_skip_measurements(monkeypatch):
    feats = [
        _lsr("FLASH FLOOD", "Catawba", -81.30, 35.70, "2026-12-07T20:00:00Z", remark="Road washed out"),
        _lsr("FLASH FLOOD", "Catawba", -81.34, 35.74, "2026-12-07T21:00:00Z"),
        _lsr("TORNADO", "Cleveland", -81.5, 35.3, "2026-12-10T22:00:00Z"),
        _lsr("NON-TSTM WND GST", "Dare", -75.6, 35.9, "2026-12-01T00:00:00Z"),   # a gust: weather, not damage
        _lsr("SNOW", "Avery", -81.9, 36.1, "2026-12-02T00:00:00Z"),
    ]
    monkeypatch.setattr(incidents, "http_json", lambda *a, **k: {"features": feats})
    out = incidents.storm_reports("NC")
    assert [(x["hazard"], x["county"], x["count"]) for x in out] == [("flash_flood", "Catawba", 2), ("tornado", "Cleveland", 1)]
    ff = out[0]
    assert ff["title"] == "Flash flooding in Catawba County"
    assert ff["begin"] == "2026-12-07" and ff["lon"] == -81.32 and ff["remark"] == "Road washed out"


def test_news_merges_bing_and_google_keeps_images_and_reads_the_county(monkeypatch):
    bing = [{"title": "Crews survey storm damage in Cleveland County after tornado", "date": "Fri, 11 Dec 2026 01:00:00 GMT",
             "link": "https://www.bing.com/news/apiclick.aspx?url=https%3a%2f%2fwbtv.com%2fstory&c=1", "bsource": "WBTV",
             "image": "http://www.bing.com/th?id=ONUT.abc&pid=News", "source": ""},
            {"title": "Panthers win at home", "date": "Fri, 11 Dec 2026 02:00:00 GMT", "link": "https://x",
             "bsource": "Observer", "image": "", "source": ""}]
    google = [{"title": "Crews survey storm damage in Cleveland County after tornado - WSOC", "source": "WSOC",
               "date": "Fri, 11 Dec 2026 02:00:00 GMT", "link": "https://news.google.com/x", "bsource": "", "image": ""},
              {"title": "Flash flood warning for Burke County - WLOS", "source": "WLOS",
               "date": "Thu, 10 Dec 2026 02:00:00 GMT", "link": "https://news.google.com/y", "bsource": "", "image": ""}]
    monkeypatch.setattr(incidents, "_now", lambda: incidents.datetime(2026, 12, 11, 12, tzinfo=incidents.timezone.utc))
    monkeypatch.setattr(incidents, "_rss", lambda url: bing if "bing.com" in url else google)
    out = incidents.news()
    assert [x["title"] for x in out] == ["Crews survey storm damage in Cleveland County after tornado",
                                         "Flash flood warning for Burke County"]   # no sports, no repeat
    first = out[0]
    assert first["hazard"] == "tornado" and first["county"] == "Cleveland" and first["outlet"] == "WBTV"
    assert first["image"] == "https://www.bing.com/th?id=ONUT.abc&pid=News"   # https, Bing's thumbnail only
    assert first["url"] == "https://wbtv.com/story"                           # the publisher, not the redirect
    assert out[1]["county"] == "Burke" and out[1]["image"] is None


def test_news_is_about_north_carolina():
    ok = lambda t, u="https://x/story", o="": incidents._in_nc(t, u, "2026-12-01", o)  # noqa: E731
    assert ok("Flooding closes roads in Asheville") and ok("Tornado hits Burke County", o="WLOS")
    assert not ok("Tornado hits Burke County", o="Augusta Chronicle")        # Georgia's Burke County
    assert not ok("Texas tornado leaves thousands without power")
    assert not ok("North Carolina flooding", "https://x/2026/10/11/story")   # an old story, re-dated by the feed


def test_report_places_read_as_towns():
    assert [incidents._place(x) for x in ("1 E ANDREWS", "2.5 SSW Lake Lure", "BOONE")] == ["Andrews", "Lake Lure", "Boone"]


def test_route_serves_the_cache_and_names_failed_sources(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("upstream down")

    monkeypatch.setattr(incidents, "storm_reports", lambda s: [{"kind": "reports", "title": "x"}])
    monkeypatch.setattr(incidents, "declarations", boom)
    monkeypatch.setattr(incidents, "imagery_flights", lambda s: [])
    monkeypatch.setattr(incidents, "news", lambda: [])
    incidents._cache.clear()
    d = incidents.suggestions("NC", refresh=True)
    assert d["reports"] == [{"kind": "reports", "title": "x"}] and d["declarations"] == []
    assert {s["name"]: s["ok"] for s in d["sources"]} == {"reports": True, "declarations": False, "imagery": True, "news": True}
    sys.path.insert(0, os.path.join(HERE, ".."))
    import server

    r = TestClient(server.app).get("/ops/suggestions?state=NC")
    assert r.status_code == 200 and r.json()["reports"][0]["title"] == "x"
    assert TestClient(server.app).get("/ops/suggestions?state=ZZ").status_code == 400
    incidents._cache.clear()
