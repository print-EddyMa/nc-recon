"""AlphaEarth Foundations annual Satellite Embedding (Google DeepMind), read
keyless from the Source Cooperative mirror.

What it is: for every 10 m pixel on land and every year from 2017 to 2025, a
64-number summary of that year's satellite record (optical, radar, thermal,
lidar and more), learned by Google DeepMind's AlphaEarth Foundations model.
Each vector has length 1, so two years can be compared with a dot product:
change = 1 - cosine similarity (0 = the same, 2 = opposite).

Access (checked 2026-12-07):
  * index   https://data.source.coop/tge-labs/aef/v1/annual/aef_index.parquet
            (GeoParquet, one row per file, 302,466 rows, 78 MB; cached 30 days)
  * files   8192 x 8192 x 64 int8 COGs per UTM zone and year, about 4 GB each,
            never downloaded whole: windows are read over HTTP range requests.
  * The COGs are stored bottom-up. Each has a `.vrt` beside it that flips it
    on the fly; reads go through the VRT, which itself points at the COG on
    the public bucket `us-west-2.opendata.source.coop` (anonymous S3).
  * De-quantization: raw int8 v (-128 = nodata) -> (v / 127.5)^2 * sign(v).

Licence: CC BY 4.0. Attribution text required by the mirror is ATTRIBUTION
below. The mirror says it is not officially supported by Google.
"""
from __future__ import annotations

import hashlib
import math
import os
import time
import urllib.request
from typing import Any

import numpy as np

from .. import OPS_CACHE
from ..provenance import utc_now
from .base import USER_AGENT, Connector, SourceUnavailable

BASE = "https://data.source.coop/tge-labs/aef/v1/annual"
INDEX_URL = f"{BASE}/aef_index.parquet"
S3_PREFIX = "s3://us-west-2.opendata.source.coop/tge-labs/aef/v1/annual/"
ATTRIBUTION = "The AlphaEarth Foundations Satellite Embedding dataset is produced by Google and Google DeepMind."
LICENSE = "CC BY 4.0"
SOURCE_NAME = "AlphaEarth Foundations Satellite Embedding V1 annual (Source Cooperative mirror tge-labs/aef)"
YEARS = tuple(range(2017, 2026))
RES_M = 10.0
NODATA = -128
CACHE_DIR = os.path.join(OPS_CACHE, "alphaearth")
INDEX_MAX_AGE_S = 30 * 86400

# GDAL settings for the VRT -> anonymous S3 hop. Set per read inside rasterio.Env,
# never process-wide (other connectors use signed or keyless HTTP differently).
GDAL_ENV = {
    "AWS_NO_SIGN_REQUEST": "YES",
    "AWS_REGION": "us-west-2",
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tiff,.tif,.vrt",
    "GDAL_HTTP_MAX_RETRY": "4",
    "GDAL_HTTP_RETRY_DELAY": "2",
    "GDAL_HTTP_USERAGENT": USER_AGENT,
    "VSI_CACHE": "TRUE",
}


# --------------------------------------------------------------------------- #
# index
# --------------------------------------------------------------------------- #
def index_path() -> str:
    return os.path.join(CACHE_DIR, "aef_index.parquet")


def fetch_index(force: bool = False) -> str:
    """Download the tile index once (and again after 30 days)."""
    p = index_path()
    if not force and os.path.exists(p) and time.time() - os.path.getmtime(p) < INDEX_MAX_AGE_S:
        return p
    os.makedirs(CACHE_DIR, exist_ok=True)
    req = urllib.request.Request(INDEX_URL, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=300) as r, open(p + ".tmp", "wb") as fh:
            while chunk := r.read(1 << 20):
                fh.write(chunk)
    except OSError as ex:
        if os.path.exists(p):           # an old index is still a correct index
            return p
        raise SourceUnavailable(f"AlphaEarth index unreachable: {ex}") from ex
    os.replace(p + ".tmp", p)
    return p


_INDEX: Any = None


def load_index():
    global _INDEX
    if _INDEX is None:
        import geopandas as gpd

        _INDEX = gpd.read_parquet(fetch_index(), columns=["crs", "path", "year", "utm_zone", "utm_west", "utm_south",
                                                         "utm_east", "utm_north", "geom"])
    return _INDEX


def vrt_url(s3_path: str) -> str:
    """s3://.../2025/17N/x-0-0.tiff -> /vsicurl/https://data.source.coop/.../2025/17N/x-0-0.vrt"""
    if not s3_path.startswith(S3_PREFIX) or not s3_path.endswith(".tiff"):
        raise ValueError(f"unexpected AlphaEarth path: {s3_path}")
    return "/vsicurl/" + BASE + "/" + s3_path[len(S3_PREFIX):-len(".tiff")] + ".vrt"


def tiles_for(bbox_wgs84: tuple[float, float, float, float], year: int, index=None) -> list[dict]:
    """Files of one year that intersect a lon/lat box."""
    from shapely.geometry import box

    g = load_index() if index is None else index
    sel = g[(g["year"] == year)]
    sel = sel[sel.intersects(box(*bbox_wgs84))]
    return [{"path": r.path, "vrt": vrt_url(r.path), "crs": r.crs, "utm_zone": r.utm_zone,
             "utm_bounds": (r.utm_west, r.utm_south, r.utm_east, r.utm_north)} for r in sel.itertuples()]


def utm_crs_for(lon: float, lat: float) -> str:
    zone = int(math.floor((lon + 180) / 6) + 1)
    return f"EPSG:{32600 + zone if lat >= 0 else 32700 + zone}"


