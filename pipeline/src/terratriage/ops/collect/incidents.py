"""What might need assessing now: recent-event suggestions for one state.

Four free sources, no keys:

* **NWS Local Storm Reports** (via the Iowa Environmental Mesonet): spotter,
  emergency-manager and NWS reports of flooding, tornadoes, wind damage,
  debris flows and wildfire, each with a place and time. Grouped by county and
  hazard, they give a point to assess. Gust and snowfall measurements are
  left out: they are weather, not damage.
* **OpenFEMA declarations** (DR, EM, FM) for the state in the last two years.
* **NOAA NGS emergency response imagery**: recent flights with tiles inside the
  state. A flight means after-event imagery exists, so an assessment can run.
* **Bing News and Google News** headlines (RSS search): title, outlet, date,
  a link to the publisher and, from Bing, a thumbnail. Never article text. A
  headline is a lead to check, never evidence.

Everything is cached (`TTL_S`), and one failing source never drops the rest:
its error is reported in `sources`.
"""
from __future__ import annotations

import html
import re
import threading
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from ..counties import NC_COUNTIES
from .base import USER_AGENT, http_json

TTL_S = 20 * 60
LSR_URL = "https://mesonet.agron.iastate.edu/geojson/lsr.geojson"
FEMA_URL = "https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries"
ERI_BUCKET = "https://noaa-eri-pds.s3.amazonaws.com"
NEWS_URL = "https://news.google.com/rss/search"
# rough state box, for "does this NOAA flight touch the state"
BOXES = {"NC": (-84.33, 33.84, -75.40, 36.59)}

# NWS LSR type text -> hazard id (config/hazards.yaml). Measurements (gusts,
# snowfall, rain totals, hail size) are not damage and are left out.
LSR_HAZARD = {
    "FLASH FLOOD": "flash_flood", "FLOOD": "riverine_flood", "COASTAL FLOOD": "coastal_surge",
    "STORM SURGE": "coastal_surge", "TORNADO": "tornado", "TSTM WND DMG": "wind",
    "NON-TSTM WND DMG": "wind", "DEBRIS FLOW": "landslide", "WILDFIRE": "wildfire",
    "ICE STORM": "winter", "HURRICANE": "wind", "TROPICAL STORM": "wind",
}
# how much one report of each hazard counts toward "worth a look"
WEIGHT = {"tornado": 5, "flash_flood": 3, "riverine_flood": 3, "landslide": 4, "wildfire": 3,
          "wind": 1.5, "coastal_surge": 1, "winter": 1}
LABEL = {"tornado": "tornado", "flash_flood": "flash flooding", "riverine_flood": "river flooding",
         "coastal_surge": "coastal flooding", "wind": "wind damage", "landslide": "landslide",
         "wildfire": "wildfire", "winter": "ice storm"}
INCIDENT_HAZARDS = {
    "Hurricane": ["wind", "riverine_flood", "coastal_surge"], "Tropical Storm": ["wind", "riverine_flood"],
    "Flood": ["riverine_flood", "flash_flood"], "Severe Storm": ["wind", "flash_flood", "tornado"],
    "Severe Storm(s)": ["wind", "flash_flood", "tornado"], "Tornado": ["tornado"], "Fire": ["wildfire"],
    "Coastal Storm": ["coastal_surge", "wind"], "Mud/Landslide": ["landslide"], "Winter Storm": ["winter"],
    "Severe Ice Storm": ["winter"], "Snowstorm": ["winter"],
}
NEWS_WORDS = [("tornado", "tornado"), ("severe storm", "wind"), ("thunderstorm", "wind"), ("landslide", "landslide"), ("mudslide", "landslide"),
              ("wildfire", "wildfire"), ("brush fire", "wildfire"), ("hurricane", "wind"),
              ("tropical storm", "wind"), ("flash flood", "flash_flood"), ("flood", "riverine_flood"),
              ("coastal storm", "coastal_surge"), ("storm damage", "wind"), ("wind damage", "wind"),
              ("ice storm", "winter")]

_lock = threading.Lock()
_cache: dict[str, tuple[float, dict]] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%MZ")


def _place(city: str) -> str:
    """The Weather Service writes "1 E ANDREWS" or "2 SSW Lake Lure": the town is enough."""
    t = re.sub(r"^\d+(\.\d+)?\s+[NSEW]{1,3}\s+", "", city.strip())
    return t.title() if t.isupper() else t


