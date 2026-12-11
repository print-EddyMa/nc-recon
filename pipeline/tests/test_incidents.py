"""Recent-event suggestions (ops/collect/incidents.py): offline, no network."""
from __future__ import annotations

import io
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


def test_news_keeps_disaster_headlines_dedupes_and_reads_the_county(monkeypatch):
    rss = """<rss><channel>
<item><title>Crews survey storm damage in Cleveland County after tornado - WBTV</title><link>https://n/1</link>
<pubDate>Fri, 11 Dec 2026 01:00:00 GMT</pubDate><source url="https://wbtv.com">WBTV</source></item>
<item><title>Crews survey storm damage in Cleveland County after tornado - WSOC</title><link>https://n/2</link>
<pubDate>Fri, 11 Dec 2026 02:00:00 GMT</pubDate><source url="https://wsoc.com">WSOC</source></item>
<item><title>Panthers win at home - Observer</title><link>https://n/3</link>
<pubDate>Fri, 11 Dec 2026 02:00:00 GMT</pubDate><source url="https://x">Observer</source></item>
</channel></rss>"""

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(incidents.urllib.request, "urlopen", lambda *a, **k: R(rss.encode()))
    out = incidents.news()
    assert len(out) == 1          # the sports story has no hazard word; the repeat headline is dropped
    assert out[0]["hazard"] == "tornado" and out[0]["county"] == "Cleveland" and out[0]["outlet"] == "WBTV"
    assert out[0]["title"].endswith("after tornado") and out[0]["date"] == "2026-12-11"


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
