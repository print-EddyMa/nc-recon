"""Recovery tracking: debris loads and FEMA Public Assistance projects.

The "after" step, for one incident at a time (a slug the county chooses, such
as `helene-mcdowell`).

Debris load tickets, as a debris monitor writes them at the tower: truck,
capacity in cubic yards, how full it was, material, site. A load's volume is
capacity x the monitor's fullness estimate, the way FEMA's Debris Monitoring
Guide has monitors record it.

Public Assistance projects: FEMA work categories A to G, with the four
amounts a county tracks (estimated, claimed, obligated, paid) and a status.

Store (`NCR_RECOVERY_DIR`, default data/recovery/<incident>.jsonl): every
create, update and void is a new line; nothing is rewritten, so the file is
its own audit trail. `state()` folds the lines into current records.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from collections import defaultdict
from typing import Any

from . import DATA_DIR

CATEGORIES = {
    "A": "Debris removal",
    "B": "Emergency protective measures",
    "C": "Roads and bridges",
    "D": "Water control facilities",
    "E": "Public buildings and contents",
    "F": "Public utilities",
    "G": "Parks, recreational and other facilities",
}
STATUSES = ("draft", "submitted", "obligated", "closed")
MATERIALS = {
    "vegetative": "Vegetative",
    "c_and_d": "Construction and demolition",
    "white_goods": "White goods",
    "hazardous": "Household hazardous waste",
    "electronics": "Electronic waste",
    "vehicles": "Vehicles and vessels",
    "sediment": "Sediment",
    "other": "Other",
}
AMOUNTS = ("estimated_usd", "claimed_usd", "obligated_usd", "paid_usd")
_INCIDENT = re.compile(r"^[a-z0-9][a-z0-9_-]{0,59}$")
_lock = threading.Lock()


def store_dir() -> str:
    return os.environ.get("NCR_RECOVERY_DIR") or os.path.join(DATA_DIR, "recovery")


def valid_incident(v: str) -> bool:
    return bool(_INCIDENT.match(v or ""))


def _path(incident: str) -> str:
    if not valid_incident(incident):
        raise ValueError("an incident name is lower-case letters, digits, - and _ (e.g. helene-mcdowell)")
    return os.path.join(store_dir(), f"{incident}.jsonl")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _text(v: Any, n: int) -> str:
    return str(v or "").replace("\x00", "").strip()[:n]


def _money(v: Any) -> float | None:
    if v in (None, ""):
        return None
    x = float(v)
    if x < 0 or x > 1e11:
        raise ValueError("amounts are dollars, 0 or more")
    return round(x, 2)


def _clean_load(d: dict[str, Any]) -> dict[str, Any]:
    cap = float(d.get("capacity_cy") or 0)
    pct = float(d.get("load_pct") if d.get("load_pct") not in (None, "") else 100)
    if not 0 < cap <= 200:
        raise ValueError("truck capacity is 1 to 200 cubic yards")
    if not 0 <= pct <= 100:
        raise ValueError("load is 0 to 100 percent full")
    mat = d.get("material") or "other"
    if mat not in MATERIALS:
        raise ValueError(f"material is one of {', '.join(MATERIALS)}")
    return {"date": _text(d.get("date"), 10) or time.strftime("%Y-%m-%d"),
            "ticket": _text(d.get("ticket"), 40), "hauler": _text(d.get("hauler"), 80),
            "truck": _text(d.get("truck"), 40), "capacity_cy": round(cap, 1), "load_pct": round(pct),
            "cy": round(cap * pct / 100, 1), "material": mat, "site": _text(d.get("site"), 80),
            "notes": _text(d.get("notes"), 500)}


def _clean_project(d: dict[str, Any]) -> dict[str, Any]:
    cat = (d.get("category") or "").upper()
    if cat not in CATEGORIES:
        raise ValueError("category is A to G")
    st = d.get("status") or "draft"
    if st not in STATUSES:
        raise ValueError(f"status is one of {', '.join(STATUSES)}")
    title = _text(d.get("title"), 120)
    if not title:
        raise ValueError("a project needs a title")
    out = {"title": title, "category": cat, "status": st, "applicant": _text(d.get("applicant"), 80),
           "location": _text(d.get("location"), 120), "notes": _text(d.get("notes"), 1000)}
    for k in AMOUNTS:
        out[k] = _money(d.get(k))
    return out


def _read(incident: str) -> list[dict[str, Any]]:
    try:
        with open(_path(incident), encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]
    except FileNotFoundError:
        return []


def _append(incident: str, row: dict[str, Any]) -> None:
    p = _path(incident)
    os.makedirs(store_dir(), exist_ok=True)
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def add(incident: str, kind: str, data: dict[str, Any], by: str) -> dict[str, Any]:
    if kind not in ("load", "project"):
        raise ValueError("kind is load or project")
    rec = _clean_load(data) if kind == "load" else _clean_project(data)
    row = {"op": "create", "kind": kind, "id": secrets.token_hex(5), "utc": _now(), "by": _text(by, 60), **rec}
    with _lock:
        _append(incident, row)
    return state(incident)[("loads" if kind == "load" else "projects")][row["id"]]


def update(incident: str, kind: str, rid: str, data: dict[str, Any], by: str) -> dict[str, Any]:
    cur = state(incident)["loads" if kind == "load" else "projects"].get(rid)
    if not cur:
        raise KeyError(rid)
    merged = {**cur, **{k: v for k, v in data.items() if v is not None}}
    rec = _clean_load(merged) if kind == "load" else _clean_project(merged)
    with _lock:
        _append(incident, {"op": "update", "kind": kind, "id": rid, "utc": _now(), "by": _text(by, 60), **rec})
    return state(incident)[("loads" if kind == "load" else "projects")][rid]


def void(incident: str, kind: str, rid: str, by: str, reason: str = "") -> None:
    if rid not in state(incident)["loads" if kind == "load" else "projects"]:
        raise KeyError(rid)
    with _lock:
        _append(incident, {"op": "void", "kind": kind, "id": rid, "utc": _now(), "by": _text(by, 60),
                           "reason": _text(reason, 200)})


def state(incident: str) -> dict[str, dict[str, dict[str, Any]]]:
    out: dict[str, dict[str, dict[str, Any]]] = {"loads": {}, "projects": {}}
    for r in _read(incident):
        bucket = out["loads" if r["kind"] == "load" else "projects"]
        body = {k: v for k, v in r.items() if k not in ("op", "kind")}
        if r["op"] == "create":
            bucket[r["id"]] = {**body, "created_utc": r["utc"], "created_by": r["by"]}
        elif r["op"] == "update" and r["id"] in bucket:
            bucket[r["id"]].update({**body, "updated_utc": r["utc"], "updated_by": r["by"]})
        elif r["op"] == "void":
            bucket.pop(r["id"], None)
    return out


def summary(incident: str) -> dict[str, Any]:
    s = state(incident)
    by_mat: dict[str, float] = defaultdict(float)
    for ld in s["loads"].values():
        by_mat[ld["material"]] += ld["cy"]
    by_cat: dict[str, dict[str, float]] = {c: {k: 0.0 for k in AMOUNTS} | {"projects": 0} for c in CATEGORIES}
    by_status = {st: 0 for st in STATUSES}
    for p in s["projects"].values():
        row = by_cat[p["category"]]
        row["projects"] += 1
        for k in AMOUNTS:
            row[k] += p.get(k) or 0.0
        by_status[p["status"]] += 1
    totals = {k: round(sum(r[k] for r in by_cat.values()), 2) for k in AMOUNTS}
    return {"incident": incident,
            "debris": {"loads": len(s["loads"]), "cy": round(sum(by_mat.values()), 1),
                       "by_material": [{"material": m, "label": MATERIALS[m], "cy": round(v, 1)}
                                       for m, v in sorted(by_mat.items(), key=lambda t: -t[1])]},
            "projects": {"count": len(s["projects"]), "by_status": by_status, "totals": totals,
                         "by_category": [{"category": c, "label": CATEGORIES[c], **by_cat[c]}
                                         for c in CATEGORIES if by_cat[c]["projects"]]},
            "categories": CATEGORIES, "materials": MATERIALS, "statuses": list(STATUSES)}


def incidents() -> list[str]:
    d = store_dir()
    return sorted(f[:-6] for f in os.listdir(d) if f.endswith(".jsonl")) if os.path.isdir(d) else []


def export_xlsx(incident: str, path: str) -> str:
    from .disseminate import xlsx

    s = state(incident)
    loads = sorted(s["loads"].values(), key=lambda r: (r["date"], r.get("ticket") or ""))
    projects = sorted(s["projects"].values(), key=lambda r: (r["category"], r["title"]))
    sm = summary(incident)
    return xlsx.write(path, [
        ("Summary", ["Item", "Value"], [
            ["Incident", incident],
            ["Debris loads", sm["debris"]["loads"]],
            ["Debris hauled (cubic yards)", sm["debris"]["cy"]],
            *[[f"  {m['label']} (CY)", m["cy"]] for m in sm["debris"]["by_material"]],
            ["PA projects", sm["projects"]["count"]],
            *[[f"PA {k.replace('_usd', '')} (USD)", v] for k, v in sm["projects"]["totals"].items()],
        ]),
        ("Debris loads", ["Date", "Ticket", "Hauler", "Truck", "Capacity (CY)", "Load %", "Volume (CY)",
                          "Material", "Site", "Notes", "Entered by"],
         [[r["date"], r["ticket"], r["hauler"], r["truck"], r["capacity_cy"], r["load_pct"], r["cy"],
           MATERIALS[r["material"]], r["site"], r["notes"], r.get("created_by")] for r in loads]),
        ("PA projects", ["Category", "Category name", "Title", "Applicant", "Location", "Status",
                         "Estimated (USD)", "Claimed (USD)", "Obligated (USD)", "Paid (USD)", "Notes"],
         [[r["category"], CATEGORIES[r["category"]], r["title"], r["applicant"], r["location"], r["status"],
           r.get("estimated_usd"), r.get("claimed_usd"), r.get("obligated_usd"), r.get("paid_usd"), r["notes"]]
          for r in projects]),
    ])
