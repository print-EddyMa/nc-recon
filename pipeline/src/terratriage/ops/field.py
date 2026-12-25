"""Field reports: a photo at a building, from an inspector's phone.

The "during" step. An inspector, firefighter or resident photographs a
building; the report is tied to the nearest building NC Recon knows (an
assessed footprint, else a county baseline record), rated on FEMA's five
levels by a person, and rolled into the map, the losses and the FEMA packet.

Store (`NCR_FIELD_DIR`, default data/field):
  reports.jsonl   one line per report, append-only
  reviews.jsonl   one line per later review (confirm or correct a level)
  photos/<id>.jpg and <id>_t.jpg (thumbnail)

Rules:
* A photo is decoded and re-encoded to JPEG before it is kept: no EXIF (so no
  device serials or hidden location), no other file type gets through.
  Location travels as separate form fields the reporter can see.
* Report ids come from the phone, so a retry over a bad connection never
  files the same report twice.
* An inspector's level stands until someone reviews it. A resident's report is
  "unconfirmed" until an inspector or admin confirms it, and never changes a
  count or the packet before that.
* Photos, names and notes are private: every route serving them uses the
  strict check that public read never opens.
* An inspector's call on an assessed building is also filed as a `field`
  judgment in Verify (truth.py), where the TEST hold-out rules already apply.
"""
from __future__ import annotations

import io
import json
import math
import os
import re
import threading
import time
from typing import Any

from . import DATA_DIR, OPS_OUT
from .analyze.classes import FEMA, FEMA_LABEL

CANNOT = "cannot_tell"
LEVELS = (*FEMA, CANNOT)
SOURCES = ("inspector", "resident")
MAX_BYTES = 15 * 1024 * 1024
MAX_SIDE = 2048
THUMB_SIDE = 480
LINK_M = 40.0          # a report farther than this from any known building stays a loose point
_ID = re.compile(r"^[0-9a-fA-F-]{8,64}$")
_lock = threading.Lock()
_index: dict[str, Any] = {"key": None, "cells": {}, "n": 0}
_index_lock = threading.Lock()
CELL = 0.005           # degrees, about 450 m north-south

# share of value a level stands for (low, high); same table as response/money.py
RATIO = {"no_damage": (0.0, 0.0), "affected": (0.01, 0.10), "minor": (0.10, 0.25),
         "major": (0.25, 0.50), "destroyed": (0.50, 1.00)}


def store_dir() -> str:
    return os.environ.get("NCR_FIELD_DIR") or os.path.join(DATA_DIR, "field")


def baseline_dir() -> str:
    return os.environ.get("NCR_BASELINE_DIR") or os.path.join(DATA_DIR, "baseline")


def _p(name: str) -> str:
    return os.path.join(store_dir(), name)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def valid_id(v: str) -> bool:
    return bool(_ID.match(v or ""))


# --------------------------------------------------------------------------- #
# photos
# --------------------------------------------------------------------------- #
class BadPhoto(ValueError):
    pass


def clean_photo(data: bytes) -> tuple[bytes, bytes, tuple[int, int]]:
    """(jpeg, thumbnail jpeg, size). Decode, honour the camera's rotation,
    drop everything but pixels, cap the size."""
    from PIL import Image, ImageOps

    if not data:
        raise BadPhoto("the photo is empty")
    if len(data) > MAX_BYTES:
        raise BadPhoto("the photo is larger than 15 MB")
    Image.MAX_IMAGE_PIXELS = 60_000_000
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            im = ImageOps.exif_transpose(im)
            im = im.convert("RGB")
    except Exception as ex:  # noqa: BLE001  any decoder failure is a bad photo
        raise BadPhoto("that file is not a photo NC Recon can read") from ex
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    full = io.BytesIO()
    im.save(full, "JPEG", quality=85, optimize=True)
    t = im.copy()
    t.thumbnail((THUMB_SIDE, THUMB_SIDE))
    thumb = io.BytesIO()
    t.save(thumb, "JPEG", quality=80)
    return full.getvalue(), thumb.getvalue(), im.size


