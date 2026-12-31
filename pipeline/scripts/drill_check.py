"""Does a short drill's range hold its own sealed answer?

    python scripts/drill_check.py [draws]

About 200 neighbouring homes in a development area, one wave, every card read
right, blocked homes not reached: the 30 to 60 minute exercise a county would
run. Prints how often the sealed number fell inside the range after that wave."""
import os
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
AREAS = ("swannanoa", "old_fort", "spruce_pine", "marion_df23")


def one(job):
    kind, seed = job
    from terratriage.ops import survey

    rng = np.random.default_rng(seed)
    with tempfile.TemporaryDirectory() as d:
        os.environ["NCR_COUNT_DIR"] = d
        homes, _ = survey.homes_from_area(AREAS[seed % 4])
        c = homes[rng.integers(len(homes))]
        near = sorted(homes, key=lambda h: (h[1] - c[1]) ** 2 * .66 + (h[2] - c[2]) ** 2)[:200]
        text = "Latitude,Longitude,Address\n" + "\n".join(f"{h[2]},{h[1]},{i} Test" for i, h in enumerate(near))
        cid = survey.create("drill", {"kind": "list", "csv": text}, "t", False, seed=seed, drill=kind)["id"]
        ans = survey._answer(cid)
        survey.open_wave(cid, "t", 3)
        hs = [h["id"] for s in survey.state(cid, homes=True)["visits"] for h in s["homes"]]
        survey.add_visits(cid, [{"id": f"00000000-0000-4000-8000-{i:012d}", "home": h, "level": "unreached" if ans[h][1] else ans[h][0],
                                 "at": "2026-12-31T00:00:00Z"} for i, h in enumerate(hs)], "t")
        survey.close_wave(cid, "t")
        k = survey.state(cid)["looks"][-1]
        truth = sum(v[0] in survey.SEVERE for v in ans.values())
        return kind, truth, k["low"], k["high"], k["estimate"], len(hs), k["low"] <= truth <= k["high"], k["low"] <= truth


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    with ProcessPoolExecutor(4) as pool:
        got = list(pool.map(one, [(k, s) for k in ("flood", "wind") for s in range(n)], chunksize=10))
    for k in ("flood", "wind"):
        g = [x for x in got if x[0] == k]
        a = np.array([x[1:6] for x in g], float)
        print(f"{k:6s} {len(g)} draws: range held {np.mean([x[6] for x in g]):.1%}, at least right {np.mean([x[7] for x in g]):.1%}, "
              f"homes in the wave {np.median(a[:, 4]):.0f}, true number {np.percentile(a[:, 0], 10):.0f} to {np.percentile(a[:, 0], 90):.0f}, "
              f"estimate off by {np.mean(a[:, 3] - a[:, 0]):+.1f} homes on average, range {np.median(a[:, 2] - a[:, 1]):.0f} homes wide")
