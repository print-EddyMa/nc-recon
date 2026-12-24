"""History-and-benchmark corpus routes. Aggregates only, suppressed below MIN_CELL.

GET /ops/corpus/stats           record counts per source, read from the files on disk
GET /ops/corpus/events          benchmark events (FEMA HGDA observed, CAL FIRE DINS) with level counts
GET /ops/corpus/county/{fips}   past declarations, FEMA inspection levels, NFIP claims for one county
GET /ops/corpus/models          held-out evaluation of the NFIP depth-damage model, if trained here

Reads follow ``auth.check`` (any key, or public read when the deployment turns
it on). Row-level IHP data is never served.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Header, HTTPException, Query

from . import auth
from .corpus import corpus_dir, store

router = APIRouter(prefix="/ops/corpus")


@router.get("/stats")
def corpus_stats(authorization: str | None = Header(default=None)):
    auth.check(authorization)
    s = store.cached_stats()
    if s is None:
        raise HTTPException(404, "corpus not built here yet (run.py corpus-pull, then corpus-build)")
    return s


@router.get("/events")
def corpus_events(limit: int = Query(200, ge=1, le=1000), authorization: str | None = Header(default=None)):
    auth.check(authorization)
    return {"events": store.events(limit)}


@router.get("/county/{fips}")
def corpus_county(fips: str, authorization: str | None = Header(default=None)):
    auth.check(authorization)
    if not (fips.isdigit() and len(fips) == 5):
        raise HTTPException(400, "fips must be 5 digits")
    if store.cached_stats() is None:
        raise HTTPException(404, "corpus not built here yet")
    return store.county_history(fips)


@router.get("/models")
def corpus_models(authorization: str | None = Header(default=None)):
    auth.check(authorization)
    p = corpus_dir() / "models" / "nfip_depth_damage.json"
    return {"nfip_depth_damage": json.loads(p.read_text()) if p.exists() else None}
