"""Volunteer referral list: homes that need muck-out, tarps, trees or debris help.

NC VOAD member organisations (and the Crisis Cleanup work-order system many of
them use) work from a list of homes with the kind of work each needs. This
builds that list from what NC Recon already knows, for the county to hand to
its VOAD partners under its own data-sharing agreement:

* field reports (an inspector's level stands; a resident's report counts only
  once an inspector or admin confirms it), and
* optionally the remote assessment of an area, as leads that nobody has
  visited yet (``source = remote``), residential buildings only.

What is deliberately left out: reporter names, the free text of notes (they
can hold names and phone numbers), photos, and addresses. A volunteer team
needs a point, a level and a work type; the county adds contact details from
its own intake when the resident asks for help. A referral is a lead, never a
work order: volunteers only work on a home when the owner asks.

Work types are rules a person can check, listed in ``WORK_RULES``: words in
the inspector's notes, the evidence codes on an assessed building, and the
event's name. Every row says which rule produced each work type (``why``).
"""
from __future__ import annotations

import csv
import io
import json
import os
from typing import Any

from .. import OPS_OUT, field

# FEMA level -> priority (1 is most urgent). Destroyed homes go to debris and
# demolition programmes rather than muck-out crews, so they rank after major.
PRIORITY = {"major": 1, "minor": 2, "destroyed": 3, "affected": 4}
LEADS = tuple(PRIORITY)

# work type -> (words in notes, evidence code prefixes, words in the event name)
WORK_RULES: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    "muck_out": (("mud", "muck", "water line", "flood", "silt", "sediment", "drywall", "wet"),
                 ("E5_DEPTH", "E5_INUNDATED", "GROUND_DEPOSIT"),
                 ("flood", "helene", "hurricane", "tropical storm")),
    "mold": (("mold", "mould", "mildew"), (), ()),
    "tarp": (("roof", "tarp", "shingle", "hole"), ("E1_ROOF", "E2_ROOF"),
             ("hurricane", "tornado", "wind", "derecho")),
    "tree_removal": (("tree", "limb", "branch", "trunk"), ("TREE",),
                     ("hurricane", "tornado", "wind", "derecho", "helene")),
    "debris": (("debris", "slide", "landslide", "rubble", "collapsed", "boulder"),
               ("H_LANDSLIDE", "LANDSLIDE", "GROUND_SCOUR"), ("landslide",)),
    "ash_sift": (("ash", "burn", "fire"), ("H_FIRE",), ("fire", "wildfire")),
}
FIELDS = ("referral_id", "priority", "level", "work_types", "why", "source", "confirmed",
          "lat", "lon", "county_fips", "area", "building_id", "reported_utc")


def work_types(notes: str = "", codes: list[str] | None = None, event_name: str = "") -> list[tuple[str, str]]:
    """[(work_type, why)] for one home, in WORK_RULES order."""
    low = (notes or "").lower()
    ev = (event_name or "").lower()
    out: list[tuple[str, str]] = []
    for wt, (words, prefixes, events) in WORK_RULES.items():
        if any(w in low for w in words):
            out.append((wt, "notes"))
        elif codes and any(c.upper().startswith(p) or p in c.upper() for c in codes for p in prefixes):
            out.append((wt, "evidence"))
        elif any(e in ev for e in events):
            out.append((wt, "event"))
    return out


def _area_event(area: str) -> tuple[str, list[dict[str, Any]]]:
    p = os.path.join(OPS_OUT, f"{area}.geojson")
    if not os.path.exists(p):
        return "", []
    with open(p) as fh:
        fc = json.load(fh)
    ev = ((fc.get("properties") or {}).get("event") or {}).get("name") or ""
    return ev, fc.get("features") or []


def _centroid(f: dict[str, Any]) -> tuple[float, float] | None:
    c = (f.get("properties") or {}).get("centroid")
    if isinstance(c, (list, tuple)) and len(c) == 2:
        return float(c[0]), float(c[1])
    g = f.get("geometry") or {}
    if g.get("type") == "Polygon" and g.get("coordinates"):
        ring = g["coordinates"][0]
        return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
    return None


def build(area: str | None = None, county_fips: str | None = None,
          include_remote: bool = False) -> list[dict[str, Any]]:
    """Referral rows, most urgent first. ``include_remote`` needs ``area``."""
    event_name, feats = _area_event(area) if area else ("", [])
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for r in field.reports(area=area, county_fips=county_fips):
        if r.get("status") == "unconfirmed" or r.get("level") not in LEADS:
            continue
        wts = work_types(r.get("notes") or "", None, event_name)
        key = r.get("ncr_id") or r["id"]
        if key in seen:      # newest report per building wins (reports() is newest first)
            continue
        seen.add(key)
        rows.append({"referral_id": f"f-{r['id'][:12]}", "priority": PRIORITY[r["level"]], "level": r["level"],
                     "work_types": ";".join(w for w, _ in wts), "why": ";".join(f"{w}:{y}" for w, y in wts),
                     "source": "field", "confirmed": "yes" if r.get("status") == "confirmed" or r.get("source") == "inspector" else "no",
                     "lat": r["lat"], "lon": r["lon"], "county_fips": r.get("county_fips") or "",
                     "area": r.get("area") or "", "building_id": r.get("ncr_id") or r.get("fd_id") or "",
                     "reported_utc": r.get("received_utc") or ""})
    if include_remote and area:
        for f in feats:
            p = f.get("properties") or {}
            if p.get("ncr_id") in seen or p.get("damage_level") not in LEADS:
                continue
            if not (p.get("flags") or {}).get("residential"):
                continue
            c = _centroid(f)
            if not c:
                continue
            wts = work_types("", list(p.get("reason_codes") or []), event_name)
            rows.append({"referral_id": f"r-{p['ncr_id']}", "priority": PRIORITY[p["damage_level"]] + 1,
                         "level": p["damage_level"], "work_types": ";".join(w for w, _ in wts),
                         "why": ";".join(f"{w}:{y}" for w, y in wts), "source": "remote", "confirmed": "no",
                         "lat": round(c[1], 6), "lon": round(c[0], 6),
                         "county_fips": str(p.get("cbfips_2010") or "")[:5], "area": area,
                         "building_id": p["ncr_id"], "reported_utc": ""})
    rows.sort(key=lambda r: (r["priority"], r["source"] != "field", r["referral_id"]))
    return rows


def to_csv(rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()
