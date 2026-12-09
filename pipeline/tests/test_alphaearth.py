"""AlphaEarth change layer and the NASA OPERA scaffold (collect/alphaearth.py,
analyze/aef_change.py, collect/opera.py, alphaearth_api.py). No network: the
embedding reader is replaced with a synthetic one."""
import json
import os
import sys

import numpy as np
import pytest
from fastapi.testclient import TestClient

from terratriage.ops import api, guard
from terratriage.ops.analyze import aef_change
from terratriage.ops.collect import alphaearth as aef
from terratriage.ops.collect import opera

HERE = os.path.dirname(__file__)
X0, Y0 = -82.40, 35.60


# --------------------------------------------------------------------------- #
# pixels
# --------------------------------------------------------------------------- #
def test_dequantize_and_nodata():
    raw = np.zeros((64, 2, 2), np.int8)
    raw[0] = 127
    raw[1] = -64
    raw[:, 1, 1] = aef.NODATA
    d = aef.dequantize(raw)
    assert d[0, 0, 0] == pytest.approx((127 / 127.5) ** 2)
    assert d[1, 0, 0] == pytest.approx(-((64 / 127.5) ** 2))
    assert np.isnan(d[:, 1, 1]).all()


def test_change_is_one_minus_cosine():
    a = np.zeros((64, 1, 3), np.float32)
    b = np.zeros((64, 1, 3), np.float32)
    a[0] = 1.0
    b[0, 0, 0] = 1.0           # same      -> 0
    b[1, 0, 1] = 1.0           # orthogonal -> 1
    b[0, 0, 2] = np.nan        # missing   -> NaN
    c = aef.change(a, b)
    assert c[0, 0] == pytest.approx(0.0)
    assert c[0, 1] == pytest.approx(1.0)
    assert np.isnan(c[0, 2])


def test_vrt_url_and_grid():
    p = "s3://us-west-2.opendata.source.coop/tge-labs/aef/v1/annual/2025/17N/xabc-0000000000-0000000000.tiff"
    assert aef.vrt_url(p) == ("/vsicurl/https://data.source.coop/tge-labs/aef/v1/annual/2025/17N/"
                              "xabc-0000000000-0000000000.vrt")
    with pytest.raises(ValueError):
        aef.vrt_url("https://elsewhere.example/x.tiff")
    g = aef.grid_for((100003.0, 200007.0, 100051.0, 200049.0))
    assert g["bbox_utm"] == [100000.0, 200000.0, 100060.0, 200050.0]
    assert (g["width"], g["height"]) == (6, 5)
    assert aef.utm_crs_for(X0, Y0) == "EPSG:32617"


def test_tiles_for_uses_index():
    import geopandas as gpd
    from shapely.geometry import box

    idx = gpd.GeoDataFrame({
        "crs": ["EPSG:32617", "EPSG:32617"], "year": [2023, 2025], "utm_zone": ["17N", "17N"],
        "path": [aef.S3_PREFIX + "2023/17N/a-0-0.tiff", aef.S3_PREFIX + "2025/17N/b-0-0.tiff"],
        "utm_west": [0, 0], "utm_south": [0, 0], "utm_east": [1, 1], "utm_north": [1, 1]},
        geometry=[box(-83, 35, -82, 36)] * 2, crs=4326)
    t = aef.tiles_for((X0, Y0, X0 + 0.01, Y0 + 0.01), 2025, idx)
    assert len(t) == 1 and t[0]["vrt"].endswith("2025/17N/b-0-0.vrt")
    assert aef.tiles_for((0, 0, 1, 1), 2025, idx) == []


# --------------------------------------------------------------------------- #
# area analysis with a synthetic reader
# --------------------------------------------------------------------------- #
def _square(lon, lat, d=1.2e-4):
    return {"type": "Polygon", "coordinates": [[[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d],
                                                [lon - d, lat + d], [lon - d, lat - d]]]}


