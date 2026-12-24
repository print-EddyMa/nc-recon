"""Add the flood model's second look to an assessment made before it existed.

`python scripts/run.py ops-second-look --area swannanoa`

No call, probability or count of damage changes. Buildings called No damage or
Affected that the model reads as possibly damaged join the review list, and
every building gets the signal that orders it. New assessments do this while
they run (pipeline.add_m2)."""
from __future__ import annotations

import json
import os
from typing import Any

from .. import OPS_OUT, RAW_DIR


def apply(fc: dict[str, Any], preds: list[dict | None], at: float) -> int:
    """Attach one prediction per assessed building; returns how many joined the review list."""
    from ..model.flood import channel

    feats = [f for f in fc["features"] if f["properties"].get("damage_level")]
    if len(feats) != len(preds):
        raise ValueError(f"{len(preds)} predictions for {len(feats)} buildings")
    added = 0
    for f, pred in zip(feats, preds):
        p = f["properties"]
        ch = channel(pred)
        ch.weight = 0.0
        p["evidence"] = [e for e in p["evidence"] if e["id"] != "M2"] + [ch.to_dict()]
        p["review_reasons"] = [r for r in p["review_reasons"] if not r.startswith("POSSIBLE_DAMAGE_")]
        signal = None if pred is None else round(1 - pred["probs"][0], 3)
        p["damage_signal"] = signal
        if signal is not None and signal >= at and p["damage_level"] in ("no_damage", "affected"):
            p["review_reasons"].append(f"POSSIBLE_DAMAGE_{signal:.2f}")
            added += not p["needs_review"]
        p["needs_review"] = bool(p["review_reasons"])
    fc["properties"]["n_needs_review"] = sum(f["properties"]["needs_review"] for f in feats)
    return added


def run(area: str) -> dict[str, Any]:
    from shapely.geometry import shape
    from shapely.ops import transform

    from .. import hazards as hz
    from ..geodesy import transformer
    from ..pipeline import m2_for_area
    from ..plan.events import event_for_area
    from ..process import imagery
    from .fusion import rules

    path = os.path.join(OPS_OUT, f"{area}.geojson")
    with open(path, encoding="utf-8") as fh:
        fc = json.load(fh)
    found = event_for_area(area)
    if not found:
        raise SystemExit(f"{area} is not a registered area")
    ev, _aoi = found
    pre, post = imagery.pair_for_area(RAW_DIR, area, ev.maxar_event or "")
    import rasterio

    with rasterio.open(pre.path) as ds:
        to_r = transformer("storage", ds.crs.to_epsg()).transform
    polys = [transform(to_r, shape(f["geometry"])) for f in fc["features"] if f["properties"].get("damage_level")]
    warnings: list[str] = []
    preds, why = m2_for_area(hz.channels_for(ev.hazards), ev.state, pre.path, post.path, polys, warnings)
    if preds is None:
        return {"area": area, "applied": False, "why": why}
    before = fc["properties"]["n_needs_review"]
    added = apply(fc, preds, float(rules()["fusion"]["abstain"]["m2_review_damage_at"]))
    kept = [w for w in fc["properties"]["warnings"] if not w.startswith("flood model (M2)")]
    fc["properties"]["warnings"] = kept + warnings
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(fc, fh)
    os.replace(tmp, path)
    return {"area": area, "applied": True, "review_before": before, "added": added,
            "review_now": fc["properties"]["n_needs_review"]}
