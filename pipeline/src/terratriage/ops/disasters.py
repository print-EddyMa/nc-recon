"""Past disasters for the app's search: every federal declaration, grouped so a
storm is one result.

FEMA often declares a storm twice (an emergency, EM, then a major disaster, DR)
and lists it once per county. Rows come from the corpus table
`declarations_by_county` (OpenFEMA); declarations newer than the table come from
the recent-event feed. Counts of homes by level are FEMA's own inspections,
summed over counties large enough to publish.
"""
from __future__ import annotations

import re
import threading
from typing import Any

from .collect.incidents import INCIDENT_HAZARDS

_lock = threading.Lock()
_all: list[dict[str, Any]] | None = None

SKIP = {"Biological"}
_STORM = re.compile(r"\b(?:hurricane|tropical storm|tropical depression|post-tropical cyclone)\s+([A-Z][a-z]+)\b")
_NOT_A_NAME = {"Evacuation", "Emergency", "Major", "And", "Damage"}
# FEMA's oldest records carry no storm name; these are the names people search
NAMES = {28: "Hurricane Hazel", 37: "Hurricanes Connie and Diane", 130: "Ash Wednesday Storm",
         3110: "Storm of the Century"}
SMALL = {"And", "Of", "The", "From", "In"}


def title(raw: str) -> str:
    t = re.sub(r"\s+(MAJOR DISASTER|EMERGENCY)\s+DECLARATIONS?\b", "", (raw or "").strip(), flags=re.I)
    t = t.replace("&", "and").title().replace("'S", "'s")
    words = t.split()
    return " ".join(w.lower() if i and w in SMALL else w for i, w in enumerate(words)) or "Disaster"


def storm_name(t: str) -> str | None:
    m = _STORM.search(t.lower().title().replace("Tropical Storm", "tropical storm").replace("Hurricane", "hurricane")
                      .replace("Tropical Depression", "tropical depression")
                      .replace("Post-Tropical Cyclone", "post-tropical cyclone"))
    return m.group(1) if m and m.group(1) not in _NOT_A_NAME else None


def hazard_of(incident: str) -> str:
    if incident == "Tropical Depression":
        return "riverine_flood"
    return (INCIDENT_HAZARDS.get(incident) or ["other"])[0]


