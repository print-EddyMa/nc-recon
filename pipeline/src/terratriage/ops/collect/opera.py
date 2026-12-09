"""NASA OPERA surface water and disturbance products (JPL / NASA Earthdata).

  DSWx-HLS     OPERA_L3_DSWX-HLS_V1        surface water from Landsat and Sentinel-2, 30 m (PO.DAAC)
  DSWx-S1      OPERA_L3_DSWX-S1_V1         surface water from Sentinel-1 radar, 30 m; sees through cloud (PO.DAAC)
  DIST-ALERT   OPERA_L3_DIST-ALERT-HLS_V1  vegetation disturbance alerts from HLS, 30 m (LP DAAC)

Granule SEARCH is keyless: NASA's Common Metadata Repository answers without a
login (checked 2026-12-07 over Swannanoa: DSWx-HLS, DSWx-S1 and DIST-ALERT all
list granules for 2024-09-26 to 2024-10-15; the HLS passes right after Helene
report 97 to 99 % cloud, which is why the radar product matters). DOWNLOADS sit
in "protected" Earthdata Cloud buckets and need an Earthdata Login: a bearer
token in NCR_EARTHDATA_TOKEN (or EARTHDATA_TOKEN), or urs.earthdata.nasa.gov
credentials in ~/.netrc. Without one the health board shows "unconfigured" and
`download()` refuses with a clear message; search still works.

This is a scaffold: nothing here feeds a damage level yet.
"""
from __future__ import annotations

import os
from typing import Any

from .base import Connector, SourceUnavailable, http_json

CMR = "https://cmr.earthdata.nasa.gov/search/granules.json"
PRODUCTS: dict[str, dict[str, Any]] = {
    "dswx-hls": {"short_name": "OPERA_L3_DSWX-HLS_V1", "title": "Surface water (optical, HLS)", "daac": "PO.DAAC",
                 "bands": ("B01_WTR", "B02_BWTR", "B03_CONF"), "cloud": True},
    "dswx-s1": {"short_name": "OPERA_L3_DSWX-S1_V1", "title": "Surface water (radar, Sentinel-1)", "daac": "PO.DAAC",
                "bands": ("B01_WTR", "B02_BWTR", "B03_CONF"), "cloud": False},
    "dist-alert": {"short_name": "OPERA_L3_DIST-ALERT-HLS_V1", "title": "Vegetation disturbance alert (HLS)",
                   "daac": "LP DAAC", "bands": ("VEG-DIST-STATUS", "VEG-ANOM-MAX", "VEG-IND"), "cloud": True},
}
LICENSE = "NASA open data (no restrictions on use; cite OPERA / JPL)"
HOMEPAGE = "https://www.jpl.nasa.gov/go/opera"


def token() -> str | None:
    return (os.environ.get("NCR_EARTHDATA_TOKEN") or os.environ.get("EARTHDATA_TOKEN") or "").strip() or None


def netrc_ok() -> bool:
    p = os.path.expanduser("~/.netrc")
    if not os.path.exists(p):
        return False
    try:
        import netrc

        return netrc.netrc(p).authenticators("urs.earthdata.nasa.gov") is not None
    except (OSError, netrc.NetrcParseError):
        return False


def configured() -> tuple[bool, str]:
    if token() or netrc_ok():
        return True, ""
    return False, ("granule search works without a login; downloads need an Earthdata Login "
                   "(NCR_EARTHDATA_TOKEN or a urs.earthdata.nasa.gov entry in ~/.netrc)")


def _assets(links: list[dict], bands: tuple[str, ...]) -> dict[str, str]:
    out = {}
    for ln in links:
        h = ln.get("href", "")
        if not h.startswith("https://") or not h.endswith(".tif"):
            continue
        for b in bands:
            if h.endswith(f"_{b}.tif"):
                out[b] = h
    return out


def parse_granules(feed: dict, product: str) -> list[dict]:
    spec = PRODUCTS[product]
    out = []
    for g in (feed.get("feed") or {}).get("entry") or []:
        cc = g.get("cloud_cover")
        out.append({"id": g.get("title") or g.get("producer_granule_id"), "time_start": g.get("time_start"),
                    "time_end": g.get("time_end"),
                    "cloud_cover_pct": float(cc) if cc not in (None, "") and spec["cloud"] else None,
                    "assets": _assets(g.get("links") or [], spec["bands"])})
    return out


def search(product: str, bbox: tuple[float, float, float, float], start: str, end: str,
           limit: int = 50) -> list[dict]:
    """Granules of one product intersecting a lon/lat box between two ISO times (keyless)."""
    if product not in PRODUCTS:
        raise ValueError(f"unknown OPERA product {product!r}; one of {sorted(PRODUCTS)}")
    w, s, e, n = bbox
    feed = http_json(CMR, params={"short_name": PRODUCTS[product]["short_name"],
                                  "bounding_box": f"{w:.5f},{s:.5f},{e:.5f},{n:.5f}",
                                  "temporal": f"{start},{end}", "page_size": max(1, min(limit, 200)),
                                  "sort_key": "start_date"}, timeout=40)
    if "feed" not in feed:
        raise SourceUnavailable("CMR answer has no feed")
    return parse_granules(feed, product)


def download(url: str, dest: str) -> str:
    """Fetch one asset with the Earthdata credential (refuses without one)."""
    ok, why = configured()
    if not ok:
        raise SourceUnavailable(why)
    from urllib.parse import urlparse

    host = (urlparse(url).hostname or "").lower()
    if urlparse(url).scheme != "https" or not (host == "earthdata.nasa.gov" or host.endswith(".earthdata.nasa.gov")):
        # the credential goes only to NASA Earthdata hosts, never to a URL from elsewhere
        raise ValueError(f"refusing to send the Earthdata credential to {host or url!r}")
    import requests

    from .base import USER_AGENT

    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    if token():
        s.headers["Authorization"] = f"Bearer {token()}"   # Earthdata Cloud accepts EDL bearer tokens
    else:
        s.trust_env = True                                   # requests reads ~/.netrc for the URS redirect
    with s.get(url, stream=True, timeout=120, allow_redirects=True) as r:
        if r.status_code in (401, 403):
            raise SourceUnavailable(f"Earthdata refused the credential ({r.status_code})")
        r.raise_for_status()
        os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
        with open(dest + ".tmp", "wb") as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
    os.replace(dest + ".tmp", dest)
    return dest


class OPERA(Connector):
    name = "nasa_opera"
    license = LICENSE
    homepage = HOMEPAGE
    used_for = "Lists NASA OPERA surface-water and disturbance granules over an area (scaffold; downloads need Earthdata Login)"

    def configured(self):
        return configured()

    def probe(self):
        search("dswx-s1", (-82.42, 35.58, -82.38, 35.61), "2024-09-26T00:00:00Z", "2024-10-01T00:00:00Z", limit=1)
        return None
