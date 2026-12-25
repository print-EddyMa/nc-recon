"""Damage counts: draw the homes, send crews in waves, state the number.

One directory per count under `NCR_COUNT_DIR` (default data/count):
  plan.json    the list of homes, their prior scores, the seed and the drawn order
  log.jsonl    append only: waves opened and closed, every visit, the finish

Everything shown is worked out again from those two files, so the number can be
checked by anyone who has them:  python -m terratriage.ops.survey verify <export.zip>

Rules (docs/count/METHOD.md):
* The order is drawn and hashed before the first visit.
* The number moves only when a whole wave is closed. A home not visited by then
  counts as not reached. Using just the finished stops would favour easy ones.
* A result that arrives late (a phone with no signal) is still taken, for any
  home in a wave that was opened. The latest call on a home wins.
* "Can't tell" counts as not reached.
* A count made without a key is marked as practice, is found only by its link,
  and never enters a FEMA packet.
"""
from __future__ import annotations

import csv
import html
import io
import json
import math
import os
import re
import secrets
import sys
import threading
import zipfile
from typing import Any

from . import DATA_DIR, DISCLAIMER, OPS_OUT, count
from .analyze.classes import FEMA, FEMA_LABEL
from .provenance import utc_now

PER_STOP = 4
MAX_STOPS = 400            # as backtested: past this, more doors barely help
GOOD = 0.30                # the range is within 30% of the estimate
RARE = 0.03                # below this share of the list, the range stays wide
MIN_HOMES, MAX_HOMES = 100, 40_000   # under 100, a count ends up visiting nearly all (docs/count/small.txt)
SHORT = 300                         # under this, expect to visit most of them
UNREACHED = "unreached"
OUTCOMES = (*FEMA, "cannot_tell", UNREACHED)
SEVERE = ("major", "destroyed")
_ID = re.compile(r"^[0-9a-f]{32}$")
_lock = threading.RLock()


def store_dir() -> str:
    return os.environ.get("NCR_COUNT_DIR") or os.path.join(DATA_DIR, "count")


def _dir(cid: str) -> str:
    if not _ID.match(cid or ""):
        raise KeyError(cid)
    return os.path.join(store_dir(), cid)


def wave_sizes(stops: int) -> tuple[int, int]:
    """Stops in the first wave and in each later one. 40 and 20 were
    backtested; a list too short for that uses a quarter and an eighth
    (tested in scripts/count_small.py)."""
    if stops >= 75:
        return 40, 20
    return max(4, math.ceil(stops / 4)), max(2, math.ceil(stops / 8))


# --------------------------------------------------------------------------- #
# the list of homes
# --------------------------------------------------------------------------- #
def homes_from_area(area: str) -> tuple[list[list[Any]], str]:
    p = os.path.join(OPS_OUT, f"{area}.geojson")
    if not re.match(r"^[a-z0-9_]{1,40}$", area or "") or not os.path.exists(p):
        raise ValueError("that place has not been assessed")
    with open(p, encoding="utf-8") as fh:
        fc = json.load(fh)
    if (fc["properties"].get("aoi") or {}).get("role") == "TEST":
        raise ValueError("this place is kept aside to test the imagery readings; choose another")
    try:                                              # a crew at the door needs the address
        with open(os.path.join(OPS_OUT, f"{area}.responder.json"), encoding="utf-8") as fh:
            addr = {k: v.get("address") or "" for k, v in json.load(fh)["structures"].items()}
    except (OSError, ValueError, KeyError):
        addr = {}
    out = []
    for f in fc["features"]:
        q = f["properties"]
        fl = q.get("flags") or {}
        home = fl["residential"] if "residential" in fl else str(q.get("occupancy") or "").startswith(("RES1", "RES2", "RES3"))
        if home and not fl.get("outbuilding") and q.get("centroid"):
            pr = q.get("damage_probs") or {}
            out.append([q["ncr_id"], q["centroid"][0], q["centroid"][1], addr.get(q["ncr_id"]) or q.get("occupancy") or "",
                        round(float(pr.get("major") or 0) + float(pr.get("destroyed") or 0), 3)])
    return out, "Homes in the assessed area, from USA Structures and the USACE National Structure Inventory"


