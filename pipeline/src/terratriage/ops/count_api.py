"""Damage counts (survey.py).

  GET  /ops/count                    county counts, newest first (totals only)
  POST /ops/count/preview            how many homes a list, place or area holds
  POST /ops/count                    draw a count
  GET  /ops/count/{id}               the number, the waves and (when allowed) the visit list
  GET  /ops/count/{id}/homes         every home on the list, as points for the map
  POST /ops/count/{id}/wave          send the next wave out
  POST /ops/count/{id}/visits        what crews found (safe to send twice)
  POST /ops/count/{id}/import        results from Survey123, CrisisTrack or a spreadsheet (CSV)
  GET  /ops/count/{id}/list.html     the visit list on paper, one crew or all
  GET  /ops/count/{id}/cards.html    a drill's damage cards
  POST /ops/count/{id}/close         close the wave and work out the number
  POST /ops/count/{id}/finish
  GET  /ops/count/{id}/sheet.html    the printable statement
  GET  /ops/count/{id}/export.zip    statement, visits, plan and log

A count made with a key is a county record: only key holders can change it or
see single homes. One made without a key (open server) is practice: whoever has
its link can use it, and it is never listed. A drill is always practice.
"""
from __future__ import annotations

import logging
from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from . import audit, crewsheet, guard, survey
from .auth import PUBLIC, principal, require

router = APIRouter(prefix="/ops/count")
ANY = ("admin", "inspector", "viewer")
WORK = ("admin", "inspector")
CID = r"^[0-9a-f]{32}$"


class Source(BaseModel):
    kind: Literal["area", "place", "list"]
    area: str | None = Field(default=None, pattern=r"^[a-z0-9_]{1,40}$")
    lon: float | None = Field(default=None, ge=-180, le=180)
    lat: float | None = Field(default=None, ge=-90, le=90)
    miles: float | None = Field(default=None, ge=0.1, le=5)
    label: str | None = Field(default=None, max_length=120)
    csv: str | None = Field(default=None, max_length=4_000_000)