def _fc(role="TUNE"):
    feats = []
    for i, lvl in enumerate(["destroyed", "destroyed", "no_damage", "no_damage", "affected", "no_damage"]):
        lon, lat = X0 + i * 2e-3, Y0
        feats.append({"type": "Feature", "geometry": _square(lon, lat),
                      "properties": {"ncr_id": f"b{i}", "centroid": [lon, lat], "damage_level": lvl}})
    return {"type": "FeatureCollection", "features": feats,
            "properties": {"run_id": "r1", "aoi": {"id": "tst", "role": role, "county": "Buncombe"},
                           "event": {"incident_begin": "2024-09-25"}}}


def _reader(changed_lon_max):
    """A fake embedding: every pixel points along axis 0 except, in the 'after'
    year, pixels west of `changed_lon_max`, which turn to axis 1 (change = 1).
    The control years differ by a small, varied rotation everywhere."""
    from pyproj import Transformer

    def read(year, crs, grid, bbox):
        h, w = grid["height"], grid["width"]
        raw = np.zeros((64, h, w), np.int8)
        raw[0] = 127
        if year == 2021:
            rng = np.random.default_rng(0)
            raw[2] = rng.integers(0, 30, (h, w), dtype=np.int8)
        if year == 2025:
            inv = Transformer.from_crs(crs, 4326, always_xy=True)
            xs = grid["bbox_utm"][0] + (np.arange(w) + 0.5) * grid["res_m"]
            lons, _ = inv.transform(xs, np.full(w, grid["bbox_utm"][1]))
            cols = np.asarray(lons) < changed_lon_max
            raw[0][:, cols] = 0
            raw[1][:, cols] = 127
        return raw, [{"path": aef.S3_PREFIX + f"{year}/17N/fake-0-0.tiff"}]
    return read


@pytest.fixture
def area(tmp_path, monkeypatch):
    out = tmp_path / "ops"
    out.mkdir()
    for m in (api, aef_change):
        monkeypatch.setattr(m, "OPS_OUT", str(out))
    (out / "tst.geojson").write_text(json.dumps(_fc()))
    (out / "hold.geojson").write_text(json.dumps(_fc("TEST")))
    (out / "tst.sarcop_reference.json").write_text(json.dumps(
        {"pairs": [{"ncr_id": "b0", "sar": "destroyed"}, {"ncr_id": "b5", "sar": "no_damage"}]}))
    api._cache.clear()
    guard.LIMITER.reset()
    return out


def test_compare_area_writes_sidecar_and_counts(area):
    r = aef_change.compare_area("tst", reader=_reader(X0 + 0.003))
    assert r["product_role"].startswith("area-level triage")
    assert r["measured"] == 6
    assert set(k for k, s in r["buildings"].items() if s["mean"] > r["display_floor"]) == {"b0", "b1"}
    assert r["above_normal"] == 2
    assert r["by_ncr_level"]["destroyed"] == {"n": 2, "above_normal": 2, "median_mean_change": pytest.approx(1.0, abs=1e-3)}
    assert r["by_search_team_level"]["destroyed"]["above_normal"] == 1
    assert len(r["corners"]) == 4 and r["attribution"] == aef.ATTRIBUTION
    assert (area / "tst.aef_change.json").exists() and (area / "tst.aef_change.png").read_bytes()[:4] == b"\x89PNG"
    # a sidecar never looks like an assessment to the area listing
    assert not any(f.startswith("tst.") and f.endswith(".geojson") and f != "tst.geojson" for f in os.listdir(area))


def test_compare_area_refuses_test_area(area):
    with pytest.raises(SystemExit):
        aef_change.compare_area("hold", reader=_reader(X0))
    assert not (area / "hold.aef_change.json").exists()


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(area, monkeypatch):
    monkeypatch.setenv("TERRATRIAGE_TOKEN", "admin-token")
    monkeypatch.delenv("NCR_DEV_OPEN", raising=False)
    monkeypatch.delenv("NCR_PUBLIC_READ", raising=False)
    monkeypatch.delenv("NCR_PROXY_SECRET", raising=False)
    monkeypatch.setattr("terratriage.ops.audit.PATH", str(area.parent / "audit.log"))
    sys.path.insert(0, os.path.join(HERE, ".."))
    import server
    return TestClient(server.app)


ADMIN = {"Authorization": "Bearer admin-token"}


