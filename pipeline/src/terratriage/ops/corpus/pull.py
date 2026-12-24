"""Download the corpus sources into ``raw_dir()``.

Bulk OpenFEMA files are fetched with HTTP Range requests so an interrupted
download resumes where it stopped. The size is checked first with a one-byte
ranged GET (the OpenFEMA CDN answers ``Content-Range: bytes 0-0/<size>``).

The two ArcGIS layers are paged into parquet with only the fields NC Recon uses:

* FEMA HGDA: observed records only (``ASMT_TYPE='RS'``). Modelled records are
  computed from depth grids, so they are not ground truth.
* CAL FIRE DINS: damage, structure type, incident, start date and the point.
  Addresses, parcel numbers and assessed values are never requested.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Callable

import requests

from ..collect.base import USER_AGENT
from . import raw_dir

OPENFEMA = "https://www.fema.gov/about/reports-and-data/openfema"
OPENFEMA_API = "https://www.fema.gov/api/open"

# name -> (url, rows published in the OpenFEMA DataSets catalog when wired, 2026-12-07)
BULK: dict[str, dict[str, Any]] = {
    "nfip_claims": {
        "url": f"{OPENFEMA}/v3/NfipClaimsV3.parquet",
        "title": "OpenFEMA FIMA NFIP redacted claims v3",
        "catalog": "NfipClaims",
    },
    "ihp_registrations": {
        "url": f"{OPENFEMA}/v2/IndividualsAndHouseholdsProgramValidRegistrationsV2.parquet",
        "title": "OpenFEMA Individuals and Households Program valid registrations v2",
        "catalog": "IndividualsAndHouseholdsProgramValidRegistrations",
    },
    "ia_large_disasters": {
        "url": f"{OPENFEMA}/IndividualAssistanceHousingRegistrantsLargeDisasters.parquet",
        "title": "OpenFEMA IA housing registrants, large disasters v1",
        "catalog": "IndividualAssistanceHousingRegistrantsLargeDisasters",
    },
    "declarations": {
        "url": f"{OPENFEMA_API}/v2/DisasterDeclarationsSummaries.parquet",
        "title": "OpenFEMA disaster declarations summaries v2",
        "catalog": "DisasterDeclarationsSummaries",
    },
}

HGDA = ("https://services.arcgis.com/XG15cJAlne2vxtgt/arcgis/rest/services/"
        "FEMA_Historical_Geospatial_Damage_Assessment_Database/FeatureServer/0/query")
HGDA_FIELDS = "OBJECTID,DMG_LEVEL,DMG_TYPE,ASMT_TYPE,IMG_DATE,EVENT_NAME,DIS_NUMBER"
DINS = ("https://services1.arcgis.com/jUJYIo9tSA7EHvfZ/arcgis/rest/services/"
        "POSTFIRE_MASTER_DATA_SHARE/FeatureServer/0/query")
DINS_FIELDS = "OBJECTID,DAMAGE,STRUCTURETYPE,INCIDENTNAME,INCIDENTSTARTDATE"

LAYERS: dict[str, dict[str, Any]] = {
    "hgda_observed": {"url": HGDA, "fields": HGDA_FIELDS, "where": "ASMT_TYPE='RS'",
                      "title": "FEMA Historical Geospatial Damage Assessment database (observed records)"},
    "dins": {"url": DINS, "fields": DINS_FIELDS, "where": "1=1",
             "title": "CAL FIRE Damage Inspection (DINS) master"},
}

_S = requests.Session()
_S.headers["User-Agent"] = USER_AGENT


def remote_size(url: str) -> int | None:
    r = _S.get(url, headers={"Range": "bytes=0-0"}, timeout=60, stream=True)
    r.close()
    cr = r.headers.get("Content-Range", "")
    if "/" in cr and cr.rsplit("/", 1)[1].isdigit():
        return int(cr.rsplit("/", 1)[1])
    cl = r.headers.get("Content-Length")
    return int(cl) if (cl and r.status_code == 200) else None


def download(url: str, dest: Path, log: Callable[[str], None] = print, chunk: int = 1 << 22) -> Path:
    """Resumable download: continues a ``.part`` file with a Range request."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = remote_size(url)
    if dest.exists() and size and dest.stat().st_size == size:
        log(f"  have {dest.name} ({size/1e6:.0f} MB)")
        return dest
    part = dest.with_suffix(dest.suffix + ".part")
    have = part.stat().st_size if part.exists() else 0
    log(f"  get {dest.name}: {(size or 0)/1e6:.0f} MB, resuming at {have/1e6:.0f} MB")
    for attempt in range(8):
        try:
            hdrs = {"Range": f"bytes={have}-"} if have else {}
            with _S.get(url, headers=hdrs, stream=True, timeout=120) as r:
                if have and r.status_code != 206:
                    have = 0
                    part.unlink(missing_ok=True)
                r.raise_for_status()
                with open(part, "ab") as f:
                    for b in r.iter_content(chunk):
                        f.write(b)
                        have += len(b)
            if size is None or have >= size:
                break
        except (requests.RequestException, OSError) as e:  # pragma: no cover - network
            log(f"  retry {attempt + 1}: {e}")
            time.sleep(min(60, 5 * (attempt + 1)))
            have = part.stat().st_size if part.exists() else 0
    if size is not None and have != size:
        raise RuntimeError(f"{dest.name}: got {have} of {size} bytes")
    os.replace(part, dest)
    return dest


