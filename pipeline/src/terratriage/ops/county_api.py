"""County routes: people and keys, the baseline, field reports, recovery.

  GET  /ops/me                                   who this key belongs to
  GET  /ops/keys                                 list keys (admin)
  POST /ops/keys                                 issue a key, shown once (admin)
  POST /ops/keys/{id}/revoke                     (admin)

  GET  /ops/baseline                             counties with a baseline (aggregate)
  GET  /ops/baseline/{fips}                      one county (aggregate)
  POST /ops/baseline                             build one from NSI (admin)

  GET  /ops/field/nearby?lon=&lat=               known buildings near a point
  POST /ops/field/suggest                        Claude's suggested level for a photo
  POST /ops/field/reports                        file a report (inspector, admin)
  POST /ops/field/public                         a resident's report (when NCR_FIELD_PUBLIC=1)
  GET  /ops/field/reports?area=&county=&status=  reports, newest first
  GET  /ops/field/photo/{id}.jpg[?thumb=1]       a report's photo
  POST /ops/field/reports/{id}/review            confirm or correct a level (inspector, admin)
  GET  /ops/field/summary?area=&county=          counts and losses from confirmed reports
  GET  /ops/field/referrals.csv?area=&county=&remote=  volunteer referral list (inspector, admin)

  GET  /ops/recovery                             incidents
  GET  /ops/recovery/{incident}                  loads, projects and totals
  POST /ops/recovery/{incident}/{load|project}   add (loads: inspector, admin; projects: admin)
  POST /ops/recovery/{incident}/{kind}/{id}      update (same roles)
  POST /ops/recovery/{incident}/{kind}/{id}/void (admin)
  GET  /ops/recovery/{incident}/export.xlsx

Everything here that shows a photo, a name, a note or one building uses the
strict check (`auth.require`), which public read never opens.
"""
from __future__ import annotations

import os
import tempfile
from typing import Any

from fastapi import APIRouter, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import audit, baseline, field, field_ai, guard, keys, recovery
from .disseminate import referrals
from .auth import PUBLIC, require

router = APIRouter(prefix="/ops")
ANY = ("admin", "inspector", "viewer")
WORK = ("admin", "inspector")
ADMIN = ("admin",)


async def _read_upload(photo: UploadFile) -> bytes:
    data = await photo.read(field.MAX_BYTES + 1)
    if len(data) > field.MAX_BYTES:
        raise HTTPException(413, "the photo is larger than 15 MB")
    return data


# --------------------------------------------------------------------------- #
# people
# --------------------------------------------------------------------------- #
@router.get("/me")
def me(authorization: str | None = Header(default=None)):
    from .auth import open_access

    p = require(authorization, ANY)
    return {"name": p.name, "role": p.role, "key_id": p.key_id, "open": open_access(), "keyed": p is not PUBLIC}


