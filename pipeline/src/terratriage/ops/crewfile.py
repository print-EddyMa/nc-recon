"""Crew results from another tool: a CSV out of Survey123, CrisisTrack or a
spreadsheet, matched to the homes of a count.

Every record is compared with every home on the list, not only the drawn ones.
Otherwise a record of the house next door would be counted for the drawn home,
and crews go where damage is, so that would push the number up. A record that
could belong to a drawn home or to the one next to it is left for a person.
When every home it could belong to was drawn, the closest fit for the group is
taken: mixing up two of them does not change how many are damaged. Records of
homes that were not drawn never enter the count.

  1. The home's code from the crew list ("R17B"), typed anywhere in the record
  2. The pin, when one home is clearly the closest
  3. The street address, when the list has addresses
"""
from __future__ import annotations

import csv
import hashlib
import io
import math
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree

MAX_ROWS = 50_000
NEAR_M = 45.0                 # a pin further than this from every home belongs to none of them
CLEAR_M2 = 500.0              # next home's squared distance minus the closest's: 12 to 1 odds at 10 m of pin error
CODE_M = 150.0                # a code whose pin is further away than this is checked by a person
SAME_PIN = 2                  # more records than this on one exact spot were not pinned on the home
OFF_LIST_M = 400.0            # a home not on the list, but in the area the list covers
OLD = timedelta(hours=24)     # exports do not say their time zone, so allow a day

ROLES: dict[str, tuple[str, ...]] = {
    "level": ("structuraldamage", "damagelevel", "levelofdamage", "levelofdamageassessed", "degreeofdamage", "damagecategory",
              "damageassessment", "damagerating", "damageclassification", "dmglevel", "damage", "level", "structure", "outcome"),
    "lat": ("y", "latitude", "lat", "gpslatitude", "pointy", "latdd", "ycoord"),
    "lon": ("x", "longitude", "lon", "long", "lng", "gpslongitude", "pointx", "londd", "longdd", "xcoord"),
    "usng": ("usng", "mgrs", "nationalgrid", "usnggrid"),
    "address": ("addressorlocation", "address", "streetaddress", "fulladdress", "siteaddress", "location", "street"),
    "id": ("globalid", "reportid", "recordid", "assessmentid", "id", "objectid", "fid"),
    "edited": ("editdate", "lastediteddate", "modified", "updatedat", "lastupdated", "visitedat"),
    "time": ("dateandtimeofassessment", "surveydate", "datetime", "assessmentdate", "creationdate", "createddate", "created", "date", "submitted"),
    "event": ("eventname", "event", "incident", "incidentname", "disaster"),
}
_norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s or "").lower())  # noqa: E731
_CODE = re.compile(r"\bR\s?-?\s?(\d{1,3})\s?-?\s?([A-D])\b", re.I)


def read(text: str) -> tuple[list[str], list[dict[str, str]]]:
    text = text.lstrip("\ufeff")
    if text[:2] == "PK" or "\x00" in text[:2000]:
        raise ValueError("this is not a CSV; choose CSV when you export, and unzip it if it comes as a zip")
    first = text.split("\n", 1)[0]
    sep = max(",;\t|", key=first.count)
    rd = csv.reader(io.StringIO(text), delimiter=sep)
    try:
        raw = [str(c).strip() for c in next(rd)]
    except StopIteration:
        raise ValueError("the file is empty") from None
    head: list[str] = []
    for i, c in enumerate(raw):                      # Survey123 repeats question titles
        c = c or f"column {i + 1}"
        n = 2
        base = c
        while c in head:
            c, n = f"{base} ({n})", n + 1
        head.append(c)
    rows = []
    for r in rd:
        if any(v.strip() for v in r):
            rows.append({h: (r[i].strip() if i < len(r) else "") for i, h in enumerate(head)})
        if len(rows) > MAX_ROWS:
            raise ValueError(f"more than {MAX_ROWS:,} rows: export this event only")
    if len(head) < 2 or not rows:
        raise ValueError("the file has no records")
    return head, rows