class NewCount(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    source: Source
    drill: Literal["flood", "wind"] | None = None


class Wave(BaseModel):
    crews: int = Field(default=1, ge=1, le=20)


class Visit(BaseModel):
    id: str = Field(pattern=r"^[0-9a-fA-F-]{8,64}$")
    home: str = Field(min_length=1, max_length=64)
    level: Literal["no_damage", "affected", "minor", "major", "destroyed", "cannot_tell", "unreached"]
    at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$")
    photo: str | None = Field(default=None, pattern=r"^[0-9a-fA-F-]{8,64}$")


class Visits(BaseModel):
    visits: list[Visit] = Field(min_length=1, max_length=200)


class Import(BaseModel):
    csv: str = Field(min_length=1, max_length=8_000_000)
    columns: dict[str, str] | None = Field(default=None, max_length=12)
    levels: dict[str, str] | None = Field(default=None, max_length=60)
    event: str | None = Field(default=None, max_length=300)
    older: bool = False
    picks: dict[str, str] | None = Field(default=None, max_length=5000)
    save: bool = False


def _source(s: Source) -> dict[str, Any]:
    d = {k: v for k, v in s.model_dump().items() if v is not None}
    need = {"area": ("area",), "place": ("lon", "lat", "miles"), "list": ("csv",)}[s.kind]
    if any(k not in d for k in need):
        raise HTTPException(400, f"a {s.kind} count needs {', '.join(need)}")
    return {k: v for k, v in d.items() if k in ("kind", "label", *need)}


def _doc(cid: str) -> dict[str, Any]:
    try:
        return survey.load(cid)
    except KeyError:
        raise HTTPException(404, "no such count") from None


def _worker(cid: str, authorization: str | None) -> str:
    """Who is changing this count. A county count needs a real key."""
    doc = _doc(cid)
    if doc["example"]:
        raise HTTPException(409, "this is a replay of a past disaster; start your own count to try it")
    official = doc["official"]
    return require(authorization, WORK, keyed=official).name


def _sees_homes(cid: str, authorization: str | None) -> bool:
    doc = _doc(cid)
    return not (doc["official"] or doc["example"]) or require(authorization, ANY) is not PUBLIC


def _run(fn, *a, **k):
    try:
        return fn(*a, **k)
    except ValueError as ex:
        raise HTTPException(409, str(ex)) from None
    except OSError as ex:                             # nothing was half written: the phone keeps it and tries again
        logging.getLogger("ncr").error("count store: %s", ex)
        raise HTTPException(507, "the server could not save this; it will be tried again") from None


@router.get("")
def counts(authorization: str | None = Header(default=None)):
    require(authorization, ANY)
    return survey.listing()


@router.post("/preview")
def preview(body: Source, authorization: str | None = Header(default=None)):
    require(authorization, WORK)
    return _run(survey.preview, _source(body))


@router.post("")
def create(body: NewCount, request: Request, authorization: str | None = Header(default=None)):
    p = require(authorization, WORK)
    if p is PUBLIC:
        guard.public_daily(request, "count")
    doc = _run(survey.create, body.name, _source(body.source), p.name, p is not PUBLIC, drill=body.drill)
    audit.record("count_drawn", request, body.source.area, by=p.name, count=doc["id"], homes=len(doc["homes"]),
                 fingerprint=doc["plan"]["fingerprint"])
    return survey.state(doc["id"], homes=True)


@router.get("/{cid}")
def one(cid: str, authorization: str | None = Header(default=None)):
    require(authorization, ANY)
    return survey.state(cid, homes=_sees_homes(cid, authorization))


@router.get("/{cid}/homes")
def homes(cid: str, authorization: str | None = Header(default=None)):
    require(authorization, ANY)
    if not _sees_homes(cid, authorization):
        raise HTTPException(401, "sign in with your NC Recon key")
    return survey.points(cid)


@router.post("/{cid}/wave")
def wave(cid: str, body: Wave, request: Request, authorization: str | None = Header(default=None)):
    by = _worker(cid, authorization)
    _run(survey.open_wave, cid, by, body.crews)
    audit.record("count_wave", request, None, by=by, count=cid)
    return survey.state(cid, homes=True)


@router.post("/{cid}/visits")
def visits(cid: str, body: Visits, request: Request, authorization: str | None = Header(default=None)):
    by = _worker(cid, authorization)
    if principal(authorization) is None:
        guard.public_daily(request, "visit")
    n = _run(survey.add_visits, cid, [v.model_dump() for v in body.visits], by)
    return {"taken": n}


@router.post("/{cid}/import")
def load_file(cid: str, body: Import, request: Request, authorization: str | None = Header(default=None)):
    by = _worker(cid, authorization)
    if principal(authorization) is None and body.save:
        guard.public_daily(request, "visit")
    out = _run(survey.load_file, cid, by, body.csv, body.save, col=body.columns, levels=body.levels, event=body.event,
               older=body.older, picks=body.picks)
    if body.save:
        audit.record("count_import", request, None, by=by, count=cid, records=out["records"], new=out["new"], changed=out["changed"])
        out["state"] = survey.state(cid, homes=True)
    return out


@router.get("/{cid}/list.html")
def crew_list(cid: str, crew: int | None = None, authorization: str | None = Header(default=None)):
    return _homes_page(cid, authorization, crewsheet.crew_list, cid, crew)


@router.get("/{cid}/cards.html")
def cards(cid: str, authorization: str | None = Header(default=None)):
    return _homes_page(cid, authorization, crewsheet.cards, cid)


def _homes_page(cid: str, authorization: str | None, fn, *a):
    if not _sees_homes(cid, authorization):
        raise HTTPException(401, "sign in with your NC Recon key")
    require(authorization, ANY)
    return HTMLResponse(_run(fn, *a), headers={"Cache-Control": "no-store"})


@router.post("/{cid}/close")
def close(cid: str, request: Request, authorization: str | None = Header(default=None)):
    by = _worker(cid, authorization)
    _run(survey.close_wave, cid, by)
    st = survey.state(cid, homes=True)
    k = st["looks"][-1]
    audit.record("count_stated", request, None, by=by, count=cid, low=k["low"], high=k["high"], estimate=k["estimate"])
    return st


@router.post("/{cid}/finish")
def finish(cid: str, request: Request, authorization: str | None = Header(default=None)):
    by = _worker(cid, authorization)
    _run(survey.finish, cid, by)
    audit.record("count_finished", request, None, by=by, count=cid)
    return survey.state(cid, homes=True)


@router.get("/{cid}/sheet.html")
def sheet(cid: str, authorization: str | None = Header(default=None)):
    require(authorization, ANY)
    _doc(cid)
    return HTMLResponse(_run(survey.sheet_html, cid), headers={"Cache-Control": "no-store"})


@router.get("/{cid}/export.zip")
def export(cid: str, request: Request, authorization: str | None = Header(default=None)):
    if not _sees_homes(cid, authorization):
        raise HTTPException(401, "sign in with your NC Recon key")
    require(authorization, ANY)
    data = _run(survey.export_zip, cid)
    audit.record("count_export", request, None, count=cid)
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="ncrecon-count-{cid[:8]}.zip"', "Cache-Control": "no-store"})
