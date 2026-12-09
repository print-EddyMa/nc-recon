"""NC Recon's Helene calls beside FEMA's IHP inspections, by 2020 block group (TUNE areas only).

Context, not an accuracy figure: an assessed area covers part of a block group,
IHP counts registered households (many households never register, and one
building can hold several), and the level crosswalk from IHP fields is NC
Recon's own inference (see ``store.py``). The comparison reports both sides and
the share of the block group's 2020 housing units the area's residential
buildings stand for.

TEST areas (Chimney Rock, Canton, Burnsville, Marshall for Helene; Altadena)
are refused: their comparison is pre-registered in
``docs/model/CORPUS_PREREG.md`` and runs once, after labels exist.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import MIN_CELL, derived_dir

TUNE = ("swannanoa", "old_fort", "spruce_pine")
TEST = ("chimney_rock", "canton", "burnsville", "marshall", "altadena")
BG_LAYER = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/Tracts_Blocks/MapServer/11/query"
LEVELS = ("affected", "minor", "major", "destroyed")


def block_groups(bbox: tuple[float, float, float, float]) -> list[dict]:
    from ..collect.base import http_json

    w, s, e, n = bbox
    d = http_json(BG_LAYER, params={"where": "1=1", "geometry": f"{w},{s},{e},{n}", "geometryType": "esriGeometryEnvelope",
                                    "inSR": "4326", "spatialRel": "esriSpatialRelIntersects", "outFields": "GEOID,HU100,POP100",
                                    "returnGeometry": "true", "outSR": "4326", "f": "geojson"}, timeout=90)
    return d.get("features") or []


def compare(area: str, output_dir: Path) -> dict[str, Any]:
    if area in TEST or area not in TUNE:
        raise PermissionError(f"{area}: block-group comparison runs on TUNE areas only ({', '.join(TUNE)})")
    import pandas as pd
    from shapely.geometry import Point, shape

    fc = json.loads((output_dir / f"{area}.geojson").read_text())
    homes = []
    for f in fc["features"]:
        p = f["properties"]
        fl = p.get("flags") or {}
        if not (fl.get("residential") or fl.get("manufactured_home")) or fl.get("outbuilding"):
            continue
        c = p.get("centroid") or []
        if len(c) == 2:
            homes.append((float(c[0]), float(c[1]), p.get("field_level") or p.get("damage_level")))
    xs, ys = [h[0] for h in homes], [h[1] for h in homes]
    bgs = block_groups((min(xs), min(ys), max(xs), max(ys)))
    shapes = [(b["properties"]["GEOID"], b["properties"].get("HU100"), shape(b["geometry"])) for b in bgs]
    per: dict[str, dict[str, Any]] = {}
    for x, y, lvl in homes:
        pt = Point(x, y)
        for geoid, hu, g in shapes:
            if g.contains(pt):
                r = per.setdefault(geoid, {"geoid": geoid, "housing_units_2020": hu, "ncrecon_homes": 0,
                                           **{f"ncrecon_{k}": 0 for k in LEVELS}})
                r["ncrecon_homes"] += 1
                if lvl in LEVELS:
                    r[f"ncrecon_{lvl}"] += 1
                break
    ihp = pd.read_parquet(derived_dir() / "ihp_levels_by_block_group.parquet")
    ihp = ihp[(ihp["disasterNumber"] == 4827) & ihp["censusGeoid"].isin(list(per))]
    for _, r in ihp.iterrows():
        row = per[r["censusGeoid"]]
        row["ihp_registrations"] = None if pd.isna(r["n_registrations"]) else int(r["n_registrations"])
        row["ihp_inspected"] = None if pd.isna(r["n_inspected"]) else int(r["n_inspected"])
        for k in LEVELS:
            v = r[f"n_{k}"]
            row[f"ihp_{k}"] = None if pd.isna(v) else int(v)
    rows = sorted(per.values(), key=lambda r: -r["ncrecon_homes"])
    for r in rows:
        hu = r.get("housing_units_2020")
        r["area_share_of_housing_units"] = round(r["ncrecon_homes"] / hu, 3) if hu else None
        r["ncrecon_major_or_destroyed"] = r["ncrecon_major"] + r["ncrecon_destroyed"]
        md = [r.get("ihp_major"), r.get("ihp_destroyed")]
        r["ihp_major_or_destroyed"] = None if any(v is None for v in md) else sum(md)
    return {"area": area, "disaster": "DR-4827-NC", "block_groups": rows,
            "suppression_min_cell": MIN_CELL,
            "note": "Context only. IHP counts are whole block groups of registered households; NC Recon counts "
                    "residential buildings inside the assessed area. Level crosswalk from IHP fields is NC Recon's "
                    "inference (ops/corpus/store.py)."}


def run_all(output_dir: Path, out_doc: Path | None = None) -> list[dict[str, Any]]:
    res = [compare(a, output_dir) for a in TUNE if (output_dir / f"{a}.geojson").exists()]
    if out_doc:
        out_doc.write_text(json.dumps(res, indent=2))
    return res
