"""Backtest of ops/count.py on past disasters whose outcome is known.

    python scripts/count_backtest.py dev            half the disasters, as often as you like
    python scripts/count_backtest.py holdout        the other half: scored once, then refuses

Two kinds of truth, both real:
  counties  FEMA home inspections (IHP), one population per county and disaster.
            Levels are inferred from the inspection fields (corpus/store.py) and
            only applicants are in it, so it tests the sampling, not imagery.
  fires     CAL FIRE door-to-door inspections with undamaged homes recorded.
What is simulated: only what imagery would have said, using error rates
measured on NC Recon's own calls (see SCORES).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from terratriage.ops import count as C  # noqa: E402

RAW = os.path.join(HERE, "..", "data", "corpus", "raw")
OUT = os.path.join(HERE, "..", "..", "docs", "count")
# (share of severe homes flagged, share of other homes flagged, score if flagged, score if not)
SCORES = {
    "none": None,                          # no imagery: a plain random draw
    "flood": (0.234, 0.035, 0.6, 0.1),     # E1 on Swannanoa homes against rescue-team calls
    "fire": (0.792, 0.153, 0.8, 0.1),      # NC Recon on Altadena homes against CAL FIRE
}
WAVES = (40, 20, 400)      # stops in the first wave, in each later wave, and at most
GOOD = 0.30                # stop when the range is within 30% of the estimate
CREEK = os.environ.get("COUNT_CREEK") == "1"
FIRE_REPS = 15             # there are few fires, so each is drawn more often
HOLDOUT = {"ihp:4827", "fire:Eaton"}
DEV = {"fire:Palisades"}


def is_holdout(key: str) -> bool:
    if key in HOLDOUT:
        return True
    return key not in DEV and int(hashlib.sha1(key.encode()).hexdigest(), 16) % 2 == 1


def fires():
    d = pd.read_parquet(os.path.join(RAW, "dins.parquet"))
    d = d[d.STRUCTURETYPE.fillna("").str.contains("Residence|Mobile Home") & (d.DAMAGE != "Inaccessible")]
    for name, g in d.groupby("INCIDENTNAME"):
        none = (g.DAMAGE == "No Damage").mean()
        if len(g) >= 300 and none >= 0.05:              # leave out fires where only damage was logged
            y = g.DAMAGE.str.match("Major|Destroyed").to_numpy()
            yield f"fire:{name}", f"fire:{name}", "fires", g.lon.to_numpy(), g.lat.to_numpy(), y


def counties(limit: int, holdout: bool):
    import duckdb

    from terratriage.ops.corpus.store import LEVEL_SQL
    c = duckdb.connect()
    c.execute("SET memory_limit='6GB'")
    c.execute(f"""CREATE TABLE t AS SELECT disasterNumber d, fips, damagedStateAbbreviation st, censusGeoid g,
        count(level) n, count(*) FILTER (WHERE level IN ('major','destroyed')) s
        FROM (SELECT *, {LEVEL_SQL} AS level FROM read_parquet('{RAW}/ihp_registrations.parquet'))
        WHERE fips IS NOT NULL GROUP BY ALL HAVING count(level) > 0""")
    pops = c.execute("""SELECT d, fips, any_value(st) st, sum(n) n, sum(s) s FROM t GROUP BY d, fips
                        HAVING sum(n) BETWEEN 300 AND 40000 ORDER BY d, fips""").df()
    pops = pops[[is_holdout(f"ihp:{d}") == holdout for d in pops.d]]
    keep = pops[(pops.d == 4827) & (pops.st == "NC")]
    rest = pops.drop(keep.index)
    pops = pd.concat([keep, rest.sample(min(limit, len(rest)), random_state=7)])
    c.register("k", pops[["d", "fips"]])
    bg = c.execute("SELECT t.* FROM t JOIN k USING (d, fips) ORDER BY d, fips, g").df()
    for (d, f), g in bg.groupby(["d", "fips"]):
        rng = np.random.default_rng(int(d) * 100003 + int(f))
        lon = np.repeat(np.arange(len(g)), g.n) * 10.0          # neighbours = same block group
        y = np.concatenate([np.r_[np.ones(s, bool), np.zeros(n - s, bool)] for n, s in zip(g.n, g.s)])
        # the records give the block group, not the street. "creek" puts all the badly
        # damaged homes of a block group side by side, the hardest case for stops
        lat = np.arange(len(y)) / len(y) if CREEK else rng.random(len(y))
        yield f"ihp:{d}", f"ihp:{d}:{f}", "counties", lon, lat, y


def one(job):
    key, pid, kind, lon, lat, y, reps, budgets, per_stops = job
    rng = np.random.default_rng(int(hashlib.sha1(pid.encode()).hexdigest()[:8], 16))
    N, T, rows = len(y), int(y.sum()), []
    for k in per_stops:
        stop = C.make_stops(lon, lat, k)
        M = stop.max() + 1
        size = np.bincount(stop)
        Y = np.bincount(stop, weights=y, minlength=M)
        for sname, sc in SCORES.items():
            for rep in range(reps * (FIRE_REPS if kind == "fires" else 1)):
                if sc is None:
                    score, remote = np.full(N, 0.1), None
                else:
                    flag = rng.random(N) < np.where(y, sc[0], sc[1])
                    score, remote = np.where(flag, sc[2], sc[3]), int(flag.sum())
                ss = np.bincount(stop, weights=score, minlength=M) / size
                strat = C.make_strata(ss)
                H = strat.max() + 1
                ns = np.bincount(strat, minlength=H)
                prior = np.array([ss[strat == h].mean() for h in range(H)])
                order = [rng.permutation(np.flatnonzero(strat == h)) for h in range(H)]
                for miss in (0.0, 0.1):
                    # a badly damaged home is twice as likely to be out of reach
                    lost = rng.random(N) < np.where(y, 2 * miss, miss) if miss else np.zeros(N, bool)
                    L = np.bincount(stop, weights=lost, minlength=M)
                    YS = np.bincount(stop, weights=y & ~lost, minlength=M)
                    for b in budgets:
                        for rounds in (1, 2):
                            m = C.allocate(ns, prior, b if rounds == 1 else b // 2)

                            def st(m):
                                return [{"homes": int(size[strat == h].sum()), "stops": int(ns[h]), "prior_rate": prior[h],
                                         "hit": YS[order[h][:m[h]]], "seen": (size - L)[order[h][:m[h]]],
                                         "lost": L[order[h][:m[h]]]} for h in range(H)]
                            if rounds == 2:
                                m = m + C.next_round(st(m), b - int(m.sum()))
                            e = C.estimate(st(m), draws=1500, seed=rep)
                            rows.append((key, pid, kind, N, T, k, sname, rep, miss, b, rounds, e["visited"] + e["unreached"],
                                         e["found"], e["estimate"], e["low"], e["high"], remote, None))
                    # as crews really work: waves, a look after each, stop when the range is tight enough
                    m, always = C.allocate(ns, prior, WAVES[0]), True
                    while True:
                        e = C.estimate(st(m), draws=1500, seed=rep)
                        always &= e["low"] <= T <= e["high"]
                        if e["high"] - e["low"] <= 2 * GOOD * max(e["estimate"], 1) or m.sum() >= min(ns.sum(), WAVES[2]):
                            break
                        m = m + C.next_round(st(m), WAVES[1])
                    rows.append((key, pid, kind, N, T, k, sname, rep, miss, int(m.sum()), 0, e["visited"] + e["unreached"],
                                 e["found"], e["estimate"], e["low"], e["high"], remote, always))
    return rows


COLS = ["key", "pid", "kind", "N", "T", "per_stop", "score", "rep", "miss", "stops", "rounds", "doors", "found",
        "estimate", "low", "high", "remote", "always"]


def report(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    fixed, waves = df[df.rounds > 0], df[df.rounds == 0]
    share = pd.cut(df["T"] / df.N, [-1, 0.01, 0.03, 0.1, 0.3, 1], labels=["under 1%", "1-3%", "3-10%", "10-30%", "over 30%"]).astype(str)
    w = table(waves, ["kind", "score", "per_stop", "miss"]).join(
        waves.groupby(["kind", "score", "per_stop", "miss"]).agg(stops=("stops", "median"), always=("always", "mean")).astype(float).round(3))
    return {"all": table(df, ["kind"]), "by design": table(fixed, ["kind", "score", "per_stop", "stops"]),
            "by share of homes damaged": table(df.assign(share=share), ["kind", "share"]),
            "by unreached and rounds": table(fixed, ["kind", "miss", "rounds"]), "waves": w}


def run(which: str, limit: int, reps: int, budgets, per_stops) -> pd.DataFrame:
    hold = which == "holdout"
    jobs = [(*p, reps, budgets, per_stops) for p in list(fires()) + list(counties(limit, hold)) if is_holdout(p[0]) == hold]
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 4) - 2)) as ex:
        return pd.DataFrame([r for rows in ex.map(one, jobs, chunksize=2) for r in rows], columns=COLS)


def table(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    d = df.assign(inside=(df.low <= df["T"]) & (df["T"] <= df.high), floor=df.low <= df["T"], ceil=df["T"] <= df.high)
    big = d[d["T"] >= 50]
    big = big.assign(half=(big.high - big.low) / 2 / big["T"], err=(big.estimate - big["T"]).abs() / big["T"],
                     floor_share=big.low / big["T"], found_share=big.found / big["T"],
                     remote_err=(big.remote - big["T"]).abs() / big["T"])
    a = d.groupby(by).agg(runs=("T", "size"), inside=("inside", "mean"), floor=("floor", "mean"), ceil=("ceil", "mean"),
                          doors=("doors", "median"))
    b = big.groupby(by).agg(half=("half", "median"), err=("err", "median"), floor_share=("floor_share", "median"),
                            found_share=("found_share", "median"), remote_err=("remote_err", "median"))
    return a.join(b).round(3)


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "dev"
    if CREEK and which == "holdout":
        sys.exit("the creek test is for development disasters only")
    if which == "holdout":
        path = os.path.join(OUT, "holdout.json")
        if os.path.exists(path):
            sys.exit(f"{path} exists: the held-out disasters were already scored")
        df = run("holdout", 400, 2, (100, 200, 400), (1, 4))
        os.makedirs(OUT, exist_ok=True)
        df.to_parquet(os.path.join(RAW, "..", "derived", "count_holdout.parquet"), index=False)
        res = {"populations": int(df.pid.nunique()), "disasters": int(df.key.nunique()), "runs": len(df),
               "tables": {k: json.loads(t.reset_index().to_json(orient="records")) for k, t in report(df).items()}}
        with open(path, "w") as fh:
            json.dump(res, fh, indent=1)
    else:
        df = run("dev", int(sys.argv[2]) if len(sys.argv) > 2 else 120, 1, (100, 200, 400), (1, 4))
        df.to_parquet("/tmp/count_dev.parquet" if len(sys.argv) < 4 else sys.argv[3], index=False)
    pd.set_option("display.width", 220)
    print(df.pid.nunique(), "populations,", df.key.nunique(), "disasters")
    for k, t in report(df).items():
        print(k, t.to_string(), "", sep="\n")