def test_api_summary_png_and_guards(client, area):
    assert client.get("/ops/areas/tst/alphaearth").status_code == 401
    r = client.get("/ops/areas/tst/alphaearth", headers=ADMIN).json()
    assert r["available"] is False and r["detail"] == "not computed yet"
    assert client.get("/ops/areas/hold/alphaearth", headers=ADMIN).json()["refused"] is True
    assert client.post("/ops/areas/hold/alphaearth", headers=ADMIN).status_code == 409
    aef_change.compare_area("tst", reader=_reader(X0 + 0.003))
    r = client.get("/ops/areas/tst/alphaearth", headers=ADMIN).json()
    assert r["available"] is True and r["above_normal"] == 2 and "b0" in r["buildings"]
    png = client.get("/ops/areas/tst/alphaearth.png", headers=ADMIN)
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert client.get("/ops/areas/nope/alphaearth.png", headers=ADMIN).status_code == 404


def test_guard_buckets_for_new_routes():
    assert guard.limit_for("POST", "/ops/areas/tst/alphaearth")[0] == "upstream"
    assert guard.limit_for("GET", "/ops/areas/tst/alphaearth")[0] == "read"
    assert guard.limit_for("GET", "/ops/areas/tst/opera")[0] == "upstream"


# --------------------------------------------------------------------------- #
# OPERA
# --------------------------------------------------------------------------- #
FEED = {"feed": {"entry": [{
    "title": "OPERA_L3_DSWx-HLS_T17SLV_20240927T160939Z_20241001T232520Z_S2B_30_v1.0",
    "time_start": "2024-09-27T16:23:33.103Z", "time_end": "2024-09-27T16:23:40Z", "cloud_cover": "98",
    "links": [{"href": "https://archive.podaac.earthdata.nasa.gov/x/OPERA_L3_DSWx-HLS_T17SLV_v1.0_B01_WTR.tif"},
              {"href": "s3://podaac-ops-cumulus-protected/x/OPERA_L3_DSWx-HLS_T17SLV_v1.0_B01_WTR.tif"},
              {"href": "https://archive.podaac.earthdata.nasa.gov/x/OPERA_L3_DSWx-HLS_T17SLV_v1.0_B03_CONF.tif"},
              {"href": "https://archive.podaac.earthdata.nasa.gov/x/browse.png"}]}]}}


def test_opera_parse_granules():
    g = opera.parse_granules(FEED, "dswx-hls")
    assert len(g) == 1 and g[0]["cloud_cover_pct"] == 98.0
    assert set(g[0]["assets"]) == {"B01_WTR", "B03_CONF"}
    assert all(u.startswith("https://") for u in g[0]["assets"].values())


def test_opera_unconfigured_refuses_download(monkeypatch, tmp_path):
    monkeypatch.delenv("NCR_EARTHDATA_TOKEN", raising=False)
    monkeypatch.delenv("EARTHDATA_TOKEN", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    ok, why = opera.configured()
    assert not ok and "Earthdata Login" in why
    assert opera.OPERA().health().status == "unconfigured"
    with pytest.raises(opera.SourceUnavailable):
        opera.download("https://archive.podaac.earthdata.nasa.gov/x.tif", str(tmp_path / "x.tif"))
    monkeypatch.setenv("NCR_EARTHDATA_TOKEN", "t")
    assert opera.configured() == (True, "")


def test_opera_search_rejects_unknown_product():
    with pytest.raises(ValueError):
        opera.search("nope", (0, 0, 1, 1), "2024-01-01T00:00:00Z", "2024-01-02T00:00:00Z")


def test_opera_download_refuses_non_nasa_hosts(monkeypatch, tmp_path):
    import pytest

    from terratriage.ops.collect import opera
    monkeypatch.setenv("NCR_EARTHDATA_TOKEN", "t")
    for url in ("https://example.com/x.tif", "http://data.lpdaac.earthdata.nasa.gov/x.tif",
                "https://earthdata.nasa.gov.evil.example/x.tif"):
        with pytest.raises(ValueError):
            opera.download(url, str(tmp_path / "x.tif"))
