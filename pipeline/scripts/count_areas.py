"""The count on two places with real NC Recon imagery calls and real ground calls.

    python scripts/count_areas.py        writes docs/count/areas.json

Only homes with a ground call are used, and the claim is about those homes.
Swannanoa: rescue teams' calls in the first days of Helene (SARCOP). Altadena:
CAL FIRE door-to-door inspections after the Eaton fire."""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from terratriage.ops import OPS_OUT, count as C  # noqa: E402

HOMES = {"single_family", "multi_family", "manufactured_home"}
SEVERE = {"major", "destroyed"}


def area(name: str, ref: str, waves: tuple[int, int], reps: int = 1000) -> dict:
    feats = json.load(open(os.path.join(OPS_OUT, f"{name}.geojson")))["features"]
    by = {f["properties"]["ncr_id"]: f["properties"] for f in feats}
    pairs = [p for p in json.load(open(os.path.join(OPS_OUT, f"{name}.{ref}.json")))["pairs"]
             if p["program_type"] in HOMES and p["ncr_id"] in by]
    P = [by[p["ncr_id"]] for p in pairs]
    y = np.array([p["sar"] in SEVERE for p in pairs])
    lon, lat = np.array([p["centroid"] for p in P]).T
    score = np.array([p["damage_probs"]["major"] + p["damage_probs"]["destroyed"] for p in P])
    ids = [p["ncr_id"] for p in pairs]
    truth = dict(zip(ids, y))
    out = {"area": name, "homes": len(y), "truth": int(y.sum()),
           "imagery_count": int(sum(p["ncr"] in SEVERE for p in pairs)), "looks": []}
    runs = []
    for r in range(reps):
        pl = C.plan(ids, lon, lat, score, stops=waves[0], per_stop=4, seed=r)
        m = np.array([s["first_round"] for s in pl["strata"]])
        for k in range(5):
            st = [{"homes": s["homes"], "stops": s["stops"], "prior_rate": s["prior_rate"],
                   "hit": [sum(truth[i] for i in g) for g in s["order"][:m[h]]], "seen": [len(g) for g in s["order"][:m[h]]],
                   "lost": [0] * int(m[h])} for h, s in enumerate(pl["strata"])]
            e = C.estimate(st, draws=1000, seed=r)
            runs.append((k, e["visited"], e["found"], e["estimate"], e["low"], e["high"]))
            m = m + C.next_round(st, waves[1])
    a = np.array(runs, float)
    for k in range(5):
        b = a[a[:, 0] == k]
        out["looks"].append({"visited": int(np.median(b[:, 1])), "estimate": int(np.median(b[:, 3])), "low": int(np.median(b[:, 4])),
                             "high": int(np.median(b[:, 5])), "holds_truth": round(float(((b[:, 4] <= y.sum()) & (b[:, 5] >= y.sum())).mean()), 3),
                             "low_end_true": round(float((b[:, 4] <= y.sum()).mean()), 3),
                             "median_error": round(float(np.median(abs(b[:, 3] - y.sum()) / y.sum())), 3)})
    return out


if __name__ == "__main__":
    res = [area("swannanoa", "sarcop_reference", (12, 5)), area("altadena", "field_reference", (40, 20))]
    with open(os.path.join(HERE, "..", "..", "docs", "count", "areas.json"), "w") as fh:
        json.dump(res, fh, indent=1)
    for r in res:
        print({k: v for k, v in r.items() if k != "looks"})
        for x in r["looks"]:
            print("  ", x)
