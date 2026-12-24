"""AlphaEarth change layer for an assessed area (analyze/aef_change.py).

  GET  /ops/areas/{area}/alphaearth       summary, per-building values, caveats, attribution
  GET  /ops/areas/{area}/alphaearth.png   the overlay (corners in the summary)
  POST /ops/areas/{area}/alphaearth       compute it now (admin; about a minute of upstream reads)
  GET  /ops/areas/{area}/opera            NASA OPERA granules over the area (keyless search; scaffold)

Area-level triage, never a building-level evidence channel: nothing here
changes a damage level. TEST (hold-out) areas are refused.
"""
from __future__ import annotations

import json
import os
import threading

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import audit
from .api import _area, _load, _responder

router = APIRouter(prefix="/ops")
_running: dict[str, str] = {}
_lock = threading.Lock()


def _paths(area: str) -> tuple[str, str]:
    from .analyze.aef_change import sidecar

    return sidecar(area), sidecar(area, "png")


@router.get("/areas/{area}/alphaearth")
def alphaearth(area: str, request: Request, authorization: str | None = Header(default=None)):
    _responder(request, authorization)
    fc = _load(area)
    js, _ = _paths(_area(area))
    state = _running.get(area)
    if not os.path.exists(js):
        role = (fc.get("properties") or {}).get("aoi", {}).get("role")
        return JSONResponse({"area": area, "available": False, "running": state == "running",
                             "error": state if state and state != "running" else None,
                             "refused": role == "TEST",
                             "detail": "TEST (hold-out) area: not measured" if role == "TEST" else
                             "not computed yet"}, headers={"Cache-Control": "no-cache"})
    with open(js, encoding="utf-8") as fh:
        d = json.load(fh)
    d["available"] = True
    d["running"] = state == "running"
    return JSONResponse(d, headers={"Cache-Control": "no-cache, private"})


@router.get("/areas/{area}/alphaearth.png")
def alphaearth_png(area: str, request: Request, authorization: str | None = Header(default=None)):
    _responder(request, authorization)
    _load(area)
    _, png = _paths(_area(area))
    if not os.path.exists(png):
        raise HTTPException(404, "AlphaEarth change not computed for this area")
    return FileResponse(png, media_type="image/png", headers={"Cache-Control": "no-cache, private"})


@router.post("/areas/{area}/alphaearth", status_code=202)
def alphaearth_compute(area: str, request: Request, authorization: str | None = Header(default=None)):
    from . import auth

    auth.require(authorization, ("admin",))
    fc = _load(area)
    area = _area(area)
    if (fc.get("properties") or {}).get("aoi", {}).get("role") == "TEST":
        raise HTTPException(409, "TEST (hold-out) area: AlphaEarth change is not measured here")
    with _lock:
        if _running.get(area) == "running":
            return {"area": area, "running": True}
        _running[area] = "running"

    def work():
        from .analyze.aef_change import compare_area

        try:
            compare_area(area)
            _running.pop(area, None)
        except BaseException as ex:  # noqa: BLE001 - SystemExit from the TEST guard too
            _running[area] = f"failed: {str(ex)[:200]}"

    threading.Thread(target=work, name=f"aef-{area}", daemon=True).start()
    audit.record("alphaearth_compute", request, area)
    return {"area": area, "running": True}


@router.get("/areas/{area}/opera")
def opera_granules(area: str, request: Request, product: str = "dswx-s1", start: str | None = None,
                   end: str | None = None, authorization: str | None = Header(default=None)):
    """NASA OPERA granules over the area (keyless CMR search). Default window: the
    event's first 21 days. Downloads need an Earthdata Login (collect/opera.py)."""
    from datetime import date, timedelta

    from .api import _bbox
    from .collect import opera
    from .collect.base import SourceUnavailable

    _responder(request, authorization)
    fc = _load(area)
    if product not in opera.PRODUCTS:
        raise HTTPException(400, f"product must be one of {sorted(opera.PRODUCTS)}")
    box = _bbox(_area(area))
    if not box:
        raise HTTPException(409, "area too small to publish a search box")
    begin = ((fc.get("properties") or {}).get("event") or {}).get("incident_begin")
    try:
        d0 = date.fromisoformat(start[:10] if start else (begin or (date.today() - timedelta(days=30)).isoformat()))
        d1 = date.fromisoformat(end[:10]) if end else d0 + timedelta(days=21)
    except ValueError as ex:
        raise HTTPException(400, "start and end are ISO dates") from ex
    try:
        grans = opera.search(product, tuple(box), f"{d0}T00:00:00Z", f"{d1}T23:59:59Z")
    except (SourceUnavailable, OSError, ValueError) as ex:
        raise HTTPException(502, str(ex)) from ex
    ok, why = opera.configured()
    return {"area": area, "product": product, "title": opera.PRODUCTS[product]["title"],
            "window": [d0.isoformat(), d1.isoformat()], "granules": grans, "download_configured": ok,
            "download_note": why or "Earthdata Login configured", "license": opera.LICENSE,
            "role": "scaffold: listed for analysts, not used in any damage level"}