# --------------------------------------------------------------------------- #
# pixels
# --------------------------------------------------------------------------- #
def dequantize(raw: np.ndarray) -> np.ndarray:
    """int8 (bands, h, w) -> float32 in [-1, 1]; nodata pixels become NaN in every band."""
    v = raw.astype(np.float32)
    out = np.sign(v) * (v / 127.5) ** 2
    mask = (raw == NODATA).any(axis=0)
    out[:, mask] = np.nan
    return out


def change(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """1 - cosine similarity per pixel for two (64, h, w) float arrays; NaN where either is missing."""
    dot = np.nansum(a * b, axis=0)
    na = np.sqrt(np.nansum(a * a, axis=0))
    nb = np.sqrt(np.nansum(b * b, axis=0))
    with np.errstate(invalid="ignore", divide="ignore"):
        c = 1.0 - dot / (na * nb)
    bad = np.isnan(a).any(axis=0) | np.isnan(b).any(axis=0) | (na == 0) | (nb == 0)
    c[bad] = np.nan
    return c.astype(np.float32)


def grid_for(bbox_utm: tuple[float, float, float, float], res: float = RES_M) -> dict:
    """A grid snapped to the embedding's own 10 m lattice (file origins are multiples of 10 m)."""
    x0 = math.floor(bbox_utm[0] / res) * res
    y0 = math.floor(bbox_utm[1] / res) * res
    x1 = math.ceil(bbox_utm[2] / res) * res
    y1 = math.ceil(bbox_utm[3] / res) * res
    return {"bbox_utm": [x0, y0, x1, y1], "width": int(round((x1 - x0) / res)),
            "height": int(round((y1 - y0) / res)), "res_m": res}


def _cache_file(year: int, crs: str, grid: dict) -> str:
    key = f"{year}|{crs}|{grid['bbox_utm']}|{grid['res_m']}"
    return os.path.join(CACHE_DIR, f"emb_{year}_{hashlib.sha1(key.encode()).hexdigest()[:16]}.npy")


def read_raw(year: int, crs: str, grid: dict, *, bbox_wgs84: tuple[float, float, float, float],
             index=None, use_cache: bool = True) -> tuple[np.ndarray, list[dict]]:
    """Raw int8 embedding (64, h, w) of one year on `grid` (in `crs`), mosaicked from
    every file that touches it. Pixels no file covers stay NODATA."""
    import rasterio
    from rasterio.vrt import WarpedVRT
    from rasterio.windows import Window, from_bounds

    cf = _cache_file(year, crs, grid)
    tiles = tiles_for(bbox_wgs84, year, index)
    if use_cache and os.path.exists(cf):
        return np.load(cf), tiles
    if not tiles:
        raise SourceUnavailable(f"no AlphaEarth file covers {bbox_wgs84} in {year}")
    w, h = grid["width"], grid["height"]
    x0, y0, x1, y1 = grid["bbox_utm"]
    out = np.full((64, h, w), NODATA, dtype=np.int8)
    # same-zone files first: they share the lattice, so no resampling at all
    tiles = sorted(tiles, key=lambda t: t["crs"] != crs)
    with rasterio.Env(**GDAL_ENV):
        for t in tiles:
            if not (out == NODATA).any():
                break
            with rasterio.open(t["vrt"]) as src:
                ds = src if str(src.crs) == crs or src.crs.to_string() == crs else WarpedVRT(
                    src, crs=crs, resampling=rasterio.enums.Resampling.nearest)
                try:
                    win = from_bounds(x0, y0, x1, y1, ds.transform).round_offsets().round_lengths()
                    full = Window(0, 0, ds.width, ds.height)
                    try:
                        sub = win.intersection(full)
                    except rasterio.errors.WindowError:
                        continue
                    a = ds.read(window=sub)
                    r0, c0 = int(sub.row_off - win.row_off), int(sub.col_off - win.col_off)
                    hh, ww = min(a.shape[1], h - r0), min(a.shape[2], w - c0)
                    if hh <= 0 or ww <= 0:
                        continue
                    a = a[:, :hh, :ww]
                    dst = out[:, r0:r0 + hh, c0:c0 + ww]
                    fill = (dst == NODATA).all(axis=0) & ~(a == NODATA).any(axis=0)
                    dst[:, fill] = a[:, fill]
                finally:
                    if ds is not src:
                        ds.close()
    os.makedirs(CACHE_DIR, exist_ok=True)
    np.save(cf + ".tmp.npy", out)
    os.replace(cf + ".tmp.npy", cf)
    return out, tiles


def provenance(years: list[int], tiles: dict[int, list[dict]]) -> dict:
    return {"source": SOURCE_NAME, "source_url": BASE, "index_url": INDEX_URL, "license": LICENSE,
            "attribution": ATTRIBUTION, "retrieved_utc": utc_now(), "years": years,
            "files": {str(y): [t["path"].rsplit("/annual/", 1)[-1] for t in tiles.get(y, [])] for y in years},
            "resolution_m": RES_M, "access": "HTTP range reads through the mirror's .vrt files (keyless)"}


class AlphaEarth(Connector):
    name = "alphaearth"
    license = f"{LICENSE} (Google and Google DeepMind; Source Cooperative mirror, not officially supported by Google)"
    homepage = "https://source.coop/tge-labs/aef"
    used_for = "Assess map: AlphaEarth change overlay (area-level triage between two years; not a damage channel)"

    def probe(self):
        req = urllib.request.Request(INDEX_URL, method="HEAD", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as r:
            if r.status != 200:
                raise SourceUnavailable(f"index HEAD returned {r.status}")
        return None      # annual product: no live data age to report