class NewKey(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    role: str = Field(pattern="^(admin|inspector|viewer)$")
    county: str | None = Field(default=None, max_length=60)


@router.get("/keys")
def list_keys(authorization: str | None = Header(default=None)):
    require(authorization, ADMIN, keyed=True)
    return keys.list_keys()


@router.post("/keys")
def new_key(body: NewKey, request: Request, authorization: str | None = Header(default=None)):
    p = require(authorization, ADMIN, keyed=True)
    try:
        row, secret = keys.create(body.name, body.role, body.county, created_by=p.name)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    audit.record("key_issued", request, None, by=p.name, key_id=row["id"], role=row["role"])
    return {**row, "key": secret}


@router.post("/keys/{key_id}/revoke")
def revoke_key(key_id: str, request: Request, authorization: str | None = Header(default=None)):
    p = require(authorization, ADMIN, keyed=True)
    try:
        row = keys.revoke(key_id)
    except KeyError:
        raise HTTPException(404, "no such key") from None
    audit.record("key_revoked", request, None, by=p.name, key_id=key_id)
    return row


# --------------------------------------------------------------------------- #
# baseline
# --------------------------------------------------------------------------- #
class NewBaseline(BaseModel):
    fips: str = Field(pattern=r"^\d{5}$")


@router.get("/baseline")
def baselines(authorization: str | None = Header(default=None)):
    require(authorization, ANY)
    return baseline.list_counties()


@router.get("/baseline/{fips}")
def baseline_one(fips: str, authorization: str | None = Header(default=None)):
    require(authorization, ANY)
    try:
        return baseline.summary(fips)
    except FileNotFoundError:
        raise HTTPException(404, "no baseline for that county yet") from None


@router.post("/baseline")
def baseline_build(body: NewBaseline, request: Request, authorization: str | None = Header(default=None)):
    p = require(authorization, ADMIN)
    if p is PUBLIC:
        guard.public_daily(request, "baseline")
    try:
        s = baseline.build(body.fips)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    except Exception as e:  # noqa: BLE001  NSI down or slow: say so plainly
        raise HTTPException(502, f"the structure inventory did not answer ({type(e).__name__}); try again later") from None
    audit.record("baseline_built", request, None, by=p.name, fips=body.fips)
    return s


# --------------------------------------------------------------------------- #
# field
# --------------------------------------------------------------------------- #
@router.get("/field/nearby")
def field_nearby(lon: float = Query(ge=-180, le=180), lat: float = Query(ge=-90, le=90),
                 limit: int = Query(default=8, ge=1, le=20), authorization: str | None = Header(default=None)):
    require(authorization, ANY)
    out = []
    for b in field.nearby(lon, lat, limit=limit):
        out.append({k: b.get(k) for k in ("kind", "area", "ncr_id", "fd_id", "county_fips", "lon", "lat",
                                          "level", "occupancy", "distance_m")})
    return {"buildings": out, "ai": field_ai.status()[0]}


@router.post("/field/suggest")
async def field_suggest(request: Request, photo: UploadFile = File(...), authorization: str | None = Header(default=None)):
    if require(authorization, WORK) is PUBLIC:
        guard.public_daily(request, "ai")
    try:
        jpeg, _, _ = field.clean_photo(await _read_upload(photo))
    except field.BadPhoto as e:
        raise HTTPException(400, str(e)) from None
    return field_ai.suggest(jpeg)


def _float(v: str | None) -> float | None:
    if v in (None, ""):
        return None
    try:
        return float(v)
    except ValueError:
        raise HTTPException(400, "location and accuracy are numbers") from None


async def _submit(request: Request, *, source: str, who: str, role: str, photo: UploadFile, rid: str, lon: str,
                  lat: str, level: str, accuracy_m: str | None, notes: str, taken_utc: str | None,
                  area: str | None, ncr_id: str | None, fd_id: str | None,
                  ai_level: str | None, ai_model: str | None) -> tuple[dict[str, Any], bool]:
    data = await _read_upload(photo)
    x, y = _float(lon), _float(lat)
    if x is None or y is None:
        raise HTTPException(400, "a report needs a location")
    fd: Any = None
    if fd_id not in (None, ""):
        try:
            fd = int(fd_id)
        except ValueError:
            fd = None
    ai = {"level": ai_level, "model": ai_model} if ai_level in field.LEVELS else None
    try:
        rep, created = field.submit(rid=rid, photo=data, lon=x, lat=y, level=level, source=source, reporter=who,
                                    role=role, accuracy_m=_float(accuracy_m), notes=notes, taken_utc=taken_utc,
                                    area=area or None, ncr_id=ncr_id or None, fd_id=fd, ai=ai)
    except field.BadPhoto as e:
        raise HTTPException(400, str(e)) from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    if created:
        audit.record("field_report", request, rep.get("area"), by=who, report=rep["id"], level=rep["level"],
                     source=source)
    return rep, created


@router.post("/field/reports")
async def field_report(request: Request, photo: UploadFile = File(...), id: str = Form(...),
                       lon: str = Form(...), lat: str = Form(...), level: str = Form(...),
                       accuracy_m: str | None = Form(default=None), notes: str = Form(default=""),
                       taken_utc: str | None = Form(default=None), area: str | None = Form(default=None),
                       ncr_id: str | None = Form(default=None), fd_id: str | None = Form(default=None),
                       ai_level: str | None = Form(default=None), ai_model: str | None = Form(default=None),
                       authorization: str | None = Header(default=None)):
    p = require(authorization, WORK)
    public = p is PUBLIC
    if public:
        # filed without a key: waits as unconfirmed, and never changes the map or a count by itself
        guard.public_daily(request, "report")
    rep, created = await _submit(request, source="resident" if public else "inspector",
                                 who="public (no key)" if public else p.name, role="public" if public else p.role,
                                 photo=photo, rid=id,
                                 lon=lon, lat=lat, level=level, accuracy_m=accuracy_m, notes=notes,
                                 taken_utc=taken_utc, area=area, ncr_id=ncr_id, fd_id=fd_id,
                                 ai_level=ai_level, ai_model=ai_model)
    return {**rep, "created": created}


@router.post("/field/public")
async def field_public(request: Request, photo: UploadFile = File(...), id: str = Form(...),
                       lon: str = Form(...), lat: str = Form(...), level: str = Form(default=field.CANNOT),
                       notes: str = Form(default=""), taken_utc: str | None = Form(default=None),
                       name: str = Form(default="resident")):
    """A resident's photo. Off unless NCR_FIELD_PUBLIC=1. Kept as
    'unconfirmed' until an inspector confirms it; the answer echoes nothing."""
    if os.environ.get("NCR_FIELD_PUBLIC", "").strip() != "1":
        raise HTTPException(404, "resident reports are not open on this server")
    await _submit(request, source="resident", who=f"resident: {name}"[:60], role="resident", photo=photo, rid=id,
                  lon=lon, lat=lat, level=level, accuracy_m=None, notes=notes, taken_utc=taken_utc,
                  area=None, ncr_id=None, fd_id=None, ai_level=None, ai_model=None)
    return {"received": True}


def _redact(r: dict[str, Any]) -> dict[str, Any]:
    """What an anonymous visitor sees of a report. Anyone can upload anything on
    an open server, and notes and photos can show people and homes, so those
    stay with key holders; the place is rounded to about 100 m, and the
    building it is linked to is left out (its id would give the place away)."""
    hide = ("notes", "reporter", "reviewed_by", "ai", "accuracy_m", "ncr_id", "fd_id", "link_m", "remote_level", "photo_px")
    out = {k: v for k, v in r.items() if k not in hide}
    out.update(lon=round(r["lon"], 3), lat=round(r["lat"], 3), private=True)
    return out


@router.get("/field/reports")
def field_reports(area: str | None = None, county: str | None = Query(default=None, pattern=r"^\d{5}$"),
                  status: str | None = Query(default=None, pattern="^(confirmed|unconfirmed|unrated)$"),
                  limit: int = Query(default=200, ge=1, le=2000), authorization: str | None = Header(default=None)):
    p = require(authorization, ANY)
    rows = field.reports(area=area, county_fips=county, status=status)[:limit]
    return [_redact(r) for r in rows] if p is PUBLIC else rows


@router.get("/field/photo/{rid}.jpg")
def field_photo(rid: str, thumb: int = Query(default=0, ge=0, le=1), authorization: str | None = Header(default=None)):
    require(authorization, ANY, keyed=True)
    p = field.photo_path(rid, thumb=bool(thumb))
    if not p:
        raise HTTPException(404, "no such photo")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


class Review(BaseModel):
    level: str = Field(pattern="^(no_damage|affected|minor|major|destroyed|cannot_tell)$")


@router.post("/field/reports/{rid}/review")
def field_review(rid: str, body: Review, request: Request, authorization: str | None = Header(default=None)):
    p = require(authorization, WORK, keyed=True)
    try:
        rep = field.review(rid, body.level, p.name)
    except KeyError:
        raise HTTPException(404, "no such report") from None
    audit.record("field_review", request, rep.get("area"), by=p.name, report=rid, level=body.level)
    return rep


@router.get("/field/summary")
def field_summary(area: str | None = None, county: str | None = Query(default=None, pattern=r"^\d{5}$"),
                  authorization: str | None = Header(default=None)):
    require(authorization, ANY)
    return field.summary(area=area, county_fips=county)


@router.get("/field/referrals.csv")
def field_referrals(request: Request, area: str | None = None,
                    county: str | None = Query(default=None, pattern=r"^\d{5}$"),
                    remote: int = Query(default=0, ge=0, le=1), authorization: str | None = Header(default=None)):
    """Volunteer referral list for NC VOAD partners (see disseminate/referrals.py).
    It names single homes in need, so an open server still asks for a key."""
    p = require(authorization, WORK, keyed=True)
    if remote and not area:
        raise HTTPException(400, "remote leads need an area")
    rows = referrals.build(area=area, county_fips=county, include_remote=bool(remote))
    audit.record("field_referrals", request, area, by=p.name, county=county, rows=len(rows), remote=bool(remote))
    name = f"ncrecon-referrals-{area or county or 'all'}.csv"
    return Response(referrals.to_csv(rows), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


# --------------------------------------------------------------------------- #
# recovery
# --------------------------------------------------------------------------- #
def _incident(incident: str) -> str:
    if not recovery.valid_incident(incident):
        raise HTTPException(400, "an incident name is lower-case letters, digits, - and _")
    return incident


def _kind(kind: str) -> str:
    if kind not in ("load", "project"):
        raise HTTPException(404, "kind is load or project")
    return kind


@router.get("/recovery")
def recovery_list(authorization: str | None = Header(default=None)):
    require(authorization, ANY)
    return recovery.incidents()


@router.get("/recovery/{incident}")
def recovery_get(incident: str, authorization: str | None = Header(default=None)):
    require(authorization, ANY)
    s = recovery.state(_incident(incident))
    return {"summary": recovery.summary(incident),
            "loads": sorted(s["loads"].values(), key=lambda r: (r["date"], r["created_utc"]), reverse=True),
            "projects": sorted(s["projects"].values(), key=lambda r: (r["category"], r["title"]))}


@router.post("/recovery/{incident}/{kind}")
def recovery_add(incident: str, kind: str, body: dict[str, Any], request: Request,
                 authorization: str | None = Header(default=None)):
    p = require(authorization, WORK if _kind(kind) == "load" else ADMIN)
    if p is PUBLIC:
        guard.public_daily(request, "recovery")
    try:
        rec = recovery.add(_incident(incident), kind, body, p.name)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from None
    audit.record(f"recovery_{kind}", request, None, by=p.name, incident=incident, id=rec["id"])
    return rec


@router.post("/recovery/{incident}/{kind}/{rid}")
def recovery_update(incident: str, kind: str, rid: str, body: dict[str, Any], request: Request,
                    authorization: str | None = Header(default=None)):
    p = require(authorization, WORK if _kind(kind) == "load" else ADMIN)
    try:
        rec = recovery.update(_incident(incident), kind, rid, body, p.name)
    except KeyError:
        raise HTTPException(404, "no such record") from None
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from None
    audit.record(f"recovery_{kind}_update", request, None, by=p.name, incident=incident, id=rid)
    return rec


class Void(BaseModel):
    reason: str = Field(default="", max_length=200)


@router.post("/recovery/{incident}/{kind}/{rid}/void")
def recovery_void(incident: str, kind: str, rid: str, body: Void, request: Request,
                  authorization: str | None = Header(default=None)):
    p = require(authorization, ADMIN, keyed=True)
    try:
        recovery.void(_incident(incident), _kind(kind), rid, p.name, body.reason)
    except KeyError:
        raise HTTPException(404, "no such record") from None
    audit.record(f"recovery_{kind}_void", request, None, by=p.name, incident=incident, id=rid)
    return {"voided": rid}


@router.get("/recovery/{incident}/export.xlsx")
def recovery_export(incident: str, request: Request, authorization: str | None = Header(default=None)):
    p = require(authorization, ANY)
    _incident(incident)
    fd, path = tempfile.mkstemp(suffix=".xlsx")
    os.close(fd)
    recovery.export_xlsx(incident, path)
    audit.record("recovery_export", request, None, by=p.name, incident=incident)
    return FileResponse(path, filename=f"ncrecon-{incident}-recovery.xlsx", background=BackgroundTask(os.remove, path),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