# --------------------------------------------------------------------------- #
# values
# --------------------------------------------------------------------------- #
def number(v: str, lon: bool) -> float | None:
    """35.6, "35° 36.123' N" or "35 36 7.4 N"."""
    v = str(v or "").strip()
    try:
        f = float(v.replace(",", "")) if v else None
        return f if f is None or math.isfinite(f) else None
    except ValueError:
        pass
    p = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", v)]
    if not 1 <= len(p) <= 3 or p[0] > 180 or any(x >= 60 for x in p[1:]):
        return None
    d = p[0] + (p[1] / 60 if len(p) > 1 else 0) + (p[2] / 3600 if len(p) > 2 else 0)
    neg = "-" in v[:2] or re.search(r"[WS]\s*$|^\s*[WS]", v, re.I)
    return -d if neg else d


def place(row: dict[str, str], col: dict[str, str | None]) -> tuple[float, float] | None:
    from .geodesy import in_us, usng_to_lonlat

    x, y = (number(row[col[k]], k == "lon") if col.get(k) else None for k in ("lon", "lat"))
    if x is not None and y is not None:
        if abs(x) > 1000 and abs(y) > 1000:          # Web Mercator, how ArcGIS stores points
            x, y = math.degrees(x / 6378137), math.degrees(2 * math.atan(math.exp(min(y / 6378137, 20))) - math.pi / 2)
        if in_us(x, y):
            return x, y
        if in_us(-x, y):                             # degrees west written without the sign
            return -x, y
    if col.get("usng") and row[col["usng"]]:
        try:
            x, y = usng_to_lonlat(row[col["usng"]])
            return (x, y) if in_us(x, y) else None
        except Exception:  # noqa: BLE001 - a crew's typing, not a fault
            return None
    return None


def _pin(p: tuple[float, float]) -> tuple[float, float]:
    return round(p[0], 5), round(p[1], 5)


