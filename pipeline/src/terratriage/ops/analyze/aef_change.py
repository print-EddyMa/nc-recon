"""AlphaEarth change around an assessed area: `python scripts/run.py aef-change --area X`
(or `python -m terratriage.ops.analyze.aef_change --area X`).

AREA-LEVEL TRIAGE, NOT A BUILDING-LEVEL EVIDENCE CHANNEL. The result is never
fused into a structure's damage level, never moves a probability, and never
gates an export. It points an analyst at ground that changed more between two
years than ground normally does: landslide scars, debris fields, channels that
moved, cleared or rebuilt blocks.

Method
  * Read the AlphaEarth annual embedding (collect/alphaearth.py, 10 m) for the
    "before" and "after" years (default 2023 and 2025 for Helene; the 2024
    annual mixes nine months before the storm with three after), and for a
    control pair of the same length that no disaster separates (default 2021
    and 2023).
  * change = 1 - cosine similarity per pixel, for both pairs.
  * The control pair says how much this ground normally changes in two years.
    Its 99th percentile over the whole grid is the display floor: only pixels
    whose after-pair change exceeds it are drawn. That rule uses no labels.
  * Per building: mean and max of the after-pair change over the footprint
    buffered by BUFFER_M (all pixels the shape touches), plus the control mean.
    A building is "above normal change" when its mean exceeds the control
    floor. Counts of those by NC Recon level and by search-team level are
    reported as a description, not as a validated rule.

Caveats carried into every output: 10 m pixels are larger than most houses;
an annual embedding blends a whole year of passes; the 2025 year includes
clean-up, demolition and rebuilding; change is not damage (harvests, new
construction and river-bar shifts also change).

Hold-out hygiene: refuses TEST areas unless --allow-test.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any

import numpy as np

from .. import DISCLAIMER, OPS_OUT
from ..provenance import utc_now

BEFORE, AFTER = 2023, 2025
CONTROL = (2021, 2023)
PAD_M = 400.0
BUFFER_M = 10.0
FLOOR_PCTL = 99.0
LEVELS = ["no_damage", "affected", "minor", "major", "destroyed"]
ROLE = "area-level triage; not a building-level evidence channel; not fused into damage levels"
CAVEATS = [
    "Area-level triage only: never fused into a building's damage level or used as evidence for one.",
    "10 m pixels are larger than most houses, so a building's value mixes its yard, street and neighbours.",
    "Each year is one embedding of the whole year's satellite passes; 2025 includes clean-up, demolition and rebuilding.",
    "Change is not damage: harvests, new construction, leaf and river-bar shifts also change the embedding.",
    "The display floor is the 99th percentile of a two-year control pair with no disaster between, not a fitted threshold.",
    "Produced from the AlphaEarth Foundations Satellite Embedding dataset (Google and Google DeepMind), CC BY 4.0, "
    "via an unofficial Source Cooperative mirror.",
]


def sidecar(area: str, ext: str = "json") -> str:
    return os.path.join(OPS_OUT, f"{area}.aef_change.{ext}")


def _polys(features: list[dict], crs: str) -> dict[str, Any]:
    from pyproj import Transformer
    from shapely.geometry import shape
    from shapely.ops import transform as stf

    tr = Transformer.from_crs(4326, crs, always_xy=True).transform
    out = {}
    for f in features:
        p = f.get("properties") or {}
        g = f.get("geometry") or {}
        if g.get("type") in ("Polygon", "MultiPolygon") and p.get("ncr_id"):
            out[p["ncr_id"]] = stf(tr, shape(g))
    return out


def building_stats(post: np.ndarray, ctrl: np.ndarray, transform, polys: dict[str, Any],
                   buffer_m: float = BUFFER_M) -> dict[str, dict]:
    """Mean/max after-pair change and control mean over each buffered footprint."""
    from affine import Affine
    from rasterio.features import geometry_mask

    H, W = post.shape
    out: dict[str, dict] = {}
    for nid, p in polys.items():
        g = p.buffer(buffer_m)
        x0, y0, x1, y1 = g.bounds
        c0 = max(int((x0 - transform.c) / transform.a), 0)
        c1 = min(int((x1 - transform.c) / transform.a) + 1, W)
        r0 = max(int((y1 - transform.f) / transform.e), 0)
        r1 = min(int((y0 - transform.f) / transform.e) + 1, H)
        if c1 <= c0 or r1 <= r0:
            continue
        m = geometry_mask([g], out_shape=(r1 - r0, c1 - c0), transform=transform @ Affine.translation(c0, r0),
                          invert=True, all_touched=True)
        v = post[r0:r1, c0:c1][m]
        c = ctrl[r0:r1, c0:c1][m]
        ok = np.isfinite(v)
        if not ok.any():
            continue
        cv = c[np.isfinite(c)]
        out[nid] = {"n_px": int(ok.sum()), "mean": round(float(v[ok].mean()), 4), "max": round(float(v[ok].max()), 4),
                    "control_mean": round(float(cv.mean()), 4) if cv.size else None}
    return out


def overlay_png(post: np.ndarray, floor: float, top: float) -> bytes:
    """RGBA: transparent at or below `floor`, amber to red with rising opacity up to `top`."""
    from io import BytesIO

    from PIL import Image

    t = np.clip((post - floor) / max(top - floor, 1e-6), 0, 1)
    t[~np.isfinite(post)] = 0
    show = np.isfinite(post) & (post > floor)
    amber, red = np.array([245, 158, 11], np.float32), np.array([220, 38, 38], np.float32)
    rgb = amber[None, None, :] * (1 - t[..., None]) + red[None, None, :] * t[..., None]
    a = np.where(show, 90 + 150 * t, 0)
    img = np.dstack([rgb, a]).astype(np.uint8)
    buf = BytesIO()
    Image.fromarray(img, "RGBA").save(buf, "PNG", optimize=True)
    return buf.getvalue()


def corners(grid: dict, crs: str) -> list[list[float]]:
    """Image corners in lon/lat, MapLibre order: top-left, top-right, bottom-right, bottom-left."""
    from pyproj import Transformer

    tr = Transformer.from_crs(crs, 4326, always_xy=True)
    x0, y0, x1, y1 = grid["bbox_utm"]
    return [[round(c, 7) for c in tr.transform(x, y)] for x, y in ((x0, y1), (x1, y1), (x1, y0), (x0, y0))]


def _pct(a: np.ndarray, qs=(50, 90, 99, 99.9)) -> dict[str, float]:
    v = a[np.isfinite(a)]
    return {f"p{q:g}": round(float(np.percentile(v, q)), 4) for q in qs} if v.size else {}


def _sar_levels(area: str) -> dict[str, str]:
    p = os.path.join(OPS_OUT, f"{area}.sarcop_reference.json")
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as fh:
        d = json.load(fh)
    return {x["ncr_id"]: x["sar"] for x in d.get("pairs") or [] if x.get("ncr_id") and x.get("sar")}


def _by_level(stats: dict[str, dict], level_of: dict[str, str], floor: float) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for lv in LEVELS:
        vals = [s["mean"] for k, s in stats.items() if level_of.get(k) == lv]
        if not vals:
            continue
        out[lv] = {"n": len(vals), "above_normal": sum(1 for v in vals if v > floor),
                   "median_mean_change": round(float(np.median(vals)), 4)}
    return out


def compute(features: list[dict], *, before: int = BEFORE, after: int = AFTER,
            control: tuple[int, int] = CONTROL, index=None, reader=None) -> dict[str, Any]:
    """Change rasters and per-building values for these structures. `reader(year, crs, grid, bbox_wgs84)`
    returns (raw int8 (64,h,w), tiles); the default reads the AlphaEarth mirror."""
    from affine import Affine

    from ..collect import alphaearth as aef

    cents = [f["properties"]["centroid"] for f in features if (f.get("properties") or {}).get("centroid")]
    if not cents:
        raise ValueError("no structures with centroids")
    lon = float(np.median([c[0] for c in cents]))
    lat = float(np.median([c[1] for c in cents]))
    crs = aef.utm_crs_for(lon, lat)
    polys = _polys(features, crs)
    if not polys:
        raise ValueError("no footprints")
    bs = [p.bounds for p in polys.values()]
    bbox_utm = (min(b[0] for b in bs) - PAD_M, min(b[1] for b in bs) - PAD_M,
                max(b[2] for b in bs) + PAD_M, max(b[3] for b in bs) + PAD_M)
    grid = aef.grid_for(bbox_utm)
    from pyproj import Transformer

    inv = Transformer.from_crs(crs, 4326, always_xy=True)
    xs, ys = inv.transform([grid["bbox_utm"][0], grid["bbox_utm"][2]] * 2,
                           [grid["bbox_utm"][1]] * 2 + [grid["bbox_utm"][3]] * 2)
    bbox_wgs84 = (min(xs), min(ys), max(xs), max(ys))
    read = reader or (lambda y, c, g, b: aef.read_raw(y, c, g, bbox_wgs84=b, index=index))
    years = sorted({before, after, *control})
    emb, tiles, timing = {}, {}, {}
    for y in years:
        t0 = time.time()
        raw, tiles[y] = read(y, crs, grid, bbox_wgs84)
        emb[y] = aef.dequantize(raw)
        timing[str(y)] = round(time.time() - t0, 1)
    post = aef.change(emb[before], emb[after])
    ctrl = aef.change(emb[control[0]], emb[control[1]])
    x0, _, _, y1 = grid["bbox_utm"]
    transform = Affine(grid["res_m"], 0, x0, 0, -grid["res_m"], y1)
    floor_v = ctrl[np.isfinite(ctrl)]
    if not floor_v.size:
        raise ValueError("control pair has no valid pixels here")
    floor = float(np.percentile(floor_v, FLOOR_PCTL))
    pv = post[np.isfinite(post)]
    top = max(float(np.percentile(pv, 99.9)) if pv.size else floor * 2, floor * 1.5)
    stats = building_stats(post, ctrl, transform, polys)
    return {"crs": crs, "grid": grid, "corners": corners(grid, crs), "post": post, "control": ctrl,
            "floor": floor, "top": top, "stats": stats, "tiles": tiles, "years": years, "read_sec": timing,
            "before": before, "after": after, "control_years": list(control)}


def compare_area(area: str, *, before: int = BEFORE, after: int = AFTER, control: tuple[int, int] = CONTROL,
                 allow_test: bool = False, write: bool = True, reader=None) -> dict[str, Any]:
    from ..collect import alphaearth as aef

    with open(os.path.join(OPS_OUT, f"{area}.geojson"), encoding="utf-8") as fh:
        fc = json.load(fh)
    run = fc.get("properties") or {}
    aoi = run.get("aoi") or {}
    if aoi.get("role") == "TEST" and not allow_test:
        raise SystemExit(f"{area} is a TEST (hold-out) area; refusing to measure it unless --allow-test")
    t0 = time.time()
    m = compute(fc["features"], before=before, after=after, control=control, reader=reader)
    floor = m["floor"]
    ncr_level = {f["properties"]["ncr_id"]: f["properties"].get("damage_level")
                 for f in fc["features"] if (f.get("properties") or {}).get("ncr_id")}
    sar_level = _sar_levels(area)
    above = sorted(k for k, s in m["stats"].items() if s["mean"] > floor)
    px = m["post"][np.isfinite(m["post"])]
    out = {
        "area": area, "role": aoi.get("role"), "county": aoi.get("county"), "generated_utc": utc_now(),
        "run_id": run.get("run_id"), "disclaimer": DISCLAIMER, "product_role": ROLE,
        "years": {"before": m["before"], "after": m["after"], "control": m["control_years"]},
        "rule": (f"change = 1 - cosine similarity of the {m['before']} and {m['after']} annual embeddings; "
                 f"drawn where it exceeds the {FLOOR_PCTL:g}th percentile of the {m['control_years'][0]} to "
                 f"{m['control_years'][1]} change over the same grid; per building, mean over the footprint "
                 f"buffered {BUFFER_M:g} m"),
        "display_floor": round(floor, 4), "display_top": round(m["top"], 4),
        "grid": {**m["grid"], "crs": m["crs"]}, "corners": m["corners"],
        "pixels": {"valid": int(px.size), "above_floor": int((px > floor).sum()),
                   "above_floor_share": round(float((px > floor).mean()), 4) if px.size else None},
        "change_percentiles": {"after_pair": _pct(m["post"]), "control_pair": _pct(m["control"])},
        "structures": len(ncr_level), "measured": len(m["stats"]), "above_normal": len(above),
        "by_ncr_level": _by_level(m["stats"], ncr_level, floor),
        "by_search_team_level": _by_level(m["stats"], sar_level, floor) if sar_level else None,
        "buildings": m["stats"],
        "provenance": aef.provenance(m["years"], m["tiles"]),
        "attribution": aef.ATTRIBUTION,
        "caveats": CAVEATS,
        "read_sec": m["read_sec"], "runtime_sec": round(time.time() - t0, 1),
    }
    if write:
        p = sidecar(area)
        with open(p + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1)
        png = overlay_png(m["post"], floor, m["top"])
        with open(sidecar(area, "png") + ".tmp", "wb") as fh:
            fh.write(png)
        os.replace(sidecar(area, "png") + ".tmp", sidecar(area, "png"))
        os.replace(p + ".tmp", p)
    return out


def main(argv: list[str] | None = None) -> None:
    import argparse

    ap = argparse.ArgumentParser(description="AlphaEarth change around an assessed area (area-level triage)")
    ap.add_argument("--area", required=True)
    ap.add_argument("--before", type=int, default=BEFORE)
    ap.add_argument("--after", type=int, default=AFTER)
    ap.add_argument("--control", type=int, nargs=2, default=list(CONTROL), metavar=("FROM", "TO"))
    ap.add_argument("--allow-test", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args(argv)
    r = compare_area(a.area, before=a.before, after=a.after, control=tuple(a.control),
                     allow_test=a.allow_test, write=not a.no_write)
    print(f"{r['area']} ({r['role']}): {r['years']['before']} to {r['years']['after']}, control "
          f"{r['years']['control'][0]} to {r['years']['control'][1]}; floor {r['display_floor']}; "
          f"{r['pixels']['above_floor']} of {r['pixels']['valid']} pixels above it; "
          f"{r['above_normal']} of {r['measured']} buildings above normal change; reads {r['read_sec']} s")
    print("  by NC Recon level:", r["by_ncr_level"])
    if r["by_search_team_level"]:
        print("  by search-team level:", r["by_search_team_level"])


if __name__ == "__main__":
    main()