def group(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One entry per disaster and state. `rows` have disasterNumber,
    declaration (DR-4827-NC), state, fips, incidentType, title, began, ended."""
    by: dict[tuple, dict[str, Any]] = {}
    for r in rows:
        if r["incidentType"] in SKIP or not r["began"]:
            continue
        t = NAMES.get(int(r["disasterNumber"])) if r["state"] == "NC" else None
        t = t or title(r["title"])
        name = storm_name(t)
        key = (r["state"], r["began"][:4], name) if name else (r["state"], r["began"], r["incidentType"], t)
        e = by.setdefault(key, {"state": r["state"], "numbers": {}, "fips": set(), "began": r["began"],
                                "ended": r["ended"], "type": r["incidentType"], "storm": name})
        e["numbers"].setdefault(r["declaration"], (int(r["disasterNumber"]), t, r["incidentType"]))
        e["began"] = min(e["began"], r["began"])
        e["ended"] = max(e["ended"] or "", r["ended"] or "") or None
        if r["fips"] and not r["fips"].endswith("000"):
            e["fips"].add(r["fips"])
    out = []
    rank = {"DR": 0, "EM": 1, "FM": 2}
    for e in by.values():
        decl = sorted(e["numbers"], key=lambda d: (rank.get(d[:2], 3), d))
        num, t, typ = e["numbers"][decl[0]]
        if e["storm"]:                      # FEMA calls Helene a hurricane in one row and a tropical storm in the other
            strongest = next((x[1] for x in e["numbers"].values() if x[1].startswith("Hurricane")), t)
            t = re.sub(r"^Remnants of ", "", strongest)
        out.append({"id": num, "title": t, "state": e["state"], "type": typ, "hazard": hazard_of(typ),
                    "began": e["began"], "ended": e["ended"], "declarations": decl, "fips": sorted(e["fips"])})
    out.sort(key=lambda x: x["began"], reverse=True)
    return out


def _rows() -> list[dict[str, Any]]:
    from .corpus.store import _read

    d = _read("declarations_by_county")
    if d is None:
        return []
    day = lambda c: d[c].astype(str).str[:10].where(d[c].notna(), "")   # noqa: E731
    return [dict(zip(("disasterNumber", "declaration", "state", "fips", "incidentType", "title", "began", "ended"), t))
            for t in zip(d["disasterNumber"], d["declaration"], d["state"], d["fips"].astype(str), d["incidentType"],
                         d["title"], day("began"), day("ended"))]


def every() -> list[dict[str, Any]]:
    global _all
    with _lock:
        if _all is None:
            _all = group(_rows())
        return _all


def listing(state: str = "NC") -> list[dict[str, Any]]:
    """Newest first, with declarations newer than the corpus table added."""
    out = [e for e in every() if e["state"] == state]
    known = {n for e in out for n in e["declarations"]}
    from .collect import incidents

    hit = incidents._cache.get(state)           # only what is already here: a search never waits for FEMA
    new = [{"disasterNumber": x["disaster_number"], "declaration": f"{x['declaration_type']}-{x['disaster_number']}-{state}",
            "state": state, "fips": "", "incidentType": x.get("incident") or "", "title": x["title"],
            "began": x["date"], "ended": ""} for x in (hit[1].get("declarations") if hit else None) or []
           if f"{x['declaration_type']}-{x['disaster_number']}-{state}" not in known]
    return sorted(group(new) + out, key=lambda x: x["began"], reverse=True)


HAZARD_WORDS = {
    "hurricane": {"Hurricane", "Tropical Storm", "Tropical Depression"}, "tropical": {"Hurricane", "Tropical Storm", "Tropical Depression"},
    "flood": {"Flood"}, "flooding": {"Flood"}, "floods": {"Flood"}, "tornado": {"Tornado"}, "tornadoes": {"Tornado"},
    "wildfire": {"Fire"}, "wildfires": {"Fire"}, "fire": {"Fire"}, "fires": {"Fire"},
    "ice": {"Severe Ice Storm", "Winter Storm"}, "snow": {"Snowstorm", "Winter Storm"},
    "winter": {"Winter Storm", "Snowstorm", "Severe Ice Storm"}, "drought": {"Drought"},
    "landslide": {"Mud/Landslide"}, "landslides": {"Mud/Landslide"}, "earthquake": {"Earthquake"},
}
_FILLER = {"the", "in", "of", "and", "a", "storm", "disaster", "disasters", "past", "damage", "nc", "north", "carolina"}


def search(q: str, limit: int = 8) -> list[dict[str, Any]]:
    """Any declared disaster in the country, North Carolina first."""
    words = [w for w in re.findall(r"[a-z0-9]+", q.lower()) if w not in _FILLER]
    if not words:
        return []
    out = []
    for e in every():
        hay = set(re.findall(r"[a-z0-9]+", f"{e['title']} {' '.join(e['declarations'])} {e['state']} {e['began'][:4]}".lower()))
        s = 0.0
        for w in words:
            if w in hay:
                s += 3
            elif len(w) >= 4 and any(h.startswith(w) for h in hay):
                s += 2
            elif e["type"] in HAZARD_WORDS.get(w, ()):
                s += 1.5
            else:
                break
        else:
            out.append((s + (4 if e["state"] == "NC" else 0) + min(len(e["fips"]), 100) / 100, e))
    out.sort(key=lambda x: (x[0], x[1]["began"]), reverse=True)
    return [e for _, e in out[:limit]]


LEVELS = ("affected", "minor", "major", "destroyed")


def detail(number: int) -> dict[str, Any] | None:
    e = next((x for x in listing() if any(d.split("-")[1] == str(number) for d in x["declarations"])), None) \
        or next((x for x in every() if any(d.split("-")[1] == str(number) for d in x["declarations"])), None)
    if e is None:
        return None
    nums = {int(d.split("-")[1]) for d in e["declarations"]}
    from .corpus.store import _read

    homes = None
    i = _read("ihp_levels_by_county")
    if i is not None:
        x = i[i["disasterNumber"].isin(nums) & (i["state"] == e["state"])]
        ins = float(x["n_inspected"].sum()) if len(x) else 0
        if ins > 0:
            homes = {"inspected": int(ins), **{lv: int(x[f"n_{lv}"].sum()) for lv in LEVELS}}
    return {**e, "homes": homes}


# --------------------------------------------------------------------------- #
_reports: dict[int, tuple[float, dict[str, Any]]] = {}


def storm_reports(number: int) -> dict[str, Any] | None:
    """The Weather Service's storm reports filed in the state while this
    disaster was happening (Iowa Environmental Mesonet archive, 2005 on)."""
    import time
    from datetime import date, timedelta

    from .collect.base import http_json
    from .collect.incidents import LSR_HAZARD, LSR_URL, _place

    e = detail(number)
    if e is None:
        return None
    if e["began"] < "2005-01-01":
        return {"type": "FeatureCollection", "features": [], "note": "Storm reports start in 2005."}
    hit = _reports.get(e["id"])
    if hit and time.time() - hit[0] < 24 * 3600:
        return hit[1]
    a = date.fromisoformat(e["began"])
    b = min(date.fromisoformat(e["ended"]) if e["ended"] else a + timedelta(days=5), a + timedelta(days=7))
    d = http_json(LSR_URL, params={"states": e["state"], "sts": f"{a}T00:00Z", "ets": f"{b + timedelta(days=1)}T00:00Z"},
                  timeout=30)
    feats = []
    for f in d.get("features") or []:
        p = f.get("properties") or {}
        hz = LSR_HAZARD.get((p.get("typetext") or "").upper())
        if not hz or p.get("lon") is None or p.get("lat") is None:
            continue
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [float(p["lon"]), float(p["lat"])]},
                      "properties": {"hazard": hz, "place": _place(p.get("city") or ""), "county": p.get("county") or "",
                                     "date": (p.get("valid") or "")[:10], "remark": (p.get("remark") or "")[:240]}})
    out = {"type": "FeatureCollection", "features": feats, "source": "NWS local storm reports"}
    if len(_reports) > 100:
        _reports.clear()
    _reports[e["id"]] = (time.time(), out)
    return out
