"""Live "watch floor" feeds for the Conditions map, composed on the server so
the browser only ever talks to this origin (no CORS gaps, one polite
User-Agent, short caches in front of rate-limited upstreams):

* NWS active alerts for NC, with zone geometry filled in for the alerts the
  API sends without a polygon (zone shapes cached on disk for 30 days).
* WPC Excessive Rainfall Outlook, days 1 to 3, clipped to NC.
* FAA temporary flight restrictions touching NC (drone flights must check).
* Aircraft near a point, from adsb.lol (ODbL), trimmed to what a watch officer
  needs: flight, type, category, altitude, speed, heading. Helicopters and
  emergency squawks are flagged. No registration or owner fields.
* NASA FIRMS VIIRS fire detections from the past 24 hours (keyless CSVs).
* NCDOT DriveNC camera stills, relayed one at a time (cached 60 s).

Fixed upstream URLs only; the only client inputs are a point (clamped to NC)
and a numeric camera id. Output matches the web's NCPointFC / NCGeomFC.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .. import OPS_CACHE
from ..geodesy import NC_BBOX
from .base import USER_AGENT, Connector, SchemaError, http_json, parse_utc

NWS_ALERTS = "https://api.weather.gov/alerts/active"
NWS_SEVERITY = {"Extreme": 3, "Severe": 3, "Moderate": 2, "Minor": 1, "Unknown": 1}
NWS_PRIORITY = re.compile(r"flood|red flag|fire|hurricane|tropical|tornado|storm surge", re.I)
ZONE_TTL_S = 30 * 86400
ZONE_FETCH_MAX = 120          # zone shapes fetched per refresh (a statewide winter alert lists ~50)

# WPC Excessive Rainfall Outlook on NOAA's public map services: layers 0..4 are
# days 1..5; fields product, valid_time, outlook, issue_time, start_time,
# end_time, dn. Checked 2026-12-08 (empty that day: no rainfall risk anywhere).
WPC_ERO = "https://mapservices.weather.noaa.gov/vector/rest/services/hazards/wpc_precip_hazards/MapServer/{layer}/query"
ERO_RISK = {"marginal": 1, "slight": 2, "moderate": 3, "high": 3}
ERO_LABEL = {1: "Marginal", 2: "Slight", 3: "Moderate", 4: "High"}

# FAA TFR list (JSON) and the shapes behind it (GeoServer WFS). The WFS returns
# exactly the active NOTAMs (63 of 63 matched on 2026-12-08), keyed
# "6/1756-1-FDC-F"; the list carries type and plain-language description.
FAA_TFR_LIST = "https://tfr.faa.gov/tfrapi/exportTfrList"
FAA_TFR_WFS = "https://tfr.faa.gov/geoserver/TFR/ows"
FAA_TFR_WFS_PARAMS = {"service": "WFS", "version": "1.1.0", "request": "GetFeature", "typeName": "TFR:V_TFR_LOC",
                      "maxFeatures": 1000, "outputFormat": "application/json", "srsname": "EPSG:4326"}

# adsb.lol re-api: aircraft within `dist` nautical miles of a point. Open data
# under ODbL 1.0 (stated in adsblol/globe_history); rate limits are dynamic and
# an API key may become required, so responses are cached and the radius capped.
ADSB = "https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/{nm}"
ADSB_TTL_S = 12.0
ADSB_MAX_NM = 60
EMERGENCY_SQUAWK = {"7500": "hijack", "7600": "radio failure", "7700": "general emergency"}

# FIRMS keyless 24 h CSVs (VIIRS 375 m). S-NPP's file was header-only on
# 2026-12-08, so NOAA-20 and NOAA-21 are read.
FIRMS_CSVS = {
    "NOAA-20": "https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-20-viirs-c2/csv/J1_VIIRS_C2_USA_contiguous_and_Hawaii_24h.csv",
    "NOAA-21": "https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-21-viirs-c2/csv/J2_VIIRS_C2_USA_contiguous_and_Hawaii_24h.csv",
}

DRIVENC_STILL = "https://www.drivenc.gov/map/Cctv/{cam}"
CAMERA_TTL_S = 60.0
_CAM_RE = re.compile(r"^\d{1,7}$")


def _now_ms() -> int:
    return int(time.time() * 1000)


def _fc(feats: list[dict], **extra) -> dict:
    return {"type": "FeatureCollection", "generated": _now_ms(), "features": feats, **extra}


def _near_nc(lon: float, lat: float, pad: float = 0.3) -> bool:
    w, s, e, n = NC_BBOX
    return w - pad <= lon <= e + pad and s - pad <= lat <= n + pad


def _bbox_hits_nc(geom: dict | None, pad: float = 0.3) -> bool:
    if not geom:
        return False
    xs: list[float] = []
    ys: list[float] = []

    def walk(c):
        if c and isinstance(c[0], (int, float)):
            xs.append(c[0])
            ys.append(c[1])
        else:
            for x in c or []:
                walk(x)

    walk(geom.get("coordinates"))
    if not xs:
        return False
    w, s, e, n = NC_BBOX
    return not (max(xs) < w - pad or min(xs) > e + pad or max(ys) < s - pad or min(ys) > n + pad)


def _http_bytes(url: str, timeout: float = 30, retries: int = 2) -> bytes:
    last: Exception | None = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed upstreams)
                return r.read()
        except Exception as ex:  # noqa: BLE001
            last = ex
            time.sleep(1.0 * (i + 1))
    raise last or RuntimeError(url)


def _ms(s: str | None) -> int | None:
    d = parse_utc(s) if s else None
    return int(d.timestamp() * 1000) if d else None


# --------------------------------------------------------------------------- #
# NWS alerts
# --------------------------------------------------------------------------- #
def _zone_dir() -> str:
    d = os.path.join(OPS_CACHE, "nws_zones")
    os.makedirs(d, exist_ok=True)
    return d


_ZONE_RE = re.compile(r"^https://api\.weather\.gov/zones/(county|forecast|fire|public|offshore|coastal)/([A-Z]{2}[CZ]\d{3})$")


def zone_geometry(url: str) -> dict | None:
    """Geometry of an NWS zone (cached on disk). Only api.weather.gov zone URLs
    of the documented shape are fetched."""
    m = _ZONE_RE.match(url or "")
    if not m:
        return None
    path = os.path.join(_zone_dir(), f"{m.group(1)}_{m.group(2)}.json")
    try:
        if time.time() - os.path.getmtime(path) < ZONE_TTL_S:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
    except OSError:
        pass
    d = http_json(url, timeout=30, retries=2, headers={"Accept": "application/geo+json"})
    geom = d.get("geometry") if isinstance(d, dict) else None
    if not geom:
        return None
    try:  # zones are drawn at statewide scale: simplify before caching
        from shapely.geometry import mapping, shape

        geom = mapping(shape(geom).simplify(0.003, preserve_topology=True))
        geom = json.loads(json.dumps(geom))  # tuples -> lists
    except Exception:  # noqa: BLE001
        pass
    with open(f"{path}.tmp", "w", encoding="utf-8") as fh:
        json.dump(geom, fh)
    os.replace(f"{path}.tmp", path)
    return geom


def _merge(geoms: list[dict]) -> dict | None:
    polys: list = []
    for g in geoms:
        if g["type"] == "Polygon":
            polys.append(g["coordinates"])
        elif g["type"] == "MultiPolygon":
            polys.extend(g["coordinates"])
    if not polys:
        return None
    return {"type": "MultiPolygon", "coordinates": polys} if len(polys) > 1 else {"type": "Polygon", "coordinates": polys[0]}


def _where_until(p: dict) -> str:
    """Counties and end time. The NWS headline only repeats the event name and
    says when the alert was issued, not where it applies."""
    parts = [a.strip() for a in str(p.get("areaDesc") or "").split(";") if a.strip()]
    # a watch can cover several states; the zone codes run in the same order as the names
    codes = (p.get("geocode") or {}).get("UGC") or []
    if len(codes) == len(parts):
        parts = [a for a, c in zip(parts, codes) if str(c).startswith("NC")] or parts
    nc = [a[:-4] for a in parts if a.endswith(", NC")] or parts
    where = ", ".join(nc[:5]) + (f" and {len(nc) - 5} more" if len(nc) > 5 else "")
    ms = _ms(p.get("ends")) or _ms(p.get("expires"))
    if not ms:
        return where
    t = datetime.fromtimestamp(ms / 1000, ZoneInfo("America/New_York"))
    hour = f"{t.hour % 12 or 12}{f':{t.minute:02d}' if t.minute else ''} {'AM' if t.hour < 12 else 'PM'}"
    day = "" if t.date() == datetime.now(ZoneInfo("America/New_York")).date() else f"{t:%b} {t.day}, "
    return f"{where} \u00b7 until {day}{hour}"


def nws_alerts() -> dict:
    d = http_json(NWS_ALERTS, params={"area": "NC"}, timeout=30, headers={"Accept": "application/geo+json"})
    if not isinstance(d, dict) or not isinstance(d.get("features"), list):
        raise SchemaError("NWS alerts: no features array")
    raw = d["features"]
    need = sorted({z for f in raw if not f.get("geometry")
                   for z in ((f.get("properties") or {}).get("affectedZones") or [])})[:ZONE_FETCH_MAX]
    zones: dict[str, dict | None] = {}
    if need:
        def one(u):
            try:
                return u, zone_geometry(u)
            except Exception:  # noqa: BLE001 - one missing zone must not drop the feed
                return u, None

        with ThreadPoolExecutor(max_workers=6) as ex:
            zones = dict(ex.map(one, need))
    feats = []
    zone_filled = 0
    for i, f in enumerate(raw):
        p = f.get("properties") or {}
        geom = f.get("geometry")
        from_zones = False
        if not geom:
            geom = _merge([g for z in (p.get("affectedZones") or []) if (g := zones.get(z))])
            from_zones = geom is not None
        if not geom:
            continue
        zone_filled += from_zones
        event = str(p.get("event") or "Alert")
        sev = NWS_SEVERITY.get(str(p.get("severity") or "Unknown"), 1)
        if NWS_PRIORITY.search(event):
            sev = max(sev, 2)
        aid = str(f.get("id") or p.get("id") or f"idx{i}")
        feats.append({"type": "Feature", "geometry": geom, "properties": {
            "id": f"nws-{aid}", "layer": "alert", "title": event,
            "detail": _where_until(p),
            "severity": sev, "category": str(p.get("severity") or "Unknown"),
            "url": aid if aid.startswith("https://") else "https://alerts.weather.gov/",
            "time": _ms(p.get("effective")), "expires": _ms(p.get("expires")),
            "area": str(p.get("areaDesc") or ""), "urgency": p.get("urgency"),
            "geometry_from": "zones" if from_zones else "polygon"}})
    feats.sort(key=lambda x: -x["properties"]["severity"])
    return _fc(feats, updated=d.get("updated"), zone_filled=zone_filled)


# --------------------------------------------------------------------------- #
# WPC Excessive Rainfall Outlook
# --------------------------------------------------------------------------- #
def _ero_level(props: dict) -> int:
    word = str(props.get("outlook") or "").strip().split(" ")[0].lower()
    if word in ERO_RISK:
        return {"marginal": 1, "slight": 2, "moderate": 3, "high": 4}[word]
    dn = props.get("dn")
    return int(dn) if isinstance(dn, (int, float)) and 1 <= dn <= 4 else 1


def wpc_ero(days: int = 3) -> dict:
    w, s, e, n = NC_BBOX
    feats = []
    for day in range(1, days + 1):
        d = http_json(WPC_ERO.format(layer=day - 1), params={
            "where": "1=1", "outFields": "product,valid_time,outlook,start_time,end_time,dn",
            "geometry": f"{w},{s},{e},{n}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects", "outSR": 4326, "f": "geojson"}, timeout=30)
        if not isinstance(d, dict) or not isinstance(d.get("features"), list):
            raise SchemaError(f"WPC ERO day {day}: no features array")
        for j, f in enumerate(d["features"]):
            p = f.get("properties") or {}
            lvl = _ero_level(p)
            label = ERO_LABEL[lvl]
            feats.append({"type": "Feature", "geometry": f.get("geometry"), "properties": {
                "id": f"ero-d{day}-{p.get('objectid', j)}", "layer": "ero",
                "title": f"Excessive rain day {day}: {label}",
                "detail": f"{p.get('outlook') or label} risk of rain exceeding flash flood guidance"
                          + (f", valid {p['valid_time']}" if p.get("valid_time") else ""),
                "severity": min(3, lvl), "category": label, "value": f"day {day}", "day": day,
                "url": "https://www.wpc.ncep.noaa.gov/qpf/excessive_rainfall_outlook_ero.php"}})
    # day 1 drawn last (on top)
    feats.sort(key=lambda x: (-x["properties"]["day"], x["properties"]["severity"]))
    return _fc(feats)


# --------------------------------------------------------------------------- #
# FAA TFRs
# --------------------------------------------------------------------------- #
def faa_tfrs() -> dict:
    lst = http_json(FAA_TFR_LIST, timeout=30)
    if not isinstance(lst, list):
        raise SchemaError("FAA TFR list: not a list")
    meta = {str(x.get("notam_id")): x for x in lst if isinstance(x, dict)}
    wfs = http_json(FAA_TFR_WFS, params=FAA_TFR_WFS_PARAMS, timeout=40)
    if not isinstance(wfs, dict) or not isinstance(wfs.get("features"), list):
        raise SchemaError("FAA TFR shapes: no features array")
    feats = []
    seen: dict[str, int] = {}
    for f in wfs["features"]:
        p = f.get("properties") or {}
        notam = str(p.get("NOTAM_KEY") or "").split("-")[0]
        m = meta.get(notam)
        if not notam or m is None:          # shape of a NOTAM no longer on the active list
            continue
        if not (_bbox_hits_nc(f.get("geometry")) or m.get("state") == "NC"):
            continue
        k = seen[notam] = seen.get(notam, 0) + 1
        kind = str(m.get("type") or p.get("LEGAL") or "TFR")
        feats.append({"type": "Feature", "geometry": f.get("geometry"), "properties": {
            "id": f"tfr-{notam}-{k}", "layer": "tfr", "title": f"TFR {notam} · {kind.title()}",
            "detail": str(m.get("description") or p.get("TITLE") or ""),
            "severity": 3 if kind.upper() in ("SECURITY", "VIP", "HAZARDS") else 2,
            "category": kind, "value": notam,
            "url": f"https://tfr.faa.gov/tfr3/?page=detail_{notam.replace('/', '_')}"}})
    return _fc(feats, active_national=len(meta))


# --------------------------------------------------------------------------- #
# Aircraft (adsb.lol)
# --------------------------------------------------------------------------- #
_AC_CACHE: dict[tuple, tuple[float, dict]] = {}
_AC_LOCK = threading.Lock()


def _ac_props(a: dict) -> dict | None:
    lat, lon = a.get("lat"), a.get("lon")
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return None
    seen = a.get("seen_pos", a.get("seen", 0)) or 0
    if isinstance(seen, (int, float)) and seen > 60:
        return None
    alt = a.get("alt_baro")
    ground = alt == "ground"
    alt_ft = None if ground or not isinstance(alt, (int, float)) else int(alt)
    cat = str(a.get("category") or "")
    sq = str(a.get("squawk") or "")
    emerg = a.get("emergency") if a.get("emergency") not in (None, "none") else EMERGENCY_SQUAWK.get(sq)
    heli = cat == "A7"
    flight = (a.get("flight") or "").strip()
    typ = (a.get("t") or "").strip()
    title = flight or (f"{typ} aircraft" if typ else "Aircraft")
    track = a.get("track", a.get("true_heading"))
    gs = a.get("gs")
    bits = [typ, "helicopter" if heli else None,
            "on ground" if ground else (f"{alt_ft:,} ft" if alt_ft is not None else None),
            f"{int(gs)} kt" if isinstance(gs, (int, float)) else None]
    return {"id": f"ac-{a.get('hex')}", "layer": "aircraft", "title": title,
            "detail": " · ".join(b for b in bits if b) + (f" · EMERGENCY ({emerg})" if emerg else ""),
            "severity": 3 if emerg else (2 if heli else 0),
            "category": "Helicopter" if heli else ("Emergency" if emerg else "Aircraft"),
            "value": "ground" if ground else (f"{alt_ft:,} ft" if alt_ft is not None else ""),
            "type": typ or None, "cat": cat or None, "alt_ft": alt_ft, "ground": ground,
            "gs_kt": round(gs) if isinstance(gs, (int, float)) else None,
            "track": round(track) if isinstance(track, (int, float)) else None,
            "heli": heli, "emergency": emerg or None, "_pos": [round(lon, 5), round(lat, 5)]}


def aircraft(lat: float, lon: float, nm: float = 40) -> dict:
    """Aircraft within `nm` (capped) of a point inside or near NC. Cached by a
    0.1 degree grid cell, so many viewers of one area cost one upstream call."""
    try:
        lat, lon, nm = float(lat), float(lon), float(nm)
    except (TypeError, ValueError) as ex:
        raise ValueError("lat, lon and nm must be numbers") from ex
    if not _near_nc(lon, lat, pad=1.0):
        raise ValueError("point outside North Carolina")
    nm = max(5, min(ADSB_MAX_NM, int(round(nm))))
    key = (round(lat, 1), round(lon, 1), nm)
    with _AC_LOCK:
        hit = _AC_CACHE.get(key)
        if hit and time.time() - hit[0] < ADSB_TTL_S:
            return hit[1]
    d = http_json(ADSB.format(lat=key[0], lon=key[1], nm=nm), timeout=15, retries=1)
    if not isinstance(d, dict) or not isinstance(d.get("ac"), list):
        raise SchemaError("adsb.lol: no ac array")
    feats = []
    for a in d["ac"]:
        p = _ac_props(a) if isinstance(a, dict) else None
        if p:
            pos = p.pop("_pos")
            feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": pos}, "properties": p})
    feats.sort(key=lambda x: x["properties"]["severity"])
    out = _fc(feats, center=[key[1], key[0]], radius_nm=nm,
              helicopters=sum(1 for f in feats if f["properties"]["heli"]),
              emergencies=sum(1 for f in feats if f["properties"]["emergency"]))
    with _AC_LOCK:
        _AC_CACHE[key] = (time.time(), out)
        if len(_AC_CACHE) > 256:
            for k in sorted(_AC_CACHE, key=lambda k: _AC_CACHE[k][0])[:128]:
                del _AC_CACHE[k]
    return out


# --------------------------------------------------------------------------- #
# NASA FIRMS
# --------------------------------------------------------------------------- #
def parse_firms_csv(text: str, sat: str) -> list[dict]:
    feats = []
    for r in csv.DictReader(io.StringIO(text)):
        try:
            lat, lon = float(r["latitude"]), float(r["longitude"])
            frp = float(r.get("frp") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        if not _near_nc(lon, lat, pad=0.0):
            continue
        date, hhmm = r.get("acq_date") or "", (r.get("acq_time") or "").zfill(4)
        try:
            t = int(datetime.strptime(f"{date} {hhmm}", "%Y-%m-%d %H%M").replace(tzinfo=timezone.utc).timestamp() * 1000)
        except ValueError:
            t = None
        conf = str(r.get("confidence") or "")
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": {
            "id": f"firms-{sat}-{lat:.4f}-{lon:.4f}-{date}-{hhmm}", "layer": "fire",
            "title": f"Fire detection · {frp:.0f} MW",
            "detail": f"VIIRS 375 m, {sat}, {date} {hhmm[:2]}:{hhmm[2:]} UTC, confidence {conf or 'n/a'}",
            "severity": 3 if frp >= 50 else 2 if frp >= 15 else 1, "value": f"{frp:.0f} MW",
            "category": "VIIRS hotspot", "time": t, "confidence": conf or None,
            "url": "https://firms.modaps.eosdis.nasa.gov/usfs/map/"}})
    return feats


def firms_fires() -> dict:
    feats: list[dict] = []
    errors = []
    for sat, url in FIRMS_CSVS.items():
        try:
            feats += parse_firms_csv(_http_bytes(url, timeout=60).decode("utf-8", "replace"), sat)
        except Exception as ex:  # noqa: BLE001 - one satellite is still useful
            errors.append(f"{sat}: {str(ex)[:80]}")
    if errors and not feats and len(errors) == len(FIRMS_CSVS):
        raise SchemaError("FIRMS: " + "; ".join(errors))
    feats.sort(key=lambda x: x["properties"]["severity"])
    return _fc(feats, warnings=errors)


# --------------------------------------------------------------------------- #
# DriveNC camera stills
# --------------------------------------------------------------------------- #
_CAM_CACHE: dict[str, tuple[float, bytes]] = {}
_CAM_LOCK = threading.Lock()


def camera_still(cam: str) -> bytes:
    if not _CAM_RE.match(cam or ""):
        raise ValueError("bad camera id")
    with _CAM_LOCK:
        hit = _CAM_CACHE.get(cam)
        if hit and time.time() - hit[0] < CAMERA_TTL_S:
            return hit[1]
    body = _http_bytes(DRIVENC_STILL.format(cam=cam), timeout=20, retries=1)
    if not body.startswith(b"\xff\xd8"):
        raise SchemaError("DriveNC camera: not a JPEG")
    with _CAM_LOCK:
        _CAM_CACHE[cam] = (time.time(), body)
        if len(_CAM_CACHE) > 200:
            for k in sorted(_CAM_CACHE, key=lambda k: _CAM_CACHE[k][0])[:100]:
                del _CAM_CACHE[k]
    return body


# --------------------------------------------------------------------------- #
# health-board connectors
# --------------------------------------------------------------------------- #
class WPCERO(Connector):
    name = "wpc_ero"
    license = "US Government work (NOAA NWS Weather Prediction Center)"
    homepage = "https://www.wpc.ncep.noaa.gov/qpf/excessive_rainfall_outlook_ero.php"
    used_for = "Conditions map: excessive rainfall risk, days 1 to 3"
    stale_after_s = 2 * 86400

    def probe(self):
        d = http_json(WPC_ERO.format(layer=0), params={"where": "1=1", "returnCountOnly": "true", "f": "json"}, timeout=30)
        if not isinstance(d, dict) or "count" not in d:
            raise SchemaError("WPC ERO count query malformed")
        return None


class FAATFR(Connector):
    name = "faa_tfr"
    license = "US Government work (FAA)"
    homepage = "https://tfr.faa.gov/"
    used_for = "Conditions map: temporary flight restrictions to check before drone flights"
    stale_after_s = 86400

    def probe(self):
        lst = http_json(FAA_TFR_LIST, timeout=30)
        if not isinstance(lst, list):
            raise SchemaError("FAA TFR list malformed")
        return None


class ADSBLol(Connector):
    name = "adsb_lol"
    license = "ODbL 1.0 (adsb.lol open data); dynamic rate limits, API key may become required"
    homepage = "https://adsb.lol/"
    used_for = "Conditions map: aircraft over an area (search, medevac and survey flights)"
    stale_after_s = 600

    def probe(self):
        d = http_json(ADSB.format(lat=35.6, lon=-82.5, nm=10), timeout=15, retries=1)
        if not isinstance(d, dict) or "ac" not in d:
            raise SchemaError("adsb.lol response missing ac")
        now = d.get("now")
        return max(0.0, time.time() - now / 1000) if isinstance(now, (int, float)) else None


class FIRMS(Connector):
    name = "nasa_firms"
    license = "NASA open data (LANCE FIRMS); cite NASA FIRMS"
    homepage = "https://firms.modaps.eosdis.nasa.gov/"
    used_for = "Conditions map: VIIRS fire detections in the past 24 hours"
    stale_after_s = 12 * 3600

    def probe(self):
        head = _http_bytes(FIRMS_CSVS["NOAA-20"], timeout=60)[:200].decode("utf-8", "replace")
        if not head.startswith("latitude,longitude"):
            raise SchemaError("FIRMS CSV header changed")
        return None


class DriveNCCameras(Connector):
    name = "drivenc_cameras"
    license = "NCDOT DriveNC (public traveler information; no licence text)"
    homepage = "https://www.drivenc.gov/"
    used_for = "Conditions map: DOT camera locations and live stills"
    stale_after_s = 86400

    def probe(self):
        from . import nc_feeds

        return 0.0 if nc_feeds._icons("Cameras") else None


def connectors() -> list[Connector]:
    return [WPCERO(), FAATFR(), ADSBLol(), FIRMS(), DriveNCCameras()]
