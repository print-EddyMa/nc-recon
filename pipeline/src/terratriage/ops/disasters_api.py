"""Past disasters (ops/disasters.py). Public records only, so no key.

  GET /ops/disasters?state=NC        every declared disaster in the state, newest first
  GET /ops/disasters?q=sandy         a search over the whole country
  GET /ops/disasters/{number}        one disaster, with FEMA's inspected homes by level
  GET /ops/disasters/{number}/reports  storm reports filed while it happened
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Path, Query

from . import disasters

router = APIRouter(prefix="/ops/disasters", tags=["ops"])


@router.get("")
def disasters_list(state: str = Query("NC", pattern=r"^[A-Z]{2}$"), q: str = Query("", max_length=80)):
    return {"disasters": disasters.search(q) if q.strip() else disasters.listing(state), "source": "OpenFEMA"}


@router.get("/{number}")
def disaster_one(number: int = Path(ge=1, le=9999)):
    d = disasters.detail(number)
    if d is None:
        raise HTTPException(404, "no disaster with that number")
    return d


@router.get("/{number}/reports")
def disaster_reports(number: int = Path(ge=1, le=9999)):
    try:
        r = disasters.storm_reports(number)
    except Exception as ex:  # noqa: BLE001 - the archive is another service
        raise HTTPException(502, "the storm report archive is not answering") from ex
    if r is None:
        raise HTTPException(404, "no disaster with that number")
    return r
