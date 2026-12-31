"""How many homes rescue teams marked Major or Destroyed after Helene are
missing from the list a count is drawn from.

    python scripts/list_gaps.py

Development areas only. A rescue-team point counts as on the list when a home
on the list is within 25 m (their phones were good to about 5 m, and a point
is taken from the road or the door)."""
import json
import os
import sys

import numpy as np
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from terratriage.ops import OPS_OUT, survey  # noqa: E402
from terratriage.ops.analyze import sarcop_reference as sar  # noqa: E402

AREAS = ("swannanoa", "old_fort", "spruce_pine", "marion_df23")


def main():
    tot = np.zeros(4, int)
    print(f"{'':14s}{'marked':>8s}{'on list':>9s}{'on it, not':>12s}{'not there':>11s}\n{'':14s}{'by teams':>8s}{'as home':>9s}{'as a home':>12s}{'at all':>11s}")
    for a in AREAS:
        fc = json.load(open(os.path.join(OPS_OUT, f"{a}.geojson")))
        every = np.array([f["properties"]["centroid"] for f in fc["features"] if f["properties"].get("centroid")])
        homes = np.array([[h[1], h[2]] for h in survey.homes_from_area(a)[0]])
        w, s, e, n = *every.min(0), *every.max(0)
        k = np.array([np.cos(np.radians((s + n) / 2)) * 111320, 110540])
        pts = [p for p in sar.fetch_points((w, s, e, n), cache_max_age_s=1e10) if str(p["category"] or "").lower() == "structure"
               and str(p["waypoint"] or "").lower() in sar.SEVERE and p["program_type"] in sar.HOMES and w <= p["lon"] <= e and s <= p["lat"] <= n]
        if not pts:
            print(f"{a:14s}{0:8d}")
            continue
        xy = np.unique(np.round(np.array([[p["lon"], p["lat"]] for p in pts]) * k, 0), axis=0)
        near_home, _ = cKDTree(homes * k).query(xy)
        near_any, _ = cKDTree(every * k).query(xy)
        on, other = near_home <= 25, (near_home > 25) & (near_any <= 25)
        row = np.array([len(xy), on.sum(), other.sum(), (~on & ~other).sum()])
        tot += row
        print(f"{a:14s}{row[0]:8d}{row[1]:9d}{row[2]:12d}{row[3]:11d}")
    print(f"{'all':14s}{tot[0]:8d}{tot[1]:9d}{tot[2]:12d}{tot[3]:11d}")


if __name__ == "__main__":
    main()
