"""Find a place or a street address (GET /ops/geocode?q=...).

For the new-assessment form and for Field when a phone will not share its
location. The query goes from this server to OpenStreetMap's Nominatim, never
from the visitor's browser, with their usage policy kept: a named User-Agent,
at most one request a second, answers cached, no as-you-type lookups. Results
are (c) OpenStreetMap contributors, ODbL.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict

from fastapi import APIRouter, Header, HTTPException, Query

from .auth import require

router = APIRouter(prefix="/ops", tags=["ops"])
URL = "https://nominatim.openstreetmap.org/search"
_cache: OrderedDict[str, list[dict]] = OrderedDict()
_lock = threading.Lock()
_last = 0.0


def _short(r: dict) -> str:
    a = r.get("address") or {}
    street = " ".join(x for x in (a.get("house_number"), a.get("road")) if x)
    town = next((a[k] for k in ("city", "town", "village", "hamlet", "suburb", "municipality") if a.get(k)), "")
    first = street or r.get("name") or town
    out: list[str] = []
    for x in (first, town, a.get("county"), a.get("state")):
        if x and x not in out:
            out.append(x)
    return ", ".join(out) or str(r.get("display_name") or "")[:120]


def search(q: str) -> list[dict]:
    from .collect.base import http_json

    global _last
    key = " ".join(q.lower().split())
    with _lock:                          # one at a time: the policy is one request a second
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
        time.sleep(max(0.0, 1.0 - (time.monotonic() - _last)))
        try:
            rows = http_json(URL, params={"q": q, "format": "jsonv2", "addressdetails": "1", "limit": "5",
                                          "countrycodes": "us", "viewbox": "-84.33,36.59,-75.40,33.84"},
                             timeout=12, retries=1)
        finally:
            _last = time.monotonic()
        out = []
        for r in rows if isinstance(rows, list) else []:
            try:
                out.append({"label": _short(r), "lon": round(float(r["lon"]), 6), "lat": round(float(r["lat"]), 6),
                            "kind": r.get("addresstype") or r.get("type") or ""})
            except (KeyError, TypeError, ValueError):
                continue
        _cache[key] = out
        while len(_cache) > 500:
            _cache.popitem(last=False)
        return out


@router.get("/geocode")
def geocode(q: str = Query(min_length=3, max_length=120), authorization: str | None = Header(default=None)):
    require(authorization)
    try:
        return {"results": search(q), "credit": "OpenStreetMap contributors"}
    except Exception as e:  # noqa: BLE001 - a failed lookup is an answer, not a crash
        raise HTTPException(502, "the address search is not answering; pick the place on the map instead") from e
