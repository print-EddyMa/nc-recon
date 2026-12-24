"""NC counties and towns for the app's search and map (US Census Bureau, public domain).

    pipeline/.venv/bin/python pipeline/scripts/build_nc_places.py \
        --counties cb_2023_us_county_5m.zip --places 2024_gaz_place_37.txt

Sources: www2.census.gov/geo/tiger/GENZ2023/shp and the 2024 Gazetteer. Writes
web/public/data/nc/counties.geojson and web/public/data/nc/places.json.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re

import pyogrio
from shapely.geometry import Point, mapping

OUT = os.path.join(os.path.dirname(__file__), "..", "..", "web", "public", "data", "nc")


def rounded(c, n=3):
    return round(c, n) if isinstance(c, float) else [rounded(x, n) for x in c]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--counties", required=True)
    ap.add_argument("--places", required=True)
    a = ap.parse_args()
    df = pyogrio.read_dataframe(f"/vsizip/{os.path.abspath(a.counties)}", where="STATEFP = '37'").sort_values("GEOID")
    assert len(df) == 100
    feats, counties = [], []
    for _, r in df.iterrows():
        g = r.geometry.simplify(0.002)
        m = mapping(g)
        feats.append({"type": "Feature", "properties": {"fips": r.GEOID, "name": r.NAME},
                      "geometry": {"type": m["type"], "coordinates": rounded(json.loads(json.dumps(m["coordinates"])))}})
        c = r.geometry.representative_point()
        counties.append([r.GEOID, r.NAME, round(c.x, 4), round(c.y, 4), [round(v, 3) for v in r.geometry.bounds]])
    places = []
    with open(a.places, encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            r = {k.strip(): (v or "").strip() for k, v in r.items()}
            lon, lat = float(r["INTPTLONG"]), float(r["INTPTLAT"])
            pt = Point(lon, lat)
            near = min(df.itertuples(), key=lambda x: x.geometry.distance(pt))
            name = re.sub(r" (city|town|village|CDP)$", "", r["NAME"])
            places.append([name, round(lon, 4), round(lat, 4), near.GEOID, round(float(r["ALAND_SQMI"]), 1)])
    src = "US Census Bureau, 2023 cartographic boundaries and 2024 Gazetteer (public domain)"
    with open(os.path.join(OUT, "counties.geojson"), "w") as fh:
        json.dump({"type": "FeatureCollection", "source": src, "features": feats}, fh, separators=(",", ":"))
    with open(os.path.join(OUT, "places.json"), "w") as fh:
        json.dump({"source": src, "counties": counties, "places": places}, fh, separators=(",", ":"))
    print(len(feats), "counties", len(places), "places")


if __name__ == "__main__":
    main()