# --------------------------------------------------------------------------- #
def storm_reports(state: str = "NC", days: int = 21) -> list[dict[str, Any]]:
    """Damage reports grouped by county and hazard, strongest first."""
    end = _now()
    d = http_json(LSR_URL, params={"states": state, "sts": _iso(end - timedelta(days=days)), "ets": _iso(end)},
                  timeout=30)
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for f in d.get("features") or []:
        p = f.get("properties") or {}
        hz = LSR_HAZARD.get((p.get("typetext") or "").upper())
        if not hz or p.get("lon") is None or p.get("lat") is None:
            continue
        groups[(hz, p.get("county") or "")].append(p)
    out = []
    for (hz, county), reps in groups.items():
        reps.sort(key=lambda r: r.get("valid") or "", reverse=True)
        n = len(reps)
        lon = sum(float(r["lon"]) for r in reps) / n
        lat = sum(float(r["lat"]) for r in reps) / n
        latest = reps[0].get("valid") or ""
        first = reps[-1].get("valid") or latest
        places = sorted({_place(r["city"]) for r in reps if r.get("city")})[:3]
        remark = next((r.get("remark") for r in reps if (r.get("remark") or "").strip()), "") or ""
        out.append({
            "kind": "reports", "hazard": hz, "county": county, "count": n,
            "title": f"{LABEL[hz].capitalize()} in {county} County" if county else LABEL[hz].capitalize(),
            "detail": f"{n} NWS storm report{'s' if n > 1 else ''}" + (f" near {', '.join(places)}" if places else ""),
            "remark": remark[:220], "date": latest[:10], "begin": first[:10],
            "lon": round(lon, 5), "lat": round(lat, 5),
            "source": "NWS local storm reports", "url": "https://mesonet.agron.iastate.edu/lsr/",
            "score": WEIGHT.get(hz, 1) * n,
        })
    out.sort(key=lambda x: (-x["score"], x["date"]), reverse=False)
    return out


def declarations(state: str = "NC", days: int = 730) -> list[dict[str, Any]]:
    since = (_now() - timedelta(days=days)).strftime("%Y-%m-%d")
    d = http_json(FEMA_URL, params={
        "$filter": f"state eq '{state}' and declarationDate ge '{since}'",
        "$select": "disasterNumber,declarationType,incidentType,declarationTitle,incidentBeginDate,declarationDate,designatedArea",
        "$orderby": "declarationDate desc", "$top": "1000"}, timeout=40)
    by: dict[int, dict] = {}
    for r in d.get("DisasterDeclarationsSummaries") or []:
        n = r.get("disasterNumber")
        e = by.setdefault(n, {"rows": [], **r})
        e["rows"].append(r.get("designatedArea") or "")
    out = []
    for n, e in by.items():
        areas = sorted({a.replace(" (County)", "") for a in e["rows"] if a})
        kind = e.get("declarationType") or "DR"
        out.append({
            "kind": "declaration", "disaster_number": n, "declaration_type": kind,
            "incident": e.get("incidentType") or "",
            "hazard": (INCIDENT_HAZARDS.get(e.get("incidentType") or "") or ["other"])[0],
            "hazards": INCIDENT_HAZARDS.get(e.get("incidentType") or "", []),
            "title": (e.get("declarationTitle") or "").title(),
            "detail": f"{kind}-{n}-{state} · {len(areas)} area{'s' if len(areas) != 1 else ''}"
                      + (f": {', '.join(areas[:4])}{'…' if len(areas) > 4 else ''}" if areas else ""),
            "date": (e.get("incidentBeginDate") or "")[:10], "declared": (e.get("declarationDate") or "")[:10],
            "source": "OpenFEMA", "url": f"https://www.fema.gov/disaster/{n}",
        })
    out.sort(key=lambda x: x["declared"], reverse=True)
    return out


