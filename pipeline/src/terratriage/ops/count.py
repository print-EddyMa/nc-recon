"""The count: how many homes are destroyed or badly damaged, and how sure we are.

A county has to put a number in front of the state within days. Today that
number comes from whichever homes crews happened to reach, so nobody can say
how far off it is. Here the homes to visit are drawn by chance, more often
where damage is likely, and the visits decide the number. Imagery or a flood
map only decides where to look: if it is wrong the range gets wider, not wrong.

Words used here
  home     one residential building in the frame (the list drawn from)
  stop     up to `per_stop` neighbouring homes visited together
  stratum  stops with a similar chance of damage ("likely", "possible", "unlikely")

Method (docs/count/METHOD.md has the references and the backtest)
  1. Homes are grouped into stops, stops into strata by their prior score.
  2. A seeded shuffle orders the stops of every stratum. Crews work down the
     list; the first m visited stops are a simple random sample of the stratum.
  3. Severe homes found are counted. For homes not visited, each stratum's rate
     comes from its visited stops, with Clopper-Pearson (exact) limits on an
     effective sample size, as the US National Center for Health Statistics
     does for proportions (Korn and Graubard). Strata are combined by drawing
     from those limits, not by adding up worst cases.
  4. A home nobody could reach counts as undamaged in the low end of the range
     and as severe in the high end. It is never dropped and never swapped.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Iterable, Sequence

import numpy as np

VERSION = "count-1"
LEVEL = 0.90              # what is stated: the range holds the truth 9 times in 10, "at least" 19 in 20
WORK_LEVEL = 0.95         # what is computed: stricter, because crews look after every wave and stop when
                          # the number is good, which would otherwise make both statements too bold
MIN_STOPS = 12            # never fewer in a stratum that has them
RATE_FLOOR, RATE_CEIL = 0.02, 0.98   # a prior never says "impossible" or "certain"
DRAWS = 4000
MIN_HITS_FOR_DEFF = 5     # below this many stops with a hit, assume the worst clustering
NAMES = {1: ("all",), 2: ("likely", "unlikely"), 3: ("likely", "possible", "unlikely")}


# --------------------------------------------------------------------------- #
# design
# --------------------------------------------------------------------------- #
def make_stops(lon: Sequence[float], lat: Sequence[float], per_stop: int) -> np.ndarray:
    """Stop number of every home: compact groups of up to `per_stop` neighbours.

    Splits the homes in half along the longer side until a group is small
    enough, so the same homes always give the same stops."""
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    out = np.empty(len(lon), dtype=int)
    if per_stop <= 1:
        out[:] = np.arange(len(lon))
        return out
    x = lon * math.cos(math.radians(float(lat.mean()) if len(lat) else 0.0))
    todo, n = [np.arange(len(lon))], 0
    while todo:
        g = todo.pop()
        if len(g) <= per_stop:
            if len(g):
                out[g] = n
                n += 1
            continue
        along = x if np.ptp(x[g]) >= np.ptp(lat[g]) else lat
        g = g[np.argsort(along[g], kind="stable")]
        cut = per_stop * math.ceil(len(g) / per_stop / 2)     # whole stops on the left
        todo += [g[cut:], g[:cut]]
    return out


def make_strata(stop_score: np.ndarray, k: int = 3) -> np.ndarray:
    """Stratum of every stop, 0 = most likely damaged. Dalenius-Hodges cuts on
    the standard deviation a stop is expected to have; ties stay together."""
    p = np.clip(np.asarray(stop_score, float), 0.0, 1.0)
    vals, inv, cnt = np.unique(-p, return_inverse=True, return_counts=True)
    if len(vals) == 1 or k == 1:
        return np.zeros(len(p), dtype=int)
    sd = np.sqrt(np.clip(-vals, RATE_FLOOR, 0.5) * (1 - np.clip(-vals, RATE_FLOOR, 0.5)))
    c = np.cumsum(sd * cnt)
    lab = np.minimum((c - sd * cnt / 2) / c[-1] * k, k - 1e-9).astype(int)
    _, lab = np.unique(lab, return_inverse=True)
    return lab[inv]


def allocate(n_stops: np.ndarray, rate: np.ndarray, budget: int) -> np.ndarray:
    """Stops to visit per stratum (Neyman), with a minimum in every stratum."""
    M = np.asarray(n_stops, int)
    budget = int(min(budget, M.sum()))
    p = np.clip(np.asarray(rate, float), RATE_FLOOR, RATE_CEIL)
    m = np.minimum(M, MIN_STOPS)
    if m.sum() > budget:                       # tiny budget: spread it evenly
        m = np.minimum(M, max(1, budget // len(M)))
    w = M * np.sqrt(p * (1 - p))
    while m.sum() < budget:
        gap = np.where(m < M, w / np.maximum(m, 1e-9), -1.0)
        # hand out in small steps so the shares settle without rounding error
        i = int(np.argmax(gap))
        m[i] += min(max(1, (budget - int(m.sum())) // 50), M[i] - m[i])
    return m


def plan(ids: Sequence[Any], lon: Sequence[float], lat: Sequence[float], score: Sequence[float],
         *, stops: int, per_stop: int = 1, seed: int = 0) -> dict[str, Any]:
    """Draw a visit list. `score` is each home's prior chance of being Major or
    Destroyed (0 to 1); a constant score gives a plain random sample."""
    ids = list(ids)
    if not ids:
        raise ValueError("no homes to draw from")
    if len(set(ids)) != len(ids):
        raise ValueError("a home is listed twice")
    score = np.clip(np.nan_to_num(np.asarray(score, float)), 0.0, 1.0)
    stop = make_stops(lon, lat, per_stop)
    M = int(stop.max()) + 1
    size = np.bincount(stop, minlength=M)
    sscore = np.bincount(stop, weights=score, minlength=M) / size
    strat = make_strata(sscore)
    H = int(strat.max()) + 1
    rng = np.random.default_rng(seed)
    members: list[list[int]] = [[] for _ in range(M)]
    for i, s in enumerate(stop):
        members[s].append(i)
    n_stops = np.bincount(strat, minlength=H)
    rate = np.array([sscore[strat == h].mean() for h in range(H)])
    m = allocate(n_stops, rate, stops)
    strata = []
    for h in range(H):
        order = rng.permutation(np.flatnonzero(strat == h))
        strata.append({"name": NAMES[H][h], "homes": int(size[strat == h].sum()), "stops": int(n_stops[h]),
                       "prior_rate": round(float(rate[h]), 4), "first_round": int(m[h]),
                       "order": [[ids[i] for i in members[s]] for s in order]})
    out = {"version": VERSION, "seed": int(seed), "per_stop": int(per_stop), "homes": len(ids), "strata": strata}
    out["fingerprint"] = fingerprint(out)
    return out


def fingerprint(p: dict[str, Any]) -> str:
    """Hash of the drawn order. Written to the log before the first visit, it
    proves the list was not changed after the results came in."""
    body = [[s["name"], s["order"]] for s in p["strata"]]
    return hashlib.sha256(json.dumps([p["version"], p["seed"], body], separators=(",", ":")).encode()).hexdigest()


# --------------------------------------------------------------------------- #
# estimate
# --------------------------------------------------------------------------- #
def _n_eff(hit: np.ndarray, seen: np.ndarray) -> float:
    """Effective number of homes behind a stratum's rate, given clustering.
    Never more than the homes seen, never less than the stops visited."""
    n, m = float(seen.sum()), len(seen)
    if m < 2 or n <= m:
        return n
    p = hit.sum() / n
    if (hit > 0).sum() < MIN_HITS_FOR_DEFF or p >= 1:
        return float(m)
    resid = hit - p * seen
    var = m / (m - 1) * float((resid ** 2).sum()) / n ** 2
    srs = p * (1 - p) / n
    return float(np.clip(n * srs / var if var > 0 else n, m, n))


def estimate(strata: Iterable[dict[str, Any]], *, level: float = WORK_LEVEL, seed: int = 0,
             draws: int = DRAWS) -> dict[str, Any]:
    """Total number of homes with the property counted (e.g. Major or Destroyed).

    Each stratum: {"homes": N, "hit": [...], "seen": [...], "lost": [...]} with
    one entry per visited stop: homes with the damage, homes whose level was
    seen, homes nobody could reach."""
    rng = np.random.default_rng(seed)
    a = (1 - level) / 2
    lo, hi, best = np.zeros(draws), np.zeros(draws), 0.0
    found = visited = lost_all = 0
    ok = True
    for s in strata:
        N = int(s["homes"])
        hit, seen, lost = (np.asarray(s[k], float) for k in ("hit", "seen", "lost"))
        n, x, u = float(seen.sum()), float(hit.sum()), float(lost.sum())
        found, visited, lost_all = found + int(x), visited + int(n), lost_all + int(u)
        rest = int(N - n - u)
        if n + u == 0:
            if N:
                ok = False                        # nothing is known about this stratum
                hi += N
            continue
        best += x + (rest + u) * (x / n if n else 0.0)
        # low end: homes nobody reached are undamaged; high end: they are severe
        for arr, xs, tail in ((lo, hit, 0), (hi, hit + lost, 1)):
            tot = seen + lost
            nn, xx = float(tot.sum()), float(xs.sum())
            ne = _n_eff(xs, tot)
            xe = xx * ne / nn
            if tail == 0:
                t = np.zeros(draws) if xx == 0 else rng.beta(xe, ne - xe + 1, draws)
            else:
                t = np.ones(draws) if xx >= nn else rng.beta(xe + 1, ne - xe, draws)
            arr += xx + (rng.binomial(rest, t) if rest > 0 else 0)
    low, high = float(np.quantile(lo, a)), float(np.quantile(hi, 1 - a))
    low, high = max(found, math.floor(low)), math.ceil(high)
    return {"found": found, "visited": visited, "unreached": lost_all, "estimate": int(round(min(max(best, low), high))),
            "low": int(low), "high": int(high), "stated": LEVEL, "complete": ok}


def next_round(strata: Sequence[dict[str, Any]], more: int) -> np.ndarray:
    """How many more stops to visit in each stratum, given what was found.

    Each stratum: {"stops": M, "prior_rate": p, "hit": [...], "seen": [...]}.
    The observed rate is pulled toward the prior by two stops' worth of homes,
    so one lucky or unlucky street does not swing the plan."""
    M = np.array([s["stops"] for s in strata], int)
    done = np.array([len(s["seen"]) for s in strata], int)
    rate = []
    for s in strata:
        n, x = float(np.sum(s["seen"])), float(np.sum(s["hit"]))
        k = 2 * max(1.0, n / max(1, len(s["seen"])))
        rate.append((x + k * float(np.clip(s["prior_rate"], RATE_FLOOR, RATE_CEIL))) / (n + k))
    more = int(min(more, (M - done).sum()))
    m, p = done.copy(), np.clip(np.array(rate), RATE_FLOOR, RATE_CEIL)
    w = M * np.sqrt(p * (1 - p))
    m = np.maximum(m, np.minimum(M, MIN_STOPS)) if np.maximum(m, np.minimum(M, MIN_STOPS)).sum() <= done.sum() + more else m
    while m.sum() < done.sum() + more:
        gap = np.where(m < M, w / np.maximum(m, 1e-9), -1.0)
        i = int(np.argmax(gap))
        m[i] += min(max(1, int(done.sum() + more - m.sum()) // 50), M[i] - m[i])
    return m - done
