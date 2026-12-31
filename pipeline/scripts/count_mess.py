"""How the count stands up to real field records.

    python scripts/count_mess.py [runs]

Real home locations from four development areas (never a held-out one), made-up
damage, and crews who record it in their own form: pins that miss the home,
codes left out, neighbours recorded too, wrong ratings, repeats, homes nobody
reached. Every run goes through the same code as the app: draw, load the
file, close, next wave. Writes docs/count/mess.txt."""
import csv
import io
import os
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
AREAS = ("swannanoa", "old_fort", "spruce_pine", "marion_df23")
FORM = {"no_damage": "Structure - Unaffected", "affected": "Structure - Affected", "minor": "Structure - Minor", "major": "Structure - Major",
        "destroyed": "Structure - Destroyed", "cannot_tell": "Structure - Unknown"}
ORDER = ["no_damage", "affected", "minor", "major", "destroyed"]
BASE = dict(pin=10.0, code=0.0, nearby=0.5, wrong=0.0, lean=0.5, lost=0.05, twice=0.05)
CASES = {
    "clean records, codes typed": dict(code=1.0, nearby=0.0, lost=0.0, twice=0.0),
    "pins 5 m off, no codes": dict(pin=5.0),
    "pins 10 m off, no codes": {},
    "pins 20 m off, no codes": dict(pin=20.0),
    "pins 35 m off, no codes": dict(pin=35.0),
    "pins 35 m off, codes on 8 in 10": dict(pin=35.0, code=0.8),
    "1 in 10 rated one level off": dict(code=1.0, wrong=0.1),
    "1 in 5 rated one level off": dict(code=1.0, wrong=0.2),
    "1 in 5 rated one level too high": dict(code=1.0, wrong=0.2, lean=1.0),
    "1 in 5 rated one level too low": dict(code=1.0, wrong=0.2, lean=0.0),
    "1 in 5 homes never reached": dict(code=1.0, lost=0.2),
}


def one(job):
    name, seed = job
    c = {**BASE, **CASES[name]}
    from terratriage.ops import survey

    rng = np.random.default_rng(seed)
    with tempfile.TemporaryDirectory() as d:
        os.environ["NCR_COUNT_DIR"] = d
        doc = survey.create("mess", {"kind": "area", "area": AREAS[seed % len(AREAS)]}, "t", True, seed=seed)
        cid, H = doc["id"], {h[0]: h for h in doc["homes"]}
        ans = {h: v[0] for h, v in survey._make_up(doc).items()}
        truth = sum(v in survey.SEVERE for v in ans.values())
        ids = list(H)
        k = np.cos(np.radians(H[ids[0]][2])) * 111320
        xy = np.array([[H[h][1] * k, H[h][2] * 110540] for h in ids])
        rows, wrong_home, taken, asked, visited = [], 0, 0, 0, set()
        who = {}

        def record(h, code):
            lv = ans[h]
            if rng.random() < c["wrong"]:
                i = ORDER.index(lv) + (1 if rng.random() < c["lean"] else -1)
                lv = ORDER[min(4, max(0, i))]
            x, y = xy[ids.index(h)] + rng.normal(0, c["pin"], 2)
            gid = f"{{{len(rows):08d}}}"
            rows.append([gid, FORM[lv], f"{code} seen from road" if code else "seen from road", y / 110540, x / k])
            who[len(rows) + 1] = h

        for _ in range(12):
            survey.open_wave(cid, "t", 3)
            todo = [h for s in survey.state(cid, homes=True)["visits"] for h in s["homes"] if h["id"] not in visited]
            for h in todo:
                visited.add(h["id"])
                if rng.random() < c["lost"]:
                    continue
                record(h["id"], h["code"] if rng.random() < c["code"] else "")
                if rng.random() < c["twice"]:
                    record(h["id"], h["code"] if rng.random() < c["code"] else "")
                if rng.random() < c["nearby"]:        # the crew also records a neighbour that was not drawn, bad ones first
                    j = np.argsort(((xy - xy[ids.index(h["id"])]) ** 2).sum(1))[1:7]
                    j = sorted((ids[i] for i in j), key=lambda x: ans[x] not in survey.SEVERE)
                    record(j[0], "")
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["GlobalID", "Structural Damage", "Damage Comments", "y", "x"])
            w.writerows(rows)
            got = survey.load_file(cid, "t", buf.getvalue(), True)
            survey.close_wave(cid, "t")
            if survey.state(cid)["advice"]["do"] != "wave":
                break
        waves, _, _ = survey._progress(survey._log(cid))
        r = survey.crewfile.sort_out(buf.getvalue(), survey.crewfile.Homes(doc["homes"], survey._codes(doc, waves)), doc["created_utc"])
        drawn = survey._codes(doc, waves)
        wrong_home = sum(who[t["row"]] not in drawn for t in r["take"])   # a home nobody drew, counted as a drawn one
        k_ = survey.state(cid)["looks"][-1]
        return name, truth, k_["low"], k_["high"], k_["estimate"], k_["visited"], wrong_home, len(r["take"]), got["ask"] and len(got["ask"]) or 0, got["records"], k_["unreached"]


def main():
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    jobs = [(n, s) for n in CASES for s in range(runs)]
    with ProcessPoolExecutor(max_workers=max(2, (os.cpu_count() or 4) - 2)) as ex:
        out = list(ex.map(one, jobs, chunksize=8))
    say = [f"{runs} runs per line. Real home locations in {', '.join(AREAS)}; made-up damage; half the drawn homes also bring in a",
           "record of a neighbour nobody drew, the badly damaged ones first. See scripts/count_mess.py.", "",
           f"{'':36s}{'range':>7s}{'at least':>10s}{'estimate':>10s}{'middle 90% of':>16s}{'next':>7s}{'left for':>10s}{'homes':>7s}",
           f"{'':36s}{'held':>7s}{'right':>10s}{'off by':>10s}{'the estimates':>16s}{'door':>7s}{'a person':>10s}{'rated':>7s}"]
    for n in CASES:
        a = np.array([o[1:] for o in out if o[0] == n], float)
        t, lo, hi, est, vis, wh, tk, ask, rec, _ = a.T
        q = np.quantile((est - t) / t, [.05, .95]) * 100
        say.append(f"{n:36s}{100 * np.mean((lo <= t) & (t <= hi)):6.1f}%{100 * np.mean(lo <= t):9.1f}%{100 * np.median((est - t) / t):+9.1f}%"
                   f"{q[0]:+8.0f} to {q[1]:+3.0f}%{100 * wh.sum() / max(1, tk.sum()):6.1f}%{100 * ask.sum() / rec.sum():9.1f}%{np.median(vis):7.0f}")
    print("\n".join(say))
    if runs >= 200:
        with open(os.path.join(HERE, "..", "..", "docs", "count", "mess.txt"), "w") as fh:
            fh.write("\n".join(say) + "\n")


if __name__ == "__main__":
    main()
