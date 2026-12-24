"""Find a place or a street address (GET /ops/geocode?q=...).

For the new-assessment form and for Field when a phone will not share its
location. The query goes from this server to OpenStreetMap's Nominatim, never
from the visitor's browser, with their usage policy kept: a named User-Agent,
at most one request a second, answers cached, no as-you-type lookups. Results
are (c) OpenStreetMap contributors, ODbL.
"""
from __future__ import annotations

import re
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


# another state is named: its two letters after a comma or before a ZIP code, or its
# name at the end. "12 Oak Ct" and "Rocky Mt" are not Connecticut and Montana, and
# Washington is also a town in Beaufort County.
_ZIP = r"\d{5}(?:-\d{4})?"
_CODES = (r"(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[DEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])")
_NAMES = (r"(?:Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|"
          r"Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|"
          r"Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|Ohio|Oklahoma|Oregon|Pennsylvania|"
          r"Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington DC|Wisconsin|Wyoming)")
_OTHER_STATE = re.compile(rf",\s*{_CODES}(?:\s+{_ZIP})?\s*$|\s{_CODES}\s+{_ZIP}\s*$|(?:,\s*|\s){_NAMES}(?:\s+{_ZIP})?\s*$", re.I)
_GRID = re.compile(r"^\d{1,2}\s*[C-HJ-NP-X]\s*[A-HJ-NP-Z]{2}\s*(?:\d\s*){4,10}$", re.I)


def _grid(q: str) -> list[dict] | None:
    """A US National Grid reference (17S LV 1234 5678) is read here, with nothing sent out."""
    if not _GRID.match(q.strip()):
        return None
    from .geodesy import usng_to_lonlat

    try:
        lon, lat = usng_to_lonlat(q.strip().upper())
    except ValueError:
        return []
    return [{"label": q.strip().upper(), "lon": round(lon, 6), "lat": round(lat, 6), "kind": "grid"}]


def search(q: str) -> list[dict]:
    from .collect.base import http_json

    grid = _grid(q)
    if grid is not None:
        return grid

    global _last
    key = " ".join(q.lower().split())
    with _lock:                          # one at a time: the policy is one request a second
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
        # "200 Main St, Marion" means the one in North Carolina: look here first,
        # and in the rest of the country if that finds nothing or a state is named
        rows = []
        for bounded in ("0",) if _OTHER_STATE.search(q) else ("1", "0"):
            time.sleep(max(0.0, 1.0 - (time.monotonic() - _last)))
            try:
                rows = http_json(URL, params={"q": q, "format": "jsonv2", "addressdetails": "1", "limit": "5",
                                              "countrycodes": "us", "viewbox": "-84.33,36.59,-75.40,33.84",
                                              "bounded": bounded}, timeout=12, retries=1)
            finally:
                _last = time.monotonic()
            if rows:
                break
        rows = rows if isinstance(rows, list) else []
        if not _OTHER_STATE.search(q):       # the box around the state takes in some of its neighbours
            rows = sorted(rows, key=lambda r: (r.get("address") or {}).get("state") != "North Carolina")
        out = []
        for r in rows:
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
