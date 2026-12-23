"""Evidence channel M2: NC Recon flood and landslide model.

Same method as v0 (linear.py): frozen ImageNet ResNet-18 features of the before
and after chips, colour statistics, and a regularised logistic regression. What
differs is the labels: buildings western North Carolina counties marked after
Helene as undamaged, structure damage, or structure destroyed. Three outcomes,
because the county records do not grade damage any finer than that.

A building's score depends on how common damage is around it, so `area_probs`
estimates that share from the area's own scores (Saerens et al. 2002), held
near the training areas' share by PRIOR_N buildings' worth of evidence.

"Damaged" carries no severity. Its probability is split over Affected, Minor
and Major by SPLIT, the call is Minor, the middle of the three, and a person is
always asked to set the level.

The weights are not in the repository: the licence of the county points is not
stated. Without them the channel is unavailable and the pipeline keeps E1.
"""
from __future__ import annotations

import json
import os
from typing import Any

import numpy as np

from . import MODEL_DIR

TAG = "ncrecon-flood-v1"
OUTCOMES = ("no_damage", "damaged", "destroyed")
SPLIT = np.array([0.3, 0.4, 0.3])      # damaged -> affected, minor, major
PRIOR_N = 250
REVIEW_AT = 0.25                       # a "no damage" call this likely to be wrong goes to a person
C = 3e-4


def train(X: np.ndarray, y: np.ndarray, about: dict[str, Any], base: np.ndarray, tag: str = TAG) -> str:
    """Fit on features X and outcomes y (0, 1, 2) and store the arrays and card."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    from .linear import _params

    sc = StandardScaler().fit(X)
    clf = LogisticRegression(max_iter=5000, class_weight="balanced", C=C).fit(sc.transform(X), y)
    wdir = os.path.join(MODEL_DIR, "weights")
    os.makedirs(wdir, exist_ok=True)
    np.savez(os.path.join(wdir, f"{tag}.npz"), **_params(sc, clf))
    card = {"model": tag, "kind": "frozen_linear", "outcomes": list(OUTCOMES), "C": C,
            "base": [round(float(v), 6) for v in base], "prior_n": PRIOR_N,
            "chip": {"metres": 32.0, "pixels": 64}, **about}
    with open(os.path.join(wdir, f"{tag}.json"), "w", encoding="utf-8") as fh:
        json.dump(card, fh, indent=1)
    return os.path.join(wdir, f"{tag}.npz")


def load(tag: str = TAG) -> dict[str, Any]:
    """FileNotFoundError when the weights or the encoder are not on this machine."""
    from .fetch_encoder import encoder_path

    p = os.path.join(MODEL_DIR, "weights", tag)
    if not (os.path.exists(p + ".npz") and os.path.exists(p + ".json")):
        raise FileNotFoundError(p + ".npz")
    encoder_path()
    with open(p + ".json", encoding="utf-8") as fh:
        card = json.load(fh)
    z = np.load(p + ".npz")
    return {"tag": tag, "params": {k: z[k] for k in z.files}, "card": card}


def scores(params: dict[str, np.ndarray], X: np.ndarray) -> np.ndarray:
    """(N, 3) outcome probabilities as if all three were equally common."""
    z = ((X - params["mean"]) / params["scale"]) @ params["coef"].T + params["intercept"]
    z = z - z.max(1, keepdims=True)
    p = np.exp(z)
    return p / p.sum(1, keepdims=True)


def area_probs(p: np.ndarray, base: np.ndarray, prior_n: float = PRIOR_N, steps: int = 300) -> np.ndarray:
    """(N, 3) probabilities given how common each outcome is in this area."""
    base = np.asarray(base, float)
    pi = base.copy()
    if not len(p):
        return p
    for _ in range(steps):
        q = p * pi
        q /= q.sum(1, keepdims=True)
        new = (q.sum(0) + prior_n * base) / (len(p) + prior_n)
        done = np.abs(new - pi).max() < 1e-6
        pi = new
        if done:
            break
    q = p * pi
    return q / q.sum(1, keepdims=True)


def predict(handle: dict[str, Any], pre_path: str, post_path: str, footprints_raster_crs,
            max_nodata: float = 0.2) -> list[dict[str, Any] | None]:
    """One entry per building: None (no usable chip) or {"probs": [none, damaged, destroyed]}."""
    import rasterio
    from shapely.geometry import Point

    from ..geodesy import transformer
    from . import linear
    from .dataset import read_chips

    card = handle["card"]
    with rasterio.open(pre_path) as ds:
        to_ll = transformer(ds.crs.to_epsg(), "storage").transform
    pts = []
    for i, g in enumerate(footprints_raster_crs):
        ll = Point(*to_ll(g.centroid.x, g.centroid.y))
        pts.append({"id": i, "lon": ll.x, "lat": ll.y})
    out: list[dict[str, Any] | None] = [None] * len(pts)
    if not pts:
        return out
    pre, post, kept = read_chips(pre_path, post_path, pts, chip_m=float(card["chip"]["metres"]),
                                 px=int(card["chip"]["pixels"]), max_nodata=max_nodata)
    if kept:
        q = area_probs(scores(handle["params"], linear.features(pre, post)), card["base"], card["prior_n"])
        for k, row in zip(kept, q):
            out[k["id"]] = {"probs": [round(float(v), 6) for v in row], "detail": {"model": handle["tag"]}}
    return out


def levels(probs3) -> np.ndarray:
    """Three outcomes as the five FEMA levels."""
    p = np.asarray(probs3, float)
    return np.concatenate([p[:1], p[1] * SPLIT, p[2:]])


def channel(pred: dict[str, Any] | None):
    """Fusion channel. Its probabilities already hold the area's own share of
    damage, so the pipeline's class prior is divided out here and put back once
    by fusion.pool."""
    from ..analyze.classes import class_prior
    from ..analyze.fusion import Channel

    if pred is None:
        return Channel("M2", False, unavailable_reason="M2_NO_USABLE_CHIP")
    p3 = np.asarray(pred["probs"], float)
    lk = np.clip(levels(p3), 1e-6, None) / class_prior()
    return Channel("M2", True, lk / lk.sum(), 1.0, "held_out_evaluated",
                   [f"M2_{OUTCOMES[int(p3.argmax())].upper()}"],
                   detail={**(pred.get("detail") or {}), "outcomes": dict(zip(OUTCOMES, (round(float(v), 4) for v in p3)))})