def imagery_flights(state: str = "NC", years: int = 2) -> list[dict[str, Any]]:
    """Recent NOAA emergency-imagery events with tiles inside the state."""
    from .eri import ERI

    req = urllib.request.Request(f"{ERI_BUCKET}/?list-type=2&delimiter=/", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
        body = r.read().decode()
    this = _now().year
    folders = [p.rstrip("/") for p in re.findall(r"<Prefix>([^<]+)</Prefix>", body)
               if re.match(r"^(\d{4})_", p) and int(p[:4]) > this - years and "Pre_Event" not in p]
    w, s, e, n = BOXES.get(state, BOXES["NC"])
    eri = ERI()
    out = []
    for f in folders:
        try:
            tiles = [t for t in eri.index(f) if w <= t["lon"] <= e and s <= t["lat"] <= n]
        except Exception:  # noqa: BLE001 - one folder must not drop the list
            continue
        if not tiles:
            continue
        dates = sorted({t["flight_date"] for t in tiles})
        out.append({
            "kind": "imagery", "eri_prefix": f, "tiles": len(tiles),
            "title": f"NOAA imagery: {f[5:].replace('_', ' ')}",
            "detail": f"{len(tiles)} aerial tiles over {state}, flown {dates[0]}" + (f" to {dates[-1]}" if len(dates) > 1 else ""),
            "date": dates[-1], "begin": dates[0],
            "lon": round(sum(t["lon"] for t in tiles) / len(tiles), 5),
            "lat": round(sum(t["lat"] for t in tiles) / len(tiles), 5),
            "source": "NOAA NGS emergency response imagery", "url": "https://storms.ngs.noaa.gov/",
        })
    out.sort(key=lambda x: x["date"], reverse=True)
    return out


_COUNTY_RE = re.compile(r"\b(" + "|".join(sorted((re.escape(c) for c in NC_COUNTIES.values()), key=len, reverse=True))
                        + r")\s+(?:County|Co\.)", re.I)


BING_URL = "https://www.bing.com/news/search"


def _rss(url: str) -> list[dict[str, str]]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310
        body = r.read().decode("utf-8", "replace")
    items = []
    for it in re.findall(r"<item>(.*?)</item>", body, re.S):
        def tag(t: str, it: str = it) -> str:
            m = re.search(rf"<{t}[^>]*>(.*?)</{t}>", it, re.S)
            return html.unescape(m.group(1)).strip() if m else ""
        items.append({k: tag(t) for k, t in (("title", "title"), ("link", "link"), ("date", "pubDate"),
                                               ("source", "source"), ("bsource", "News:Source"), ("image", "News:Image"))})
    return items


def _publisher_link(link: str) -> str:
    """Bing wraps each story in a click redirect; link to the publisher itself."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
    u = (q.get("url") or [""])[0]
    return u if u.startswith("https://") else link


# a headline has to name North Carolina or a place in it: the searches also return
# other states' storms and stories that only quote a Carolina reporter
_NC_PLACE = re.compile(r"\bNorth Carolina|\bN\.?C\b|\b[WE]NC\b|\bCarolinas\b|\b(Asheville|Charlotte|Raleigh|Durham|Greensboro|Winston-Salem|Fayetteville|Wilmington|Boone|Hickory|Hendersonville|Swannanoa|Black Mountain|Chimney Rock|Lake Lure|Spruce Pine|Burnsville|Waynesville|Morganton|Lumberton|New Bern|Kinston|Goldsboro|Rocky Mount|Elizabeth City|Outer Banks|Hatteras|Rodanthe|Ocracoke|Triad|Triangle|High Country|Blue Ridge|Cape Fear|(Buncombe|Henderson|Haywood|Yancey|Mitchell|Avery|Watauga|Ashe|Rutherford|McDowell|Madison|Polk|Mecklenburg|Wake|Guilford|New Hanover|Brunswick|Carteret|Dare|Onslow) County)\b", re.I)
_URL_DATE = re.compile(r"/(20\d\d)/(\d\d?)/(\d\d?)/")


# other states have a Burke or a Jackson County too: a county alone counts when a
# North Carolina newsroom wrote the headline
_NC_OUTLET = re.compile(r"\b(WBTV|WLOS|WRAL|WSOC|WCNC|WXII|WNCT|WITN|WECT|WWAY|WGHP|FOX8|WFMY|WTVD|ABC11|WNCN|CBS17|WCTI|WHKY"
                        r"|Charlotte Observer|News (?:&|and) Observer|Citizen[- ]Times|Blue Ridge Public Radio|WFAE|WUNC"
                        r"|Watauga Democrat|StarNews|Carolina Public Press|NC Newsline)", re.I)


def _in_nc(title: str, url: str, cutoff: str, outlet: str = "") -> bool:
    """About North Carolina, and any date in the publisher's address agrees
    (search feeds re-date old stories)."""
    if not (_NC_PLACE.search(title) or (_COUNTY_RE.search(title) and _NC_OUTLET.search(outlet))):
        return False
    m = _URL_DATE.search(url)
    return not m or f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" >= cutoff


def news(state_name: str = "North Carolina", days: int = 21, limit: int = 16) -> list[dict[str, Any]]:
    """Headlines from Bing News (with a thumbnail) and Google News, merged:
    title, outlet, date, link and, where Bing has one, an image. Never article text."""
    words = "(flooding OR flood OR tornado OR \"storm damage\" OR wildfire OR landslide OR hurricane OR \"tropical storm\")"
    raw: list[dict[str, str]] = []
    errs = []
    # Bing matches loosely, so several narrow searches give more stories with a picture
    for topic in ("storm damage", "flooding", "tornado", "wildfire"):
        try:
            q = urllib.parse.urlencode({"q": f"{state_name} {topic}", "format": "rss", "qft": 'interval="8"'})
            for it in _rss(f"{BING_URL}?{q}"):
                img = it["image"].replace("http://", "https://", 1)
                raw.append({"title": it["title"], "url": _publisher_link(it["link"]), "date": it["date"],
                            "outlet": it["bsource"], "image": img if img.startswith("https://www.bing.com/th?") else ""})
        except Exception as e:  # noqa: BLE001
            errs.append(f"bing {topic}: {e}")
    try:
        q = f'"{state_name}" {words} when:{days}d'
        for it in _rss(f"{NEWS_URL}?{urllib.parse.urlencode({'q': q, 'hl': 'en-US', 'gl': 'US', 'ceid': 'US:en'})}"):
            title, src = it["title"], it["source"]
            if src and title.endswith(" - " + src):
                title = title[: -len(src) - 3]
            raw.append({"title": title, "url": it["link"], "date": it["date"], "outlet": src, "image": ""})
    except Exception as e:  # noqa: BLE001
        errs.append(f"google: {e}")
    if not raw and errs:
        raise RuntimeError("; ".join(errs))
    seen, out = set(), []
    cutoff = (_now() - timedelta(days=days)).strftime("%Y-%m-%d")
    for it in raw:                     # Bing first, so the copy with an image wins
        title = it["title"]
        key = re.sub(r"[^a-z0-9]+", " ", title.lower())[:60]
        low = title.lower()
        hz = next((h for w, h in NEWS_WORDS if w in low), None)
        if not hz or key in seen or not _in_nc(title, it["url"], cutoff, it["outlet"]):
            continue
        try:
            date = parsedate_to_datetime(it["date"]).strftime("%Y-%m-%d")
        except Exception:  # noqa: BLE001
            date = ""
        if date and date < cutoff:
            continue
        seen.add(key)
        m = _COUNTY_RE.search(title)
        out.append({"kind": "news", "hazard": hz, "title": title, "outlet": it["outlet"], "url": it["url"],
                    "date": date, "image": it["image"] or None,
                    "county": m.group(1).title() if m else None, "source": "Bing News" if it["image"] else "Google News"})
    # stories with a picture first, then the rest, newest first within each
    pics = [x for x in out if x["image"]]
    keep = pics[:limit] + [x for x in out if not x["image"]][: max(0, limit - len(pics))]
    keep.sort(key=lambda x: x["date"], reverse=True)
    return keep


# --------------------------------------------------------------------------- #
def suggestions(state: str = "NC", refresh: bool = False) -> dict[str, Any]:
    """All four, cached for TTL_S. Sources that fail are named in `sources`."""
    with _lock:
        hit = _cache.get(state)
        if hit and not refresh and time.time() - hit[0] < TTL_S:
            return hit[1]
    jobs = {"reports": lambda: storm_reports(state), "declarations": lambda: declarations(state),
            "imagery": lambda: imagery_flights(state), "news": lambda: news()}
    res: dict[str, Any] = {}
    sources = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {k: ex.submit(fn) for k, fn in jobs.items()}
        for k, fu in futs.items():
            try:
                res[k] = fu.result(timeout=60)
                sources.append({"name": k, "ok": True, "n": len(res[k])})
            except Exception as e:  # noqa: BLE001 - one source must not drop the rest
                res[k] = []
                sources.append({"name": k, "ok": False, "error": str(e)[:200]})
    out = {"state": state, "generated_utc": _now().strftime("%Y-%m-%dT%H:%M:%SZ"), "sources": sources, **res}
    with _lock:
        _cache[state] = (time.time(), out)
    return out


_refreshing: set[str] = set()


def _refresh(state: str) -> None:
    try:
        suggestions(state, refresh=True)
    finally:
        _refreshing.discard(state)


def cached(state: str = "NC", wait_s: float = 45.0) -> dict[str, Any]:
    """Serve the last answer straight away and refresh it in the background
    when it is older than TTL_S, so a slow upstream never holds up the page.
    The very first call waits (up to `wait_s`) for a first answer."""
    with _lock:
        hit = _cache.get(state)
        stale = not hit or time.time() - hit[0] >= TTL_S
        start = stale and state not in _refreshing
        if start:
            _refreshing.add(state)
    if start:
        threading.Thread(target=_refresh, args=(state,), daemon=True, name=f"suggest-{state}").start()
    if hit:
        return {**hit[1], "refreshing": state in _refreshing}
    t0 = time.time()
    while time.time() - t0 < wait_s:
        time.sleep(0.5)
        with _lock:
            hit = _cache.get(state)
        if hit:
            return {**hit[1], "refreshing": False}
    return {"state": state, "generated_utc": None, "sources": [], "reports": [], "declarations": [],
            "imagery": [], "news": [], "refreshing": True}
