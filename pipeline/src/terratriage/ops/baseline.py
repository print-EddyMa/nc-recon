"""County baseline: a record of every building before the next disaster.

The "before" step. One call per county pulls the USACE National Structure
Inventory (NSI) for the whole county: each building's location, use, stories,
structure and contents value, flood zone and daytime / night-time population.
With a baseline in place, inspectors can file field reports the day of an
event, before any post-event imagery exists, and every confirmed report
carries a dollar value.

    python -m terratriage.ops.baseline --county 37199      (Yancey)
    POST /ops/baseline {"fips": "37199"}                   (admin)

Written to `NCR_BASELINE_DIR` (default data/baseline/<fips>.json). The
per-building list is responder data; `summary()` is aggregate only.

What it is not: a condition record from imagery. Pre-event imagery for an
area is fetched when an assessment runs (`ops-run`); NSI values are
replacement-cost estimates for planning, not appraisals.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from typing import Any

from .counties import county_name
from .field import baseline_dir
from .provenance import utc_now

API = "https://nsi.sec.usace.army.mil/nsiapi/structures"
SOURCE = "USACE National Structure Inventory (NSI), public, US Government work"
_FIPS = re.compile(r"^\d{5}$")
# NSI occupancy prefixes -> plain words
USE = {"RES1": "single-family homes", "RES2": "manufactured homes", "RES3": "multi-family homes",
       "RES4": "hotels", "RES5": "institutional housing", "RES6": "nursing homes", "COM": "commercial",
       "IND": "industrial", "AGR": "agricultural", "REL": "churches", "GOV": "government", "EDU": "schools"}


def _use(occ: str | None) -> str:
    occ = occ or ""
    for k, v in USE.items():
        if occ.startswith(k):
            return v
    return "other"


def path(fips: str) -> str:
    return os.path.join(baseline_dir(), f"{fips}.json")


def build(fips: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Fetch (or take) NSI for one county and write its baseline."""
    if not _FIPS.match(fips or ""):
        raise ValueError("county FIPS is five digits, e.g. 37199")
    name = county_name(fips)
    if not name:
        raise ValueError(f"no county has FIPS {fips}")
    if data is None:
        from .collect.base import http_json

        data = http_json(API, params={"fips": fips, "fmt": "fc"}, timeout=300)
    rows = []
    for f in data.get("features") or []:
        p = f.get("properties") or {}
        x, y = p.get("x"), p.get("y")
        if x is None or y is None:
            continue

        def num(k: str) -> float | None:
            v = p.get(k)
            return None if v in (None, -9999, "-9999") else round(float(v), 2)

        rows.append([p.get("fd_id"), round(float(x), 6), round(float(y), 6), p.get("occtype"),
                     num("num_story"), num("val_struct"), num("val_cont"), p.get("firmzone"),
                     num("pop2pmu65") or 0, num("pop2pmo65") or 0])
    doc = {"fips": fips, "county": name, "generated_utc": utc_now(), "source": SOURCE, "source_url": API,
           "columns": ["fd_id", "lon", "lat", "occupancy", "stories", "value_structure_usd",
                       "value_contents_usd", "flood_zone", "night_pop_under65", "night_pop_65plus"],
           "buildings": rows}
    os.makedirs(baseline_dir(), exist_ok=True)
    tmp = path(fips) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    os.replace(tmp, path(fips))
    return summary(fips)


_summaries: dict[str, tuple[float, dict[str, Any]]] = {}


def summary(fips: str) -> dict[str, Any]:
    """Aggregate only: counts and value by use, flood-zone exposure. Kept in
    memory until the county's file changes (the files are megabytes each)."""
    if not _FIPS.match(fips or "") or not os.path.exists(path(fips)):
        raise FileNotFoundError(fips)
    p = path(fips)
    mt = os.path.getmtime(p)
    hit = _summaries.get(p)
    if hit and hit[0] == mt:
        return dict(hit[1])
    out = _summarize(fips)
    _summaries[p] = (mt, out)
    return dict(out)


def _summarize(fips: str) -> dict[str, Any]:
    with open(path(fips), encoding="utf-8") as fh:
        d = json.load(fh)
    rows = d["buildings"]
    by_use: Counter = Counter()
    val_use: Counter = Counter()
    sfha = 0
    total = 0.0
    people = 0.0
    for r in rows:
        u = _use(r[3])
        v = (r[5] or 0) + (r[6] or 0)
        by_use[u] += 1
        val_use[u] += v
        total += v
        people += (r[8] or 0) + (r[9] or 0)
        if str(r[7] or "").upper().startswith(("A", "V")):
            sfha += 1
    return {"fips": fips, "county": d["county"], "generated_utc": d["generated_utc"], "source": d["source"],
            "buildings": len(rows), "value_usd": round(total), "night_population": round(people),
            "in_flood_zone": sfha,
            "by_use": [{"use": u, "buildings": n, "value_usd": round(val_use[u])} for u, n in by_use.most_common()]}


def list_counties() -> list[dict[str, Any]]:
    d = baseline_dir()
    out = []
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if f.endswith(".json") and _FIPS.match(f[:-5]):
            try:
                out.append(summary(f[:-5]))
            except (OSError, ValueError, KeyError):
                continue
    return out


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m terratriage.ops.baseline")
    ap.add_argument("--county", required=True, help="county FIPS, e.g. 37199")
    a = ap.parse_args()
    s = build(a.county)
    print(f"{s['county']} County: {s['buildings']:,} buildings, ${s['value_usd']:,} structure + contents value")


if __name__ == "__main__":
    main()
