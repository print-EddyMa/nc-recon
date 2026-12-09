"""Flood depth-damage model learned from NFIP claims, with a held-out evaluation.

Data (OpenFEMA FIMA NFIP redacted claims v3, ``nfip_claims`` view):

* depth: ``interiorWaterDepth``, inches, "based on interior water marks
  relative to the lowest adjacent grade" (OpenFEMA field definition). The older
  ``waterDepth`` field is not used: the dictionary says some values were given
  in feet, and on claims carrying both fields the two are uncorrelated
  (r = 0.005 on this download).
* target: building damage ratio = ``buildingDamageAmount`` (actual cash value of
  the damage) / ``buildingReplacementCost``, clipped to [0, 1]. Replacement cost
  is the denominator Hazus and USACE depth-damage curves use.
* filters: 0 < depth < 240 in; replacement cost at least $10,000; damage
  amount present.

Split (fixed before any model was fit): train on losses before 2023; test on
losses in 2023 and later; report the NC Hurricane Helene claims (subset of the
test years) on their own.

Baselines:

* USACE generic depth-damage curve, one story, no basement, structure (mean
  damage percent by depth above the first floor), Economic Guidance Memorandum
  EGM 01-03 (2000), Table 2. Values transcribed here; check them against the
  memorandum before quoting the baseline outside this report. Depth above the
  first floor is taken as interior depth minus a fixed 1 ft first-floor height.
* depth-only: the same learner given depth alone, to show what the building
  attributes add.

Metrics on the test set: mean absolute error of the ratio; agreement of the
FEMA-style level implied by the ratio (NC Recon's money ratio bins, from CAL
FIRE's inspection definitions: under 1% none, 1-10% Affected, 10-25% Minor,
25-50% Major, over 50% Destroyed); and the substantial-damage call (damage at
least 50% of the building's pre-flood value, 44 CFR 59.1; pre-flood value =
``buildingPropertyValue``, the adjuster's actual cash value).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import corpus_dir

# EGM 01-03 Table 2, one story no basement, structure, mean % damage at depth (ft) above first floor
USACE_ONE_STORY_NB = {-2: 2.5, -1: 2.5, 0: 13.4, 1: 23.3, 2: 32.1, 3: 40.1, 4: 47.1, 5: 53.2, 6: 58.6,
                      7: 63.2, 8: 67.2, 9: 70.5, 10: 73.2, 11: 75.4, 12: 77.2, 13: 78.5, 14: 79.5,
                      15: 80.2, 16: 80.7}
FIRST_FLOOR_FT = 1.0

FEATURES = ["depth_in", "floors", "basement", "foundation", "elevated", "occupancy", "year_built",
            "post_firm", "primary", "cause"]
CATEGORICAL = ["floors", "basement", "foundation", "occupancy", "cause"]

QUERY = """
SELECT interiorWaterDepth::DOUBLE AS depth_in,
       coalesce(numberOfFloorsInTheInsuredBuilding, -1) AS floors,
       coalesce(basementEnclosureCrawlspaceType, -1) AS basement,
       coalesce(TRY_CAST(foundationType AS INTEGER), -1) AS foundation,
       CASE WHEN elevatedBuildingIndicator THEN 1 WHEN NOT elevatedBuildingIndicator THEN 0 ELSE -1 END AS elevated,
       CASE WHEN occupancyType IN (1, 11) THEN 1 WHEN occupancyType IN (2, 12) THEN 2
            WHEN occupancyType IN (3, 13, 14, 15, 16) THEN 3 WHEN occupancyType IN (4, 6, 17, 18, 19) THEN 4
            ELSE 0 END AS occupancy,
       year(originalConstructionDate)::DOUBLE AS year_built,
       CASE WHEN postFIRMConstructionIndicator THEN 1 ELSE 0 END AS post_firm,
       CASE WHEN primaryResidenceIndicator THEN 1 ELSE 0 END AS primary,
       CASE causeOfDamage WHEN '1' THEN 1 WHEN '2' THEN 2 WHEN '4' THEN 4 ELSE 0 END AS cause,
       least(greatest(buildingDamageAmount::DOUBLE / buildingReplacementCost, 0), 1) AS ratio,
       buildingDamageAmount::DOUBLE AS damage, buildingReplacementCost::DOUBLE AS rc,
       buildingPropertyValue::DOUBLE AS acv,
       yearOfLoss AS year, state, coalesce(floodEvent, '') AS event
FROM nfip_claims
WHERE interiorWaterDepth > 0 AND interiorWaterDepth < 240
  AND buildingReplacementCost >= 10000 AND buildingDamageAmount IS NOT NULL