def when(v: str) -> datetime | None:
    v = str(v or "").strip()
    if not v:
        return None
    if re.fullmatch(r"\d{12,13}(\.0)?", v):
        return datetime.fromtimestamp(float(v) / 1000, timezone.utc)
    try:
        t = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return t.astimezone(timezone.utc) if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    for f in ("%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %I:%M %p", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%m/%d/%Y"):
        try:
            return datetime.strptime(v, f).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def outcome(v: str) -> str | None:
    """A count outcome for a value of the damage column, or None."""
    t = re.sub(r"[^a-z ]+", " ", str(v or "").lower())
    t = re.sub(r"\b(structure|structural|residence|residential|home|house|dwelling|damage|damaged|level|\s)+\b", " ", t).strip()
    t = re.sub(r"\s+", " ", t)
    if not t and re.search(r"no[t_ ]*damage", str(v or "").lower().replace("-", " ")):
        return "no_damage"
    if t in ("no", "none", "no visible", "unaffected", "un affected", "not affected", "undamaged", "not"):
        return "no_damage"
    if t in ("affected", "affected habitable", "cosmetic"):
        return "affected"
    if t in ("minor", "major", "destroyed"):
        return t
    if t in ("unknown", "can t tell", "cannot tell", "undetermined", "unable to determine"):
        return "cannot_tell"
    if t in ("inaccessible", "not reached", "could not reach", "unreached", "no access", "not accessible"):
        return "unreached"
    return None


def columns(head: list[str], rows: list[dict[str, str]]) -> dict[str, str | None]:
    """The best column for each role. A name is only a hint: the values decide."""
    some = rows[:400]
    tests = {
        "level": lambda v: outcome(v) is not None,
        "lat": lambda v: number(v, False) is not None, "lon": lambda v: number(v, True) is not None,
        "time": lambda v: when(v) is not None, "edited": lambda v: when(v) is not None,
    }
    by: dict[str, list[str]] = {}
    for h in head:
        by.setdefault(_norm(re.sub(r" \(\d+\)$", "", h)), []).append(h)
    out: dict[str, str | None] = {}
    for role, names in ROLES.items():
        best, best_ok = None, 0.0
        for n in names:
            for h in by.get(n, []):
                vals = [r[h] for r in some if r[h]]
                ok = (sum(map(tests[role], vals)) / len(vals) if role in tests else 1.0) if vals else 0.0
                if ok > best_ok + 0.15:              # an earlier name wins unless a later one reads clearly better
                    best, best_ok = h, ok
        out[role] = best if best_ok >= 0.3 else None
    if not out["level"]:                             # renamed column: find it by what it holds
        share = {h: sum(outcome(r[h]) is not None for r in some if r[h]) / max(1, sum(bool(r[h]) for r in some)) for h in head}
        top = max(head, key=lambda h: share[h])
        out["level"] = top if share[top] >= 0.5 else None
    return out


_SUFFIX = {"st", "street", "rd", "road", "ave", "avenue", "dr", "drive", "ln", "lane", "ct", "court", "cir", "circle", "way", "blvd",
           "hwy", "highway", "pl", "place", "ter", "terrace", "trl", "trail", "n", "s", "e", "w", "north", "south", "east", "west",
           "old", "nc", "us"}


def street(v: str) -> tuple[str, str] | None:
    """(house number, street word) of "123 N Main St, Town"."""
    m = re.match(r"\s*(\d+)[a-z]?\s+(.+)", str(v or "").split(",")[0].lower())
    if not m:
        return None
    w = [x for x in re.findall(r"[a-z0-9]+", m[2]) if x not in _SUFFIX]
    return (m[1], w[0]) if w else None


# --------------------------------------------------------------------------- #
# matching
# --------------------------------------------------------------------------- #
def _said(text: str) -> set[str]:
    return {f"R{int(m[0])}{m[1].upper()}" for m in _CODE.findall(text)}


class Homes:
    """The whole list of a count, ready to be searched."""

    def __init__(self, homes: list[list[Any]], codes: dict[str, str]):
        self.homes = homes
        self.codes = codes                           # home id -> code, for homes on the visit list
        self.by_code = {c: h for h, c in codes.items()}
        self.at = {h[0]: i for i, h in enumerate(homes)}
        self.k = math.cos(math.radians(sum(h[2] for h in homes) / len(homes))) * 111320
        self.xy = np.array([[h[1] * self.k, h[2] * 110540] for h in homes])
        self.tree = cKDTree(self.xy)
        self.street: dict[tuple[str, str], list[int]] = {}
        for i, h in enumerate(homes):
            if s := street(h[3]):
                self.street.setdefault(s, []).append(i)

    def metres(self, i: int, p: tuple[float, float]) -> float:
        return float(np.hypot(self.xy[i][0] - p[0] * self.k, self.xy[i][1] - p[1] * 110540))

    def match(self, p: tuple[float, float] | None, text: str, address: str, trust_code: bool) -> tuple[str, Any]:
        """("home", id) | ("undrawn", id) | ("ask", [ids]) | ("off", metres) | ("nowhere", None)"""
        said = _said(text)
        coded = [self.by_code[c] for c in sorted(said) if c in self.by_code]
        if len(coded) == 1 and (p is None or trust_code or self.metres(self.at[coded[0]], p) <= CODE_M):
            return "home", coded[0]
        if coded:
            return "ask", coded + [i for i in self._near(p) if i not in coded][:3]
        s = street(address)
        there = [i for i in self.street.get(s, []) if p is None or self.metres(i, p) <= CODE_M] if s else []
        if len(there) == 1:
            return self._is(there[0])
        if p is None:
            return ("ask", [self.homes[i][0] for i in there[:4]]) if there and any(self.homes[i][0] in self.codes for i in there) else ("nowhere", None)
        d, ix = self.tree.query([p[0] * self.k, p[1] * 110540], k=min(6, len(self.homes)))
        if d[0] > NEAR_M:
            return "off", float(d[0])
        close = [int(i) for x, i in zip(d, ix) if x * x - d[0] * d[0] < CLEAR_M2]
        # a different house number on the list's nearest home means the pin is probably off
        own = street(self.homes[close[0]][3])
        if len(close) == 1 and not (s and own and s != own):
            return self._is(close[0])
        if not any(self.homes[i][0] in self.codes for i in close):
            return "undrawn", self.homes[close[0]][0]
        ids = [self.homes[i][0] for i in close[:4]]
        if len(close) > 1 and not s and all(self.homes[i][0] in self.codes for i in close):
            return "among", ids
        return "ask", ids

    def _near(self, p: tuple[float, float] | None) -> list[str]:
        if p is None:
            return []
        d, ix = self.tree.query([p[0] * self.k, p[1] * 110540], k=min(3, len(self.homes)))
        return [self.homes[int(i)][0] for x, i in zip(d, ix) if x <= CODE_M]

    def _is(self, i: int) -> tuple[str, str]:
        h = self.homes[i][0]
        return ("home" if h in self.codes else "undrawn"), h


def sort_out(text: str, homes: Homes, drawn_utc: str, *, col: dict[str, str | None] | None = None, levels: dict[str, str] | None = None,
             event: str | None = None, older: bool = False, picks: dict[str, str] | None = None, trust_code: bool = False,
             now: datetime | None = None) -> dict[str, Any]:
    """Every record of the file put in one pile. Nothing is written here."""
    head, rows = read(text)
    found = columns(head, rows)
    if col:
        bad = [v for v in col.values() if v and v not in head]
        if bad:
            raise ValueError(f"the file has no column called {bad[0]}")
        found = {**found, **{k: v or None for k, v in col.items() if k in ROLES}}
    now = now or datetime.now(timezone.utc)
    drawn = when(drawn_utc) or now
    out: dict[str, Any] = {"headers": head, "columns": found, "records": len(rows), "levels": [], "events": [], "event": None,
                           "take": [], "ask": [], "off": [], "undrawn": 0, "outside": 0, "nowhere": 0, "coded": 0, "unrated": 0, "older": 0, "other_event": 0}
    lc = found["level"]
    if not lc:
        return out
    evc = found["event"]
    names = Counter(r[evc] for r in rows if r[evc]) if evc else Counter()
    if len(names) > 1:
        out["events"] = [{"name": n, "records": c} for n, c in names.most_common(12)]
        latest = max(rows, key=lambda r: ((when(r[found["time"]]) if found["time"] and r[evc] else None) or datetime.min.replace(tzinfo=timezone.utc)))
        out["event"] = event if event is not None else latest[evc]   # "" means every event
    said = Counter(r[lc] for r in rows)
    as_ = {v: (levels or {}).get(v) or outcome(v) for v in said}
    out["levels"] = [{"value": v or "(blank)", "records": n, "as": as_[v] if as_[v] != "skip" else None} for v, n in said.most_common(40)]
    among: list[tuple[dict, tuple[float, float], list[str]]] = []
    pins = Counter(_pin(q) for r in rows if (q := place(r, found)))
    for i, r in enumerate(rows):
        if out["event"] and r[evc] != out["event"]:
            out["other_event"] += 1
            continue
        lv = as_[r[lc]]
        if not lv or lv == "skip":
            out["unrated"] += 1
            continue
        t = (when(r[found["edited"]]) if found["edited"] else None) or (when(r[found["time"]]) if found["time"] else None)
        if t and t < drawn - OLD and not older:
            out["older"] += 1
            continue
        p = place(r, found)
        words = " ".join(v for h, v in r.items() if h not in (found["id"], found["usng"]) and v and not re.fullmatch(r"[\d.,:/ -]+", v))
        addr = r[found["address"]] if found["address"] else ""
        rid = r[found["id"]] if found["id"] else ""
        src = hashlib.sha256((rid or f"{p}|{addr}|{words}|{t}").encode()).hexdigest()[:20]
        at = min(t or now, now).strftime("%Y-%m-%dT%H:%M:%SZ")
        rec = {"src": src, "level": lv, "at": at, "row": i + 2, "what": addr[:80], "lon": p and round(p[0], 6), "lat": p and round(p[1], 6)}
        kind, hit = homes.match(p, words, addr, trust_code)
        if kind == "home" and p and pins[_pin(p)] > SAME_PIN and not _CODE.search(words):
            kind, hit = "ask", [hit]                 # many records on one spot: the pin is where the phone was, not the home
        pick = (picks or {}).get(src)
        if kind == "ask" and pick:
            if pick == "none":
                out["undrawn"] += 1
                continue
            if pick in hit:
                kind, hit = ("home" if pick in homes.codes else "undrawn"), pick
        if kind == "home":
            out["take"].append({**rec, "home": hit, "by": "code" if homes.codes[hit] in _said(words) else "pin"})
        elif kind == "ask":
            out["ask"].append(_ask(rec, hit, homes, p))
        elif kind == "off":
            if hit <= OFF_LIST_M:
                out["off"].append(rec)
            else:
                out["outside"] += 1
        elif kind == "among":
            among.append((rec, p, hit))
        else:
            out[kind] += 1
    out["take"] += _share_out(among, homes, {r["home"] for r in out["take"]})
    # one crew typed a home's code, and another record without a code landed on
    # the same home with a different level: more likely the house next door
    typed = {r["home"]: r["level"] for r in out["take"] if r["by"] == "code"}
    keep = []
    for r in out["take"]:
        if r["by"] in ("pin", "group") and r["lon"] is not None and typed.get(r["home"], r["level"]) != r["level"]:
            p = (r["lon"], r["lat"])
            hit = [r["home"]] + [h for h in homes._near(p) if h != r["home"] and homes.metres(homes.at[h], p) <= NEAR_M]
            pick = (picks or {}).get(r["src"])
            if pick == "none" or (pick in hit and pick not in homes.codes):
                out["undrawn"] += 1
                continue
            if pick in hit:
                keep.append({**r, "home": pick})
                continue
            if len(hit) > 1:
                out["ask"].append(_ask({k: v for k, v in r.items() if k not in ("home", "by")}, hit, homes, p))
                continue
        keep.append(r)
    out["take"] = keep
    out["coded"] = sum(r["by"] == "code" for r in out["take"])
    return out


def _ask(rec: dict[str, Any], hit: list[str], homes: Homes, p: tuple[float, float] | None) -> dict[str, Any]:
    return {**rec, "homes": [{"id": h, "code": homes.codes.get(h), "what": homes.homes[homes.at[h]][3],
                              "feet": p and round(homes.metres(homes.at[h], p) * 3.28084)} for h in hit]}


def _share_out(recs: list[tuple[dict, tuple[float, float], list[str]]], homes: Homes, full: set[str]) -> list[dict[str, Any]]:
    """Records between neighbouring drawn homes, one to a home as far as that
    fits the pins. A second record of one home costs as much as a pin 25 m off."""
    if not recs:
        return []
    ids = sorted({h for _, _, hs in recs for h in hs})
    col = {h: j for j, h in enumerate(ids)}
    cost = np.full((len(recs), 2 * len(ids)), 1e9)
    for i, (_, p, hs) in enumerate(recs):
        for h in hs:
            d = homes.metres(homes.at[h], p) ** 2 + (625 if h in full else 0)
            cost[i, col[h]], cost[i, col[h] + len(ids)] = d, d + 625
    return [{**recs[i][0], "home": ids[j % len(ids)], "by": "group"} for i, j in zip(*linear_sum_assignment(cost)) if cost[i, j] < 1e9]