def photo_path(rid: str, thumb: bool = False) -> str | None:
    if not valid_id(rid):
        return None
    p = _p(os.path.join("photos", f"{rid}{'_t' if thumb else ''}.jpg"))
    return p if os.path.exists(p) else None


# --------------------------------------------------------------------------- #
# buildings near a point
# --------------------------------------------------------------------------- #
def _m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    k = 111_320.0
    dx = (lon2 - lon1) * k * math.cos(math.radians((lat1 + lat2) / 2))
    dy = (lat2 - lat1) * k
    return math.hypot(dx, dy)


def _sources() -> list[str]:
    out = []
    for d in (OPS_OUT, baseline_dir()):
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if (d == OPS_OUT and f.endswith(".geojson") and "." not in f[:-8]) or \
                        (d != OPS_OUT and f.endswith(".json")):
                    out.append(os.path.join(d, f))
    return out


def _build_index() -> dict[str, Any]:
    with _index_lock:                       # one build at a time; the rest wait for it
        return _build_index_locked()


def _build_index_locked() -> dict[str, Any]:
    srcs = _sources()
    key = tuple((s, os.path.getmtime(s)) for s in srcs)
    if _index["key"] == key:
        return _index
    cells: dict[tuple[int, int], list[dict[str, Any]]] = {}
    n = 0

    def add(b: dict[str, Any]) -> None:
        nonlocal n
        cells.setdefault((int(b["lon"] // CELL), int(b["lat"] // CELL)), []).append(b)
        n += 1

    for s in srcs:
        with open(s, encoding="utf-8") as fh:
            d = json.load(fh)
        if s.endswith(".geojson"):
            area = os.path.basename(s)[:-8]
            for f in d.get("features") or []:
                p = f.get("properties") or {}
                c = p.get("centroid")
                if not c:
                    continue
                add({"kind": "assessed", "area": area, "ncr_id": p["ncr_id"], "lon": c[0], "lat": c[1],
                     "level": p.get("damage_level"), "occupancy": p.get("occupancy"),
                     "county_fips": str(p.get("cbfips_2010") or "")[:5] or None,
                     "fd_id": (p.get("source_ids") or {}).get("nsi_fd_id")})
        else:
            fips = d.get("fips")
            for r in d.get("buildings") or []:
                fd, lon, lat, occ, stories, vs, vc = r[:7]
                zone = r[7] if len(r) > 7 else None
                add({"kind": "baseline", "county_fips": fips, "fd_id": fd, "lon": lon, "lat": lat,
                     "occupancy": occ, "stories": stories, "value": (vs or 0) + (vc or 0), "zone": zone})
    _index.update(key=key, cells=cells, n=n)
    return _index


def warm() -> None:
    """Read every known building in the background (called when the server starts)."""
    def run() -> None:
        try:
            _build_index()
            from . import baseline
            for f in os.listdir(baseline_dir()) if os.path.isdir(baseline_dir()) else []:
                if f.endswith(".json"):
                    baseline.summary(f[:-5])
        except Exception as e:                          # a bad file must not stop the server
            print(f"[field] index not warmed: {e!r}", flush=True)

    threading.Thread(target=run, name="field-warm", daemon=True).start()


def nearby(lon: float, lat: float, limit: int = 8, max_m: float = 120.0) -> list[dict[str, Any]]:
    """Known buildings near a point, nearest first; assessed footprints win
    ties with the baseline record of the same building."""
    idx = _build_index()
    cx, cy = int(lon // CELL), int(lat // CELL)
    found = []
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for b in idx["cells"].get((cx + dx, cy + dy), ()):
                d = _m(lon, lat, b["lon"], b["lat"])
                if d <= max_m:
                    found.append((d, 0 if b["kind"] == "assessed" else 1, b))
    found.sort(key=lambda t: (t[0], t[1]))
    out, seen_fd = [], set()
    for d, _, b in found:
        if b.get("fd_id") is not None:
            if b["fd_id"] in seen_fd:
                continue
            seen_fd.add(b["fd_id"])
        out.append({**b, "distance_m": round(d, 1)})
        if len(out) >= limit:
            break
    return out


def _baseline_values() -> dict[Any, float]:
    idx = _build_index()
    return {b["fd_id"]: b["value"] for cell in idx["cells"].values() for b in cell
            if b["kind"] == "baseline" and b.get("value")}


# --------------------------------------------------------------------------- #
# store
# --------------------------------------------------------------------------- #
def _read(name: str) -> list[dict[str, Any]]:
    try:
        with open(_p(name), encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]
    except FileNotFoundError:
        return []


def _append(name: str, row: dict[str, Any]) -> None:
    os.makedirs(store_dir(), exist_ok=True)
    with open(_p(name), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def _clip(v: Any, n: int) -> str:
    return str(v or "").replace("\x00", "").strip()[:n]


def submit(*, rid: str, photo: bytes, lon: float, lat: float, level: str, source: str, reporter: str,
           role: str, accuracy_m: float | None = None, notes: str = "", taken_utc: str | None = None,
           area: str | None = None, ncr_id: str | None = None, fd_id: Any = None,
           ai: dict[str, Any] | None = None) -> tuple[dict[str, Any], bool]:
    """File a report. Returns (report, created); a repeated id returns the
    stored report unchanged."""
    if not valid_id(rid):
        raise ValueError("report id must be a UUID made by the app")
    if level not in LEVELS:
        raise ValueError(f"level must be one of {LEVELS}")
    if source not in SOURCES:
        raise ValueError("source must be inspector or resident")
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("location is out of range")
    with _lock:
        for r in _read("reports.jsonl"):
            if r["id"] == rid:
                return current(r), False
        full, thumb, size = clean_photo(photo)
        # link: the building the reporter picked, if it is real and close; else the nearest
        cand = nearby(lon, lat, limit=20, max_m=LINK_M * 3)
        link = None
        if ncr_id or fd_id is not None:
            link = next((b for b in cand if (ncr_id and b.get("ncr_id") == ncr_id and b.get("area") == area)
                         or (fd_id is not None and b.get("fd_id") == fd_id)), None)
        if link is None:
            link = next((b for b in cand if b["distance_m"] <= LINK_M), None)
        os.makedirs(_p("photos"), exist_ok=True)
        with open(_p(os.path.join("photos", f"{rid}.jpg")), "wb") as fh:
            fh.write(full)
        with open(_p(os.path.join("photos", f"{rid}_t.jpg")), "wb") as fh:
            fh.write(thumb)
        status = "unconfirmed" if source == "resident" else ("unrated" if level == CANNOT else "confirmed")
        row = {"id": rid, "received_utc": _now(), "taken_utc": _clip(taken_utc, 32) or None,
               "lon": round(lon, 7), "lat": round(lat, 7),
               "accuracy_m": round(float(accuracy_m), 1) if accuracy_m is not None else None,
               "level": level, "status": status, "source": source, "reporter": _clip(reporter, 60),
               "role": role, "notes": _clip(notes, 1000), "photo_px": list(size),
               "area": link.get("area") if link else None, "ncr_id": link.get("ncr_id") if link else None,
               "fd_id": link.get("fd_id") if link else None,
               "county_fips": link.get("county_fips") if link else None,
               "link_m": link["distance_m"] if link else None,
               "remote_level": link.get("level") if link else None,
               "ai": ai or None}
        _append("reports.jsonl", row)
    if source == "inspector" and level in FEMA and row["area"] and row["ncr_id"]:
        _to_verify(row["area"], row["ncr_id"], level, row["reporter"])
    return current(row), True


def _to_verify(area: str, ncr_id: str, level: str, worker: str) -> None:
    from . import truth

    try:
        truth.submit(area, ncr_id, level, worker, kind="field", blind=False)
    except Exception as ex:  # noqa: BLE001  Verify is a second home for the call, never a blocker
        print(f"[field] not filed in Verify: {ex}")


def review(rid: str, level: str, reviewer: str) -> dict[str, Any]:
    """Confirm or correct a report's level (an inspector or admin)."""
    if level not in LEVELS:
        raise ValueError(f"level must be one of {LEVELS}")
    rows = {r["id"]: r for r in _read("reports.jsonl")}
    if rid not in rows:
        raise KeyError(rid)
    _append("reviews.jsonl", {"id": rid, "level": level, "by": _clip(reviewer, 60), "utc": _now()})
    r = current(rows[rid])
    if level in FEMA and r["area"] and r["ncr_id"]:
        _to_verify(r["area"], r["ncr_id"], level, reviewer)
    return r


def _reviews() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for v in _read("reviews.jsonl"):
        out[v["id"]] = v
    return out


def current(r: dict[str, Any], reviews: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    v = (reviews if reviews is not None else _reviews()).get(r["id"])
    if not v:
        return dict(r)
    return {**r, "level": v["level"], "status": "unrated" if v["level"] == CANNOT else "confirmed",
            "reviewed_by": v["by"], "reviewed_utc": v["utc"]}


def reports(area: str | None = None, county_fips: str | None = None, status: str | None = None) -> list[dict]:
    rv = _reviews()
    out = [current(r, rv) for r in _read("reports.jsonl")]
    if area:
        out = [r for r in out if r.get("area") == area]
    if county_fips:
        out = [r for r in out if r.get("county_fips") == county_fips]
    if status:
        out = [r for r in out if r["status"] == status]
    return sorted(out, key=lambda r: r["received_utc"], reverse=True)


def calls(area: str) -> dict[str, dict[str, Any]]:
    """ncr_id -> the confirmed field call for an assessed area (latest wins)."""
    out: dict[str, dict[str, Any]] = {}
    for r in sorted(reports(area=area, status="confirmed"), key=lambda r: r["received_utc"]):
        if r.get("ncr_id") and r["level"] in FEMA:
            out[r["ncr_id"]] = {"level": r["level"], "report_id": r["id"], "by": r.get("reviewed_by") or r["reporter"],
                                "utc": r.get("reviewed_utc") or r["received_utc"]}
    return out


def overlay(area: str, features: list[dict[str, Any]]) -> int:
    """Mark assessed features with their confirmed field call
    (`field_level`, `field_report`). Returns how many were marked."""
    c = calls(area)
    n = 0
    for f in features:
        p = f.get("properties") or {}
        hit = c.get(p.get("ncr_id"))
        if hit:
            p["field_level"] = hit["level"]
            p["field_report"] = hit
            n += 1
    return n


def summary(area: str | None = None, county_fips: str | None = None) -> dict[str, Any]:
    """Counts by confirmed field level, and the building losses they stand
    for where a value is known (planning ranges, not appraisals)."""
    rs = reports(area=area, county_fips=county_fips)
    conf = [r for r in rs if r["status"] == "confirmed" and r["level"] in FEMA]
    # one call per building: the latest
    per: dict[str, dict[str, Any]] = {}
    for r in sorted(conf, key=lambda r: r["received_utc"]):
        per[r.get("ncr_id") or (f"fd:{r['fd_id']}" if r.get("fd_id") is not None else r["id"])] = r
    values = _baseline_values() if per else {}      # reads every county file: only when something needs a value
    counts = {k: 0 for k in FEMA}
    lo = hi = 0.0
    valued = 0
    for r in per.values():
        counts[r["level"]] += 1
        v = values.get(r.get("fd_id"))
        if v:
            valued += 1
            a, b = RATIO[r["level"]]
            lo += v * a
            hi += v * b
    return {"area": area, "county_fips": county_fips, "reports": len(rs),
            "unconfirmed": sum(r["status"] == "unconfirmed" for r in rs),
            "unrated": sum(r["status"] == "unrated" for r in rs),
            "buildings": len(per), "counts": counts,
            "major_or_destroyed": counts["major"] + counts["destroyed"],
            "loss_usd": {"low": round(lo), "high": round(hi), "buildings_valued": valued,
                         "method": "baseline structure + contents value x the level's damage share "
                                   "(Affected 1-10%, Minor 10-25%, Major 25-50%, Destroyed 50-100%)"},
            "labels": FEMA_LABEL}