def homes_near(lon: float, lat: float, miles: float) -> tuple[list[list[Any]], str]:
    from . import field

    r = miles * 1609.344
    idx = field._build_index()
    dx = int(r / (111320 * max(0.2, math.cos(math.radians(lat)))) // field.CELL) + 1
    dy = int(r / 110540 // field.CELL) + 1
    cx, cy = int(lon // field.CELL), int(lat // field.CELL)
    out = {}
    for i in range(cx - dx, cx + dx + 1):
        for j in range(cy - dy, cy + dy + 1):
            for b in idx["cells"].get((i, j), ()):
                if b["kind"] == "baseline" and str(b.get("occupancy") or "").startswith(("RES1", "RES2", "RES3")) \
                        and field._m(lon, lat, b["lon"], b["lat"]) <= r:
                    zone = str(b.get("zone") or "").upper().startswith(("A", "V"))
                    out[f"fd:{b['fd_id']}"] = [f"fd:{b['fd_id']}", b["lon"], b["lat"], b["occupancy"], 0.3 if zone else 0.05]
    return [out[k] for k in sorted(out)], "Homes in the USACE National Structure Inventory; FEMA flood zones visited more often"


_COL = {"lat": ("lat", "latitude", "y"), "lon": ("lon", "lng", "long", "longitude", "x"),
        "id": ("id", "objectid", "globalid", "report_id"), "level": ("level", "damage", "damage_level", "dmg_level"),
        "label": ("address", "label", "name", "location")}


def homes_from_csv(text: str) -> tuple[list[list[Any]], str]:
    from .geodesy import in_us

    rd = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    cols = {(c or "").strip().lower(): c for c in rd.fieldnames or []}
    col = {k: next((cols[n] for n in names if n in cols), None) for k, names in _COL.items()}
    if not col["lat"] or not col["lon"]:
        raise ValueError("the list needs a latitude and a longitude column")
    out, seen, bad, twice = [], set(), 0, 0
    for i, row in enumerate(rd, start=1):
        try:
            lat, lon = float(row[col["lat"]]), float(row[col["lon"]])
        except (TypeError, ValueError):
            bad += 1
            continue
        if not (math.isfinite(lat) and math.isfinite(lon) and in_us(lon, lat)):
            bad += 1
            continue
        key = (round(lat, 5), round(lon, 5))        # one home reported twice is one home
        if key in seen:
            twice += 1
            continue
        seen.add(key)
        lv = str(row.get(col["level"]) or "").strip().lower() if col["level"] else ""
        label = re.sub(r"\s+", " ", str(row.get(col["label"]) or "")).strip()[:80] if col["label"] else ""
        out.append([f"r{i}", round(lon, 6), round(lat, 6), label, 0.5 if lv in ("major", "destroyed") else 0.15])
        if len(out) > MAX_HOMES:
            break
    note = "The uploaded list of reported homes"
    if twice:
        note += f"; {twice} repeats of the same point removed"
    if bad:
        note += f"; {bad} rows without a usable location left out"
    return out, note


def gather(src: dict[str, Any]) -> tuple[list[list[Any]], str]:
    kind = src.get("kind")
    if kind == "area":
        homes, note = homes_from_area(str(src.get("area") or ""))
    elif kind == "place":
        homes, note = homes_near(float(src["lon"]), float(src["lat"]), float(src["miles"]))
        if not homes:
            raise ValueError("no homes are loaded here; load the county's buildings under County records first")
    elif kind == "list":
        homes, note = homes_from_csv(str(src.get("csv") or ""))
    else:
        raise ValueError("choose an assessed area, a place or a list")
    if len(homes) < MIN_HOMES:
        raise ValueError(f"only {len(homes)} homes: visit them all, sampling saves nothing under {MIN_HOMES}")
    if len(homes) > MAX_HOMES:
        raise ValueError(f"more than {MAX_HOMES:,} homes: draw closer around the damage")
    return homes, note


def preview(src: dict[str, Any]) -> dict[str, Any]:
    homes, note = gather(src)
    stops = math.ceil(len(homes) / PER_STOP)
    first, more = wave_sizes(stops)
    return {"homes": len(homes), "note": note, "first_wave_stops": first, "first_wave_homes": min(len(homes), first * PER_STOP),
            "later_wave_stops": more, "short": len(homes) < SHORT}


# --------------------------------------------------------------------------- #
# store
# --------------------------------------------------------------------------- #
def create(name: str, src: dict[str, Any], by: str, official: bool, seed: int | None = None,
           example: tuple[list[list[Any]], str, int] | None = None) -> dict[str, Any]:
    """`example`: homes, a note and the true number, for a replay of a past disaster."""
    homes, note = example[:2] if example else gather(src)
    seed = secrets.randbits(32) if seed is None else seed
    pl = count.plan([h[0] for h in homes], [h[1] for h in homes], [h[2] for h in homes], [h[4] for h in homes],
                    stops=wave_sizes(math.ceil(len(homes) / PER_STOP))[0], per_stop=PER_STOP, seed=seed)
    cid = secrets.token_hex(16)
    doc = {"id": cid, "name": re.sub(r"\s+", " ", name).strip()[:80], "created_utc": utc_now(), "by": by, "official": official, "example": bool(example),
           "truth": example[2] if example else None,
           "source": {k: v for k, v in src.items() if k != "csv"} | {"note": note}, "homes": homes, "plan": pl}
    with _lock:
        d = _dir(cid)
        os.makedirs(d)
        with open(os.path.join(d, "plan.json"), "w", encoding="utf-8") as fh:
            json.dump(doc, fh, separators=(",", ":"))
        _append(cid, {"e": "drawn", "fingerprint": pl["fingerprint"], "by": by})
    return doc


def load(cid: str) -> dict[str, Any]:
    p = os.path.join(_dir(cid), "plan.json")
    if not os.path.exists(p):
        raise KeyError(cid)
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def _append(cid: str, row: dict[str, Any]) -> None:
    with open(os.path.join(_dir(cid), "log.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({**row, "utc": utc_now()}, separators=(",", ":")) + "\n")


def _log(cid: str) -> list[dict[str, Any]]:
    try:
        with open(os.path.join(_dir(cid), "log.jsonl"), encoding="utf-8") as fh:
            return [json.loads(x) for x in fh if x.strip()]
    except FileNotFoundError:
        return []


def _progress(log: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], bool]:
    """(waves, latest call per home, finished)."""
    waves, calls, seen, done = [], {}, set(), False
    for r in log:
        if r["e"] == "wave":
            waves.append({"n": r["n"], "stops": r["stops"], "crews": r["crews"], "opened_utc": r["utc"], "closed_utc": None})
        elif r["e"] == "close":
            waves[-1]["closed_utc"] = r["utc"]
        elif r["e"] == "finish":
            done = True
        elif r["e"] == "visit" and r["id"] not in seen:
            seen.add(r["id"])
            old = calls.get(r["home"])
            if old is None or (r["at"], r["utc"]) >= (old["at"], old["utc"]):
                calls[r["home"]] = r
    return waves, calls, done


def _strata(doc: dict[str, Any], stops: list[int], calls: dict[str, dict[str, Any]], levels: tuple[str, ...]) -> list[dict[str, Any]]:
    out = []
    for s, m in zip(doc["plan"]["strata"], stops):
        hit, seen, lost = [], [], []
        for g in s["order"][:m]:
            lv = [calls[h]["level"] if h in calls else UNREACHED for h in g]
            known = [v for v in lv if v in FEMA]
            hit.append(sum(v in levels for v in known))
            seen.append(len(known))
            lost.append(len(lv) - len(known))
        out.append({"homes": s["homes"], "stops": s["stops"], "prior_rate": s["prior_rate"], "hit": hit, "seen": seen, "lost": lost})
    return out


def _look(doc: dict[str, Any], wave: dict[str, Any], calls: dict[str, dict[str, Any]]) -> dict[str, Any]:
    e = count.estimate(_strata(doc, wave["stops"], calls, SEVERE))
    return {"wave": wave["n"], "stops": sum(wave["stops"]), "closed_utc": wave["closed_utc"],
            **{k: e[k] for k in ("found", "visited", "unreached", "estimate", "low", "high", "complete")}}


def _asof(doc: dict[str, Any], log: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The number as it stands now, and how much was known. Results that arrive
    after a wave closes move it, so every printout says what it was made from."""
    waves, calls, _ = _progress(log)
    closed = [w for w in waves if w["closed_utc"]]
    if not closed:
        return None
    got = [r["utc"] for r in log if r["e"] == "visit"]
    return {**_look(doc, closed[-1], calls), "results": len(got), "last_result_utc": max(got)}


def _advice(doc: dict[str, Any], wave: dict[str, Any], calls: dict[str, dict[str, Any]], look: dict[str, Any]) -> dict[str, Any]:
    """What to do next, and why."""
    every = sum(s["stops"] for s in doc["plan"]["strata"])
    half = (look["high"] - look["low"]) / 2
    if look["complete"] and half <= GOOD * max(look["estimate"], 1):
        return {"do": "finish"}
    if look["unreached"]:
        st = _strata(doc, wave["stops"], calls, SEVERE)
        for s in st:                                  # if those homes turned out like the ones seen
            for i, n in enumerate(s["lost"]):
                s["seen"][i], s["hit"][i], s["lost"][i] = s["seen"][i] + n, s["hit"][i] + n * (
                    sum(s["hit"]) / max(1, sum(s["seen"]))), 0
        e = count.estimate(st)
        if (e["high"] - e["low"]) / 2 <= 0.75 * half:
            return {"do": "reach", "homes": look["unreached"], "low": e["low"], "high": e["high"]}
    if look["stops"] >= min(every, MAX_STOPS):
        return {"do": "finish", "limit": True}
    return {"do": "wave", "stops": int(min(wave_sizes(every)[1], every - look["stops"]))}


def state(cid: str, homes: bool = False) -> dict[str, Any]:
    doc = load(cid)
    log = _log(cid)
    waves, calls, done = _progress(log)
    closed = [w for w in waves if w["closed_utc"]]
    looks = [_look(doc, w, calls) for w in closed]
    pl = doc["plan"]
    out = {"id": cid, "name": doc["name"], "official": doc["official"], "example": doc["example"], "truth": doc["truth"],
           "created_utc": doc["created_utc"], "source": doc["source"],
           "homes": pl["homes"], "stops": sum(s["stops"] for s in pl["strata"]), "fingerprint": pl["fingerprint"], "seed": pl["seed"],
           "finished": done, "waves": waves, "looks": looks, "open": bool(waves and not waves[-1]["closed_utc"]),
           "short": pl["homes"] < SHORT, "asof": _asof(doc, log),
           "stated": count.LEVEL, "advice": None, "levels": None,
           "rare": bool(looks and looks[-1]["estimate"] < RARE * pl["homes"])}
    if closed:
        last = closed[-1]
        if not out["open"] and not done:
            out["advice"] = _advice(doc, last, calls, looks[-1])
        out["levels"] = {}
        for lv in FEMA[1:]:
            e = count.estimate(_strata(doc, last["stops"], calls, (lv,)))
            out["levels"][lv] = {k: e[k] for k in ("found", "estimate", "low", "high")}
        st = _strata(doc, last["stops"], calls, SEVERE)
        out["strata"] = [{"name": s["name"], "homes": s["homes"], "visited": sum(x["seen"]), "found": sum(x["hit"])}
                         for s, x in zip(pl["strata"], st)]
    if homes:
        out["visits"] = _visits(doc, waves, calls)
    return out


def points(cid: str) -> list[list[float]]:
    """Every home on the list, for the map."""
    return [[round(h[1], 5), round(h[2], 5)] for h in load(cid)["homes"]]


def _visits(doc: dict[str, Any], waves: list[dict[str, Any]], calls: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Every stop in every opened wave, in driving order, with its homes and outcomes."""
    where = {h[0]: h for h in doc["homes"]}
    out, before = [], [0] * len(doc["plan"]["strata"])
    for w in waves:
        stops = []
        for s, a, b in zip(doc["plan"]["strata"], before, w["stops"]):
            stops += [(i, g) for i, g in enumerate(s["order"][a:b], start=a)]
        mid = [(sum(where[h][1] for h in g) / len(g), sum(where[h][2] for h in g) / len(g)) for _, g in stops]
        for k, i in enumerate(_route(mid)):
            out.append({"wave": w["n"], "stop": k + 1, "crew": 1 + k * w["crews"] // len(stops),
                        "homes": [{"id": h, "lon": where[h][1], "lat": where[h][2], "what": where[h][3],
                                   "outcome": calls[h]["level"] if h in calls else None,
                                   "at": calls[h]["at"] if h in calls else None, "photo": bool(h in calls and calls[h].get("photo"))}
                                  for h in stops[i][1]]})
        before = w["stops"]
    return out


def _route(pts: list[tuple[float, float]]) -> list[int]:
    """A short drive through the stops: nearest next, from the south-west."""
    if not pts:
        return []
    left = set(range(len(pts)))
    k = math.cos(math.radians(pts[0][1]))
    cur = min(left, key=lambda i: pts[i][0] * k + pts[i][1])
    order = []
    while True:
        order.append(cur)
        left.discard(cur)
        if not left:
            return order
        x, y = pts[cur]
        cur = min(left, key=lambda i: ((pts[i][0] - x) * k) ** 2 + (pts[i][1] - y) ** 2)


def open_wave(cid: str, by: str, crews: int = 1) -> None:
    with _lock:
        doc = load(cid)
        waves, calls, done = _progress(_log(cid))
        if done:
            raise ValueError("this count is finished")
        if waves and not waves[-1]["closed_utc"]:
            raise ValueError("close the wave that is out first")
        S = doc["plan"]["strata"]
        if not waves:
            stops = [s["first_round"] for s in S]
        else:
            have = waves[-1]["stops"]
            if sum(have) >= sum(s["stops"] for s in S):
                raise ValueError("every home has been assigned")
            if sum(have) >= MAX_STOPS:
                raise ValueError(f"{MAX_STOPS} stops is the most this method was tested with")
            add = count.next_round(_strata(doc, have, calls, SEVERE), wave_sizes(sum(s["stops"] for s in S))[1])
            stops = [a + int(b) for a, b in zip(have, add)]
        _append(cid, {"e": "wave", "n": len(waves) + 1, "stops": stops, "crews": max(1, min(int(crews), 20)), "by": by})


def add_visits(cid: str, rows: list[dict[str, Any]], by: str) -> int:
    with _lock:
        doc = load(cid)
        log = _log(cid)
        waves, _, done = _progress(log)
        if done:
            raise ValueError("this count is finished")
        have = {r["id"] for r in log if r["e"] == "visit"}
        out = {h for s, m in zip(doc["plan"]["strata"], waves[-1]["stops"] if waves else []) for g in s["order"][:m] for h in g}
        for r in rows:
            if r["home"] not in out:
                raise ValueError("that home is not on the visit list")
            if r["level"] not in OUTCOMES:
                raise ValueError("unknown outcome")
        now, n = utc_now(), 0
        for r in rows:
            if r["id"] in have:                       # a phone sent it twice
                continue
            have.add(r["id"])
            at = min(r["at"][:19] + "Z", now)          # a phone clock that runs ahead must not win for ever
            _append(cid, {"e": "visit", "id": r["id"], "home": r["home"], "level": r["level"], "at": at,
                          "photo": r.get("photo"), "by": by})
            n += 1
    return n


def close_wave(cid: str, by: str) -> None:
    with _lock:
        doc = load(cid)
        waves, calls, _ = _progress(_log(cid))
        if not waves or waves[-1]["closed_utc"]:
            raise ValueError("no wave is out")
        look = _look(doc, waves[-1], calls)
        if not look["visited"]:
            raise ValueError("no homes visited yet")
        look.pop("closed_utc")
        _append(cid, {"e": "close", "n": waves[-1]["n"], "stated": look, "by": by})


def finish(cid: str, by: str) -> None:
    with _lock:
        doc = load(cid)
        waves, calls, done = _progress(_log(cid))
        if not waves or not waves[-1]["closed_utc"]:
            raise ValueError("close the wave that is out first")
        if not done:
            look = _look(doc, waves[-1], calls)      # with anything phones sent after the last wave closed
            look.pop("closed_utc")
            _append(cid, {"e": "finish", "stated": look, "by": by})


def listing() -> list[dict[str, Any]]:
    """County counts, newest first, and any replay. Practice counts are left out."""
    d = store_dir()
    out = []
    for cid in os.listdir(d) if os.path.isdir(d) else []:
        try:
            doc = load(cid)
            if not (doc["official"] or doc["example"]):
                continue
            waves, calls, done = _progress(_log(cid))
            closed = [w for w in waves if w["closed_utc"]]
            out.append({"id": cid, "name": doc["name"], "created_utc": doc["created_utc"], "homes": doc["plan"]["homes"],
                        "area": doc["source"].get("area"), "example": doc["example"], "finished": done, "open": bool(waves and not waves[-1]["closed_utc"]),
                        "look": _look(doc, closed[-1], calls) if closed else None})
        except (KeyError, ValueError, OSError):
            continue
    return sorted(out, key=lambda r: r["created_utc"], reverse=True)


# --------------------------------------------------------------------------- #
# what leaves the app
# --------------------------------------------------------------------------- #
def visits_csv(cid: str) -> str:
    doc = load(cid)
    waves, calls, _ = _progress(_log(cid))
    group = {h: s["name"] for s in doc["plan"]["strata"] for g in s["order"] for h in g}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["wave", "stop", "home", "longitude", "latitude", "description", "group", "outcome", "visited_at", "recorded_by", "photo_report"])
    for s in _visits(doc, waves, calls):
        for h in s["homes"]:
            c = calls.get(h["id"]) or {}
            what = h["what"] if not str(h["what"]).startswith(("=", "+", "-", "@")) else "'" + h["what"]
            w.writerow([s["wave"], s["stop"], h["id"], h["lon"], h["lat"], what, group[h["id"]],
                        _outcome(h["outcome"]), c.get("at", ""), c.get("by", ""), c.get("photo") or ""])
    return buf.getvalue()


def _outcome(v: str | None) -> str:
    return {None: "Not visited", UNREACHED: "Not reached", "cannot_tell": "Can't tell"}.get(v) or FEMA_LABEL[v]


def sheet_html(cid: str) -> str:
    """One printable page: the number, what it covers, how it was reached."""
    from . import field

    st = state(cid)
    if not st["looks"]:
        raise ValueError("close a wave first")
    e = lambda v: html.escape(str(v), quote=True)  # noqa: E731
    k = st["looks"][-1]
    n = lambda v: f"{v:,}"  # noqa: E731
    calls = _progress(_log(cid))[1].values()
    severe = [c for c in calls if c["level"] in SEVERE]
    photos = sum(bool(c.get("photo") and field.photo_path(c["photo"])) for c in severe)
    lv = "".join(f"<tr><td>{e(FEMA_LABEL[c])}</td><td>{n(v['found'])}</td><td>{n(v['estimate'])}</td><td>{n(v['low'])} to {n(v['high'])}</td></tr>"
                 for c, v in reversed(list(st["levels"].items())))
    wv = "".join(f"<tr><td>{x['wave']}</td><td>{n(x['visited'])}</td><td>{n(x['unreached'])}</td><td>{n(x['found'])}</td>"
                 f"<td>{n(x['low'])} to {n(x['high'])}</td></tr>" for x in st["looks"])
    unre = (f"<p>{n(k['unreached'])} assigned homes could not be reached or rated. The low end treats them as undamaged and the "
            "high end as badly damaged.</p>" if k["unreached"] else "<p>Every assigned home was reached.</p>")
    prac = ('<p class="warn"><b>Replay.</b> A past disaster, counted again from calls made at the time. Not a county record. '
            f'The true number was {st["truth"]}.</p>'
            if st["example"] else '<p class="warn"><b>Practice.</b> Made without a county key. Not a county record.</p>'
            if not st["official"] else "")
    draft = "" if st["finished"] else '<p class="warn"><b>In progress.</b> More visits may follow.</p>'
    tested = ("Lists this short were checked on parts of past disasters used to build the method. The range held the true number at least "
              "9 times in 10." if st["short"] else
              "Tested against FEMA's own home inspections and state damage surveys in 153 past disasters the method had not seen, a range "
              'made this way held the true number at least 9 times in 10, and the "at least" figure was right at least 19 times in 20.')
    asof = f"As of {st['asof']['last_result_utc'][:16].replace('T', ' ')} UTC, from {n(st['asof']['results'])} results received."
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Damage count: {e(st['name'])}</title>
<style>
body{{font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:#1b1814;max-width:46rem;margin:2rem auto;padding:0 1.2rem}}
h1{{font-size:1.15rem;margin:0}} h2{{font-size:1.05rem;margin:1.6rem 0 .4rem}} .big{{font-size:2rem;line-height:1.2;font-weight:700;margin:.8rem 0 .2rem}}
.meta{{color:#5b544a;font-size:.88rem}} .warn{{background:#fbf3e4;padding:.6rem .8rem}}
table{{border-collapse:collapse;width:100%}} th,td{{text-align:left;padding:.35rem .5rem;border-bottom:1px solid #e0d9cc;font-variant-numeric:tabular-nums}}
code{{font-size:.8rem;word-break:break-all}} @media print{{body{{margin:0;max-width:none}} tr,p{{break-inside:avoid}}}}
</style></head><body>
<h1>Damage count: {e(st['name'])}</h1>
{prac}{draft}
<p class="big">At least {n(k['low'])} homes destroyed or with major damage</p>
<p>Best estimate <b>{n(k['estimate'])}</b>. Range <b>{n(k['low'])} to {n(k['high'])}</b>. Crews found {n(k['found'])} themselves at {n(k['visited'])} homes visited.</p>
<p class="meta">{asof}</p>
<h2>What this covers</h2>
<p>{n(st['homes'])} residential buildings. {e(st['source']['note'])}. Homes that are not on that list are not counted. A building with several units is one record.</p>
<h2>By FEMA level</h2>
<table><thead><tr><th>Level</th><th>Found</th><th>Estimate</th><th>Range</th></tr></thead><tbody>{lv}</tbody></table>
<p class="meta">Each level is estimated on its own, so the levels need not add up to the total. The ranges by level have not been tested on their own.</p>
<h2>Visits</h2>
<table><thead><tr><th>Wave</th><th>Homes visited</th><th>Not reached</th><th>Badly damaged</th><th>Range</th></tr></thead><tbody>{wv}</tbody></table>
{unre}<p>{photos} of {len(severe)} badly damaged homes have a photo on file.</p>
<h2>How the number was reached</h2>
<p>The homes to visit were drawn at random before anyone went out, more often where damage was likely. The visits decide the number; imagery and maps only decided where to look. The range comes from exact binomial limits on what crews found, allowing for neighbouring homes being alike. {e(tested)}</p>
<p>This supports a request for a joint preliminary damage assessment. It does not replace the list of damaged homes FEMA asks for. There is no set number of homes that guarantees a declaration.</p>
<h2>To check it</h2>
<p class="meta">Drawn {e(st['created_utc'])} with seed {st['seed']}. Method {count.VERSION}. Fingerprint of the drawn list:<br><code>{e(st['fingerprint'])}</code></p>
<p class="meta">{e(DISCLAIMER)}</p>
</body></html>
"""


def export_zip(cid: str) -> bytes:
    buf = io.BytesIO()
    d = _dir(cid)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("count.html", sheet_html(cid))
        z.writestr("visits.csv", visits_csv(cid))
        z.write(os.path.join(d, "plan.json"), "plan.json")
        z.write(os.path.join(d, "log.jsonl"), "log.jsonl")
        z.writestr("stated.json", json.dumps(state(cid)["asof"], indent=1))
        z.writestr("README.txt", "Damage count made with NC Recon.\n\ncount.html   the statement; print it or save it as PDF\n"
                   "visits.csv   every home on the visit list and what was found\nplan.json    the list of homes, the seed and the drawn order\n"
                   "log.jsonl    every step in the order it was recorded\nstated.json  the number on the statement\n\nTo draw the list and work out the number again:\n"
                   "  python -m terratriage.ops.survey verify <this file>\n\nContains the locations of single homes. Share with emergency "
                   "management only.\n")
    return buf.getvalue()


def verify(path: str) -> list[str]:
    """Problems found in an export: redraws the list from the seed and works
    out every stated number again. Empty when it all agrees."""
    with zipfile.ZipFile(path) as z:
        doc = json.loads(z.read("plan.json"))
        log = [json.loads(x) for x in z.read("log.jsonl").decode().splitlines() if x.strip()]
        shown = json.loads(z.read("stated.json"))
    H, pl, bad = doc["homes"], doc["plan"], []
    again = count.plan([h[0] for h in H], [h[1] for h in H], [h[2] for h in H], [h[4] for h in H],
                       stops=sum(s["first_round"] for s in pl["strata"]), per_stop=pl["per_stop"], seed=pl["seed"])
    if again["fingerprint"] != pl["fingerprint"] or count.fingerprint(pl) != pl["fingerprint"]:
        bad.append("the visit list is not the one the seed draws")
    if not log or log[0].get("fingerprint") != pl["fingerprint"]:
        bad.append("the log starts with a different list")
    for i, r in enumerate(log):
        if r["e"] in ("close", "finish"):             # with what was known at that moment
            waves, calls, _ = _progress(log[:i + 1])
            look = _look(doc, waves[-1], calls)
            look.pop("closed_utc")
            if look != r["stated"]:
                bad.append(f"wave {look['wave']}: stated {r['stated']['low']} to {r['stated']['high']}, worked out {look['low']} to {look['high']}")
    now = _asof(doc, log)
    if shown != now:
        bad.append(f"the statement says {shown and shown['low']} to {shown and shown['high']}, worked out {now and now['low']} to {now and now['high']}")
    return bad


def for_area(area: str) -> dict[str, Any] | None:
    """The newest county count of an assessed area that has a number."""
    return next((c for c in listing() if c["area"] == area and c["look"] and not c["example"]), None)


def for_packet(area: str, homes: bool) -> dict[str, str]:
    """Files to put beside an area's FEMA packet: the newest county count of
    it. The visit list names single homes, so only key holders get that."""
    c = for_area(area)
    if not c:
        return {}
    out = {f"{area}_count.html": sheet_html(c["id"])}
    if homes:
        out[f"{area}_count_visits.csv"] = visits_csv(c["id"])
    return out


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "verify":
        sys.exit("usage: python -m terratriage.ops.survey verify <export.zip>")
    problems = verify(sys.argv[2])
    print("\n".join(problems) if problems else "The list is the one the seed draws, and every stated number works out the same.")
    sys.exit(1 if problems else 0)
