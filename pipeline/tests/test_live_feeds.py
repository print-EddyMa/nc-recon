"""Live watch-floor feeds (ops/collect/live_feeds.py) against dated fixtures
captured 2026-12-08. No network: every upstream call is routed to a file."""
import copy
import json
import os

import pytest

from terratriage.ops import guard
from terratriage.ops.collect import live_feeds as lf
from terratriage.ops.collect.base import Health

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def _load(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return json.load(fh)


def _text(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return fh.read()


@pytest.fixture(autouse=True)
def scratch_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(lf, "OPS_CACHE", str(tmp_path))
    lf._AC_CACHE.clear()
    lf._CAM_CACHE.clear()
    return tmp_path


def test_nws_alerts_keeps_polygons_and_fills_zone_only_alerts(monkeypatch):
    calls = []

    def fake(url, params=None, **kw):
        calls.append(url)
        if url == lf.NWS_ALERTS:
            assert params == {"area": "NC"}
            return _load("nws_alerts_nc_2026-12-08.json")
        if url == "https://api.weather.gov/zones/forecast/NCZ053":
            return _load("nws_zone_NCZ053_2026-12-08.json")
        raise AssertionError(url)

    monkeypatch.setattr(lf, "http_json", fake)
    fc = lf.nws_alerts()
    feats = fc["features"]
    assert len(feats) == 3 and fc["zone_filled"] == 1
    by_title = {f["properties"]["title"]: f for f in feats}
    warn = by_title["Flood Warning"]["properties"]
    assert warn["severity"] == 3 and warn["layer"] == "alert" and warn["geometry_from"] == "polygon"
    assert warn["url"].startswith("https://api.weather.gov/alerts/") and warn["expires"] > warn["time"]
    adv = by_title["Flood Advisory"]["properties"]
    assert adv["severity"] == 2          # Minor, bumped: flood events matter here
    wind = by_title["Wind Advisory"]
    assert wind["properties"]["geometry_from"] == "zones" and wind["geometry"]["type"] in ("Polygon", "MultiPolygon")
    assert [f["properties"]["severity"] for f in feats] == sorted([f["properties"]["severity"] for f in feats], reverse=True)
    # the zone shape is cached on disk: a second refresh does not refetch it
    calls.clear()
    lf.nws_alerts()
    assert calls == [lf.NWS_ALERTS]


def test_zone_geometry_refuses_unexpected_urls(monkeypatch):
    monkeypatch.setattr(lf, "http_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    assert lf.zone_geometry("https://example.com/zones/forecast/NCZ053") is None
    assert lf.zone_geometry("https://api.weather.gov/zones/forecast/../../x") is None


def test_wpc_ero_parses_levels_and_queries_three_days(monkeypatch):
    fx = _load("wpc_ero_2026-12-08.json")
    seen = []

    def fake(url, params=None, **kw):
        seen.append(url)
        return fx["day1_sample"] if url.endswith("/0/query") else fx["live_empty"]

    monkeypatch.setattr(lf, "http_json", fake)
    fc = lf.wpc_ero()
    assert len(seen) == 3 and seen[2].endswith("/2/query")
    (f,) = fc["features"]
    p = f["properties"]
    assert p["title"] == "Excessive rain day 1: Slight" and p["severity"] == 2 and p["day"] == 1
    assert lf._ero_level({"outlook": "High (At Least 70%)"}) == 4
    assert lf._ero_level({"outlook": "", "dn": 3}) == 3


def test_wpc_ero_empty_day_is_an_empty_layer(monkeypatch):
    fx = _load("wpc_ero_2026-12-08.json")
    monkeypatch.setattr(lf, "http_json", lambda url, params=None, **k: fx["live_empty"])
    assert lf.wpc_ero()["features"] == []


def test_faa_tfrs_keeps_active_shapes_near_nc(monkeypatch):
    fx = copy.deepcopy(_load("faa_tfr_2026-12-08.json"))

    def fake(url, params=None, **kw):
        if url == lf.FAA_TFR_LIST:
            return fx["list"]
        if url == lf.FAA_TFR_WFS:
            assert params["typeName"] == "TFR:V_TFR_LOC"
            return fx["wfs"]
        raise AssertionError(url)

    monkeypatch.setattr(lf, "http_json", fake)
    fc = lf.faa_tfrs()
    states = {x["notam_id"]: x["state"] for x in fx["list"]}
    got = {f["properties"]["value"] for f in fc["features"]}
    assert "6/1756" not in got                       # Doral, FL is far from NC
    assert all(states[n] in ("VA", "TN") for n in got)
    for f in fc["features"]:
        p = f["properties"]
        assert p["layer"] == "tfr" and p["url"].startswith("https://tfr.faa.gov/") and p["detail"]
    assert fc["active_national"] == len(fx["list"])


def test_faa_tfrs_drops_shapes_not_on_the_active_list(monkeypatch):
    fx = copy.deepcopy(_load("faa_tfr_2026-12-08.json"))
    monkeypatch.setattr(lf, "http_json", lambda url, params=None, **k: [] if url == lf.FAA_TFR_LIST else fx["wfs"])
    assert lf.faa_tfrs()["features"] == []


def test_aircraft_trims_fields_flags_and_caches(monkeypatch):
    fx = copy.deepcopy(_load("adsb_lol_asheville_2026-12-08.json"))
    fx["ac"][0].update({"category": "A7", "t": "EC35", "flight": "MEDIC1 "})
    fx["ac"][1].update({"squawk": "7700", "emergency": "none"})
    fx["ac"][2]["seen_pos"] = 300                      # stale position: dropped
    calls = []

    def fake(url, **kw):
        calls.append(url)
        return fx

    monkeypatch.setattr(lf, "http_json", fake)
    fc = lf.aircraft(35.61, -82.54, 500)
    assert calls == ["https://api.adsb.lol/v2/lat/35.6/lon/-82.5/dist/60"]   # radius capped, point snapped
    feats = fc["features"]
    assert len(feats) == len(fx["ac"]) - 1
    assert fc["helicopters"] == 1 and fc["emergencies"] == 1
    heli = next(f["properties"] for f in feats if f["properties"]["heli"])
    assert heli["title"] == "MEDIC1" and heli["severity"] == 2 and heli["category"] == "Helicopter"
    emerg = next(f["properties"] for f in feats if f["properties"]["emergency"])
    assert emerg["emergency"] == "general emergency" and emerg["severity"] == 3
    for f in feats:
        assert "r" not in f["properties"] and "registration" not in f["properties"]
        assert "_pos" not in f["properties"]
    lf.aircraft(35.64, -82.51, 500)                    # same 0.1 degree cell, within TTL
    assert len(calls) == 1


def test_aircraft_rejects_points_outside_nc(monkeypatch):
    monkeypatch.setattr(lf, "http_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    with pytest.raises(ValueError):
        lf.aircraft(40.7, -74.0)
    with pytest.raises(ValueError):
        lf.aircraft("x", -80)


def test_firms_csv_keeps_nc_rows_only():
    feats = lf.parse_firms_csv(_text("firms_viirs_noaa20_usa_24h_2026-12-08.csv"), "NOAA-20")
    assert len(feats) == 6
    for f in feats:
        lon, lat = f["geometry"]["coordinates"]
        assert -84.4 <= lon <= -75.4 and 33.8 <= lat <= 36.6
        p = f["properties"]
        assert p["layer"] == "fire" and p["time"] and "NOAA-20" in p["detail"]


def test_firms_one_satellite_down_still_serves(monkeypatch):
    def fake(url, **kw):
        if "noaa-21" in url:
            raise OSError("timeout")
        return _text("firms_viirs_noaa20_usa_24h_2026-12-08.csv").encode()

    monkeypatch.setattr(lf, "_http_bytes", fake)
    fc = lf.firms_fires()
    assert len(fc["features"]) == 6 and fc["warnings"] and "NOAA-21" in fc["warnings"][0]


def test_camera_still_validates_id_and_caches(monkeypatch):
    calls = []

    def fake(url, **kw):
        calls.append(url)
        return b"\xff\xd8\xff\xe0fakejpeg"

    monkeypatch.setattr(lf, "_http_bytes", fake)
    with pytest.raises(ValueError):
        lf.camera_still("../etc")
    with pytest.raises(ValueError):
        lf.camera_still("12345678")
    assert lf.camera_still("4020").startswith(b"\xff\xd8")
    lf.camera_still("4020")
    assert calls == ["https://www.drivenc.gov/map/Cctv/4020"]


def test_camera_still_refuses_non_jpeg(monkeypatch):
    monkeypatch.setattr(lf, "_http_bytes", lambda url, **kw: b"<html>error</html>")
    with pytest.raises(lf.SchemaError):
        lf.camera_still("4021")


def test_live_relays_have_their_own_rate_bucket():
    assert guard.limit_for("GET", "/feed/aircraft") == ("live", guard.LIVE_PER_MIN)
    assert guard.limit_for("GET", "/feed/camera/4020.jpg") == ("live", guard.LIVE_PER_MIN)
    assert guard.limit_for("GET", "/feed/alerts") == ("feed", guard.FEED_PER_MIN)


def test_health_board_lists_live_sources_with_licences():
    from terratriage.ops.collect import health

    names = {c.name for c in health.connectors()}
    assert {"wpc_ero", "faa_tfr", "adsb_lol", "nasa_firms", "drivenc_cameras"} <= names
    for c in lf.connectors():
        row = health._describe(c, Health(c.name, "ok", 1, None, ""))
        assert row["license"] and row["used_for"] and row["homepage"].startswith("https://")


def test_server_routes(monkeypatch):
    from fastapi.testclient import TestClient

    import server

    monkeypatch.setattr(lf, "http_json", lambda url, **k: _load("adsb_lol_asheville_2026-12-08.json"))
    monkeypatch.setattr(lf, "_http_bytes", lambda url, **k: b"\xff\xd8\xff\xe0x")
    c = TestClient(server.app)
    r = c.get("/feed/aircraft", params={"lat": 35.6, "lon": -82.5, "nm": 20})
    assert r.status_code == 200 and r.json()["features"]
    assert c.get("/feed/aircraft", params={"lat": 47.6, "lon": -122.3}).status_code == 400
    r = c.get("/feed/camera/4020.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert c.get("/feed/camera/abc.jpg").status_code == 400


def test_alert_detail_lists_the_nc_counties_only():
    where = lf._where_until({"areaDesc": "Rabun; Haywood; Oconee", "geocode": {"UGC": ["GAZ010", "NCZ053", "SCZ001"]}})
    assert where == "Haywood"
    w = lf._where_until({"areaDesc": "Henderson, NC; Polk, NC", "ends": "2030-12-26T11:40:00-05:00"})
    assert w == "Henderson, Polk \u00b7 until Dec 26, 11:40 AM"