def page_layer(url: str, fields: str, where: str, page: int = 2000,
               log: Callable[[str], None] = print) -> list[dict]:
    """All features of an ArcGIS layer, attributes plus a WGS 84 point."""
    out: list[dict] = []
    # page by OBJECTID ranges: offset paging over 100k+ rows is slow and some
    # hosted layers cap resultOffset
    last = -1
    while True:
        params = {"where": f"({where}) AND OBJECTID > {last}", "outFields": fields, "orderByFields": "OBJECTID",
                  "returnGeometry": "true", "outSR": "4326", "f": "json", "resultRecordCount": page}
        for attempt in range(6):
            try:
                r = _S.get(url, params=params, timeout=120)
                d = r.json()
                if "features" in d:
                    break
                raise ValueError(str(d)[:200])
            except (requests.RequestException, ValueError) as e:  # pragma: no cover - network
                log(f"  retry {attempt + 1}: {e}")
                time.sleep(5 * (attempt + 1))
        else:  # pragma: no cover
            raise RuntimeError(f"{url}: paging failed after OBJECTID {last}")
        feats = d["features"]
        if not feats:
            break
        for f in feats:
            a = dict(f.get("attributes") or {})
            g = f.get("geometry") or {}
            x, y = g.get("x"), g.get("y")
            if x is None and g.get("rings"):  # polygons: first vertex is enough for a point
                x, y = g["rings"][0][0]
            a["lon"] = round(x, 6) if x is not None else None
            a["lat"] = round(y, 6) if y is not None else None
            out.append(a)
        last = max(int(f["attributes"]["OBJECTID"]) for f in feats)
        if len(out) % 20000 < page:
            log(f"  {len(out):,} rows")
    return out


def pull(only: list[str] | None = None, log: Callable[[str], None] = print) -> dict[str, Any]:
    import pandas as pd

    rd = raw_dir()
    rd.mkdir(parents=True, exist_ok=True)
    manifest_p = rd / "manifest.json"
    manifest = json.loads(manifest_p.read_text()) if manifest_p.exists() else {}
    for name, spec in BULK.items():
        if only and name not in only:
            continue
        log(f"{name}: {spec['title']}")
        dest = download(spec["url"], rd / f"{name}.parquet", log=log)
        manifest[name] = {"url": spec["url"], "title": spec["title"], "bytes": dest.stat().st_size,
                          "pulled_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        manifest_p.write_text(json.dumps(manifest, indent=2))
    for name, spec in LAYERS.items():
        if only and name not in only:
            continue
        log(f"{name}: {spec['title']}")
        rows = page_layer(spec["url"], spec["fields"], spec["where"], log=log)
        dest = rd / f"{name}.parquet"
        pd.DataFrame(rows).to_parquet(dest, index=False)
        manifest[name] = {"url": spec["url"], "title": spec["title"], "rows": len(rows),
                          "where": spec["where"], "fields": spec["fields"],
                          "pulled_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        manifest_p.write_text(json.dumps(manifest, indent=2))
        log(f"  wrote {len(rows):,} rows")
    return manifest