"""


def usace_baseline(depth_in: np.ndarray) -> np.ndarray:
    xs = np.array(sorted(USACE_ONE_STORY_NB))
    ys = np.array([USACE_ONE_STORY_NB[x] for x in xs]) / 100.0
    ft = depth_in / 12.0 - FIRST_FLOOR_FT
    return np.interp(ft, xs, ys, left=0.0, right=ys[-1])


BINS = [0.01, 0.10, 0.25, 0.50]
LEVEL_NAMES = ["none", "affected", "minor", "major", "destroyed"]


def level_of(ratio: np.ndarray) -> np.ndarray:
    return np.digitize(ratio, BINS)


def metrics(y: np.ndarray, p: np.ndarray, rc: np.ndarray, acv: np.ndarray, damage: np.ndarray) -> dict[str, Any]:
    ly, lp = level_of(y), level_of(p)
    ok = acv > 0
    sd_true = (damage[ok] / acv[ok]) >= 0.5
    sd_pred = (p[ok] * rc[ok] / acv[ok]) >= 0.5
    tp = int((sd_true & sd_pred).sum())
    fp = int((~sd_true & sd_pred).sum())
    fn = int((sd_true & ~sd_pred).sum())
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    f1 = 2 * prec * rec / (prec + rec) if prec and rec else None
    return {
        "n": int(len(y)),
        "mae_ratio": round(float(np.mean(np.abs(y - p))), 4),
        "level_exact": round(float(np.mean(ly == lp)), 4),
        "level_within_one": round(float(np.mean(np.abs(ly - lp) <= 1)), 4),
        "substantial_damage": {"n_with_value": int(ok.sum()), "true_positive_rate_base": round(float(sd_true.mean()), 4),
                               "precision": None if prec is None else round(prec, 4),
                               "recall": None if rec is None else round(rec, 4),
                               "f1": None if f1 is None else round(f1, 4)},
    }


def load(c=None):
    from .store import connect

    c = c or connect()
    return c.execute(QUERY).df()


def train(log: Callable[[str], None] = print, out_doc: Path | None = None) -> dict[str, Any]:
    from sklearn.ensemble import HistGradientBoostingRegressor

    t0 = time.time()
    df = load()
    df["year_built"] = df["year_built"].where(df["year_built"].between(1800, 2026))
    train_m = df["year"] < 2023
    test_m = df["year"] >= 2023
    helene_m = test_m & (df["state"] == "NC") & (df["event"] == "Hurricane Helene")
    log(f"  claims usable: {len(df):,}; train {int(train_m.sum()):,} (before 2023); test {int(test_m.sum()):,} "
        f"(2023 on); NC Helene {int(helene_m.sum()):,}")
    X = df[FEATURES].to_numpy(dtype=float)
    y = df["ratio"].to_numpy()
    cat = [FEATURES.index(c) for c in CATEGORICAL]
    params = dict(loss="absolute_error", max_iter=400, learning_rate=0.08, max_leaf_nodes=63,
                  min_samples_leaf=200, categorical_features=cat, random_state=0)
    model = HistGradientBoostingRegressor(**params).fit(X[train_m], y[train_m])
    depth_only = HistGradientBoostingRegressor(loss="absolute_error", max_iter=200, random_state=0).fit(
        X[train_m][:, :1], y[train_m])

    res: dict[str, Any] = {}
    for name, m in (("test_2023_on", test_m), ("nc_helene", helene_m)):
        if not m.any():
            continue
        args = (df.loc[m, "rc"].to_numpy(), df.loc[m, "acv"].to_numpy(), df.loc[m, "damage"].to_numpy())
        res[name] = {
            "model": metrics(y[m], np.clip(model.predict(X[m]), 0, 1), *args),
            "depth_only": metrics(y[m], np.clip(depth_only.predict(X[m][:, :1]), 0, 1), *args),
            "usace_egm_01_03": metrics(y[m], usace_baseline(X[m][:, 0]), *args),
        }
    # learned curve for a one-story slab single-family home, for the model card
    grid = np.array([6, 12, 18, 24, 36, 48, 72, 96, 120], dtype=float)
    proto = np.tile(np.array([0, 1, 0, 1, 0, 1, 1980, 0, 1, 2], dtype=float), (len(grid), 1))
    proto[:, 0] = grid
    curve = [{"depth_in": int(d), "model": round(float(v), 3), "usace": round(float(u), 3)}
             for d, v, u in zip(grid, np.clip(model.predict(proto), 0, 1), usace_baseline(grid))]
    out = {
        "model": "ncrecon-nfip-depth-damage-v0",
        "source": "OpenFEMA FIMA NFIP redacted claims v3 (NfipClaimsV3.parquet)",
        "claims_in_file": None,
        "claims_usable": int(len(df)),
        "train": {"rule": "yearOfLoss < 2023", "n": int(train_m.sum())},
        "test": {"rule": "yearOfLoss >= 2023", "n": int(test_m.sum())},
        "nc_helene": {"rule": "state NC, floodEvent 'Hurricane Helene'", "n": int(helene_m.sum())},
        "features": FEATURES, "params": {k: v for k, v in params.items() if k != "categorical_features"},
        "results": res, "curve_one_story_slab_single_family": curve,
        "trained_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "seconds": round(time.time() - t0, 1),
    }
    from .store import connect

    out["claims_in_file"] = int(connect().execute("SELECT count(*) FROM nfip_claims").fetchone()[0])
    mdir = corpus_dir() / "models"
    mdir.mkdir(parents=True, exist_ok=True)
    import pickle

    with open(mdir / "nfip_depth_damage.pkl", "wb") as f:
        pickle.dump({"model": model, "features": FEATURES}, f)
    (mdir / "nfip_depth_damage.json").write_text(json.dumps(out, indent=2))
    if out_doc:
        out_doc.parent.mkdir(parents=True, exist_ok=True)
        out_doc.write_text(json.dumps(out, indent=2))
    log(f"  trained in {out['seconds']} s")
    return out


_MODEL = None


def predict_ratio(depth_in: float, floors: int = 1, basement: int = 0, foundation: int = 1,
                  elevated: int = 0, occupancy: int = 1, year_built: float = float("nan"),
                  post_firm: int = 0, primary: int = 1, cause: int = 2) -> float | None:
    """Building damage ratio for one structure, or None if the model has not been trained here."""
    global _MODEL
    if _MODEL is None:
        p = corpus_dir() / "models" / "nfip_depth_damage.pkl"
        if not p.exists():
            return None
        import pickle

        with open(p, "rb") as f:
            _MODEL = pickle.load(f)["model"]
    x = np.array([[depth_in, floors, basement, foundation, elevated, occupancy, year_built, post_firm,
                   primary, cause]], dtype=float)
    return float(np.clip(_MODEL.predict(x)[0], 0, 1))
