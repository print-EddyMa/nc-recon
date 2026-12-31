"""Does the range hold on short lists? python scripts/count_small.py > docs/count/small.txt

Lists under 300 homes use smaller waves (survey.wave_sizes), which the main
backtest did not cover. Development disasters only: neighbouring homes are cut
out of real fires and counties, then counted in waves exactly as the app does."""
import os
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import count_backtest as B  # noqa: E402
from terratriage.ops import count as C, survey  # noqa: E402

SIZES = (40, 80, 150, 290, 600)


def one(job):
    pid, kind, lon, lat, y, reps = job
    rng = np.random.default_rng(zlib.crc32(pid.encode()))
    rows = []
    for size in SIZES:
        if len(y) < 1.2 * size:
            continue
        for rep in range(reps):
            c = rng.integers(len(y))
            near = np.argsort(np.hypot((lon - lon[c]), (lat - lat[c])), kind="stable")[:size]
            x, a, t = lon[near], lat[near], y[near]
            flag = rng.random(size) < np.where(t, .234, .035)
            pl = C.plan(range(size), x, a, np.where(flag, .6, .1), stops=survey.wave_sizes(-(-size // 4))[0], per_stop=4, seed=rep)
            S = pl["strata"]
            stops = sum(s["stops"] for s in S)
            m = [s["first_round"] for s in S]
            looks = 0
            while True:
                st = [{"homes": s["homes"], "stops": s["stops"], "prior_rate": s["prior_rate"], "hit": [int(t[g].sum()) for g in s["order"][:k]],
                       "seen": [len(g) for g in s["order"][:k]], "lost": [0] * k} for s, k in zip(S, m)]
                e = C.estimate(st, draws=1500, seed=rep)
                looks += 1
                if (e["complete"] and (e["high"] - e["low"]) / 2 <= survey.GOOD * max(e["estimate"], 1)) or sum(m) >= min(stops, 400):
                    break
                m = [k + int(z) for k, z in zip(m, C.next_round(st, survey.wave_sizes(stops)[1]))]
            rows.append((kind, size, int(t.sum()), e["visited"], e["low"], e["high"], e["estimate"], looks))
    return rows


if __name__ == "__main__":
    jobs = [(p[1], p[2], p[3], p[4], p[5], 60 if p[2] == "fires" else 4) for p in list(B.fires()) + list(B.counties(200, False)) if not B.is_holdout(p[0])]
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 4) - 2)) as ex:
        d = pd.DataFrame([r for z in ex.map(one, jobs, chunksize=2) for r in z], columns=["kind", "size", "T", "visited", "low", "high", "est", "waves"])
    d["inside"], d["floor"] = (d.low <= d["T"]) & (d["T"] <= d.high), d.low <= d["T"]
    d["share"] = d.visited / d["size"]
    some = d[d["T"] > 0]
    for name, q in (("all lists", d), ("lists with any badly damaged home", some)):
        print(name)
        print(q.groupby(["kind", "size"]).agg(runs=("T", "size"), range_held=("inside", "mean"), low_end_held=("floor", "mean"),
                                              homes_visited=("visited", "median"), share_visited=("share", "median"),
                                              waves=("waves", "median")).round(3).to_string(), "\n")
