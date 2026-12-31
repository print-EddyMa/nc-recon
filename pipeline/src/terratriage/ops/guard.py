"""Request guards for the public surface: per-client rate limits and browser
security headers (including a Content Security Policy derived from the built
web app). Pure functions plus one small in-process limiter; no third-party
middleware, so behaviour is the same in tests and in the container.

Limits are per client address. Behind the bundled Caddy proxy every request
arrives from the proxy, so the proxy's `X-Forwarded-For` is used only when
`NCR_TRUST_PROXY=1` (set by docker-compose); anywhere else the header is
ignored, because a client could forge it.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import threading
import time
from collections import deque

# requests per minute, per client; writes are the expensive, audited routes
WRITE_PER_MIN = int(os.environ.get("NCR_RATE_WRITE_PER_MIN", "30"))
READ_PER_MIN = int(os.environ.get("NCR_RATE_READ_PER_MIN", "600"))
FEED_PER_MIN = int(os.environ.get("NCR_RATE_FEED_PER_MIN", "120"))
# routes that make this server call outside services on the client's behalf
# (imagery catalogs, a 15-20 MB photo download): cheap to ask for, expensive to
# answer, and the upstreams may block us if we relay a flood
UPSTREAM_PER_MIN = int(os.environ.get("NCR_RATE_UPSTREAM_PER_MIN", "30"))
# the public "is my house OK?" check: low, so nobody can sweep a town with it
LOOKUP_PER_MIN = int(os.environ.get("NCR_RATE_LOOKUP_PER_MIN", "20"))
# field reports: a phone that was offline sends its whole outbox at once
FIELD_PER_MIN = int(os.environ.get("NCR_RATE_FIELD_PER_MIN", "120"))
# live map relays that a page polls (aircraft every 15 s) or opens one at a
# time (a camera still): their own bucket, so a watch-floor screen left open
# cannot use up the feed bucket the rest of the map reads from
# zips and printable briefs are built on request: far dearer than a read
HEAVY_PER_MIN = int(os.environ.get("NCR_RATE_HEAVY_PER_MIN", "12"))
LIVE_PER_MIN = int(os.environ.get("NCR_RATE_LIVE_PER_MIN", "60"))
WINDOW_S = 60.0
EXEMPT_PATHS = ("/health",)


def trust_proxy() -> bool:
    return os.environ.get("NCR_TRUST_PROXY", "").strip() == "1"


def proxy_secret() -> str:
    """NCR_PROXY_SECRET: when set, the only way in is through the front proxy
    (e.g. Netlify in front of a tunnel), which adds `X-Ncr-Proxy: <secret>`.
    Requests without it are refused, so the tunnel address cannot be used to
    skip the proxy or forge a client address."""
    return os.environ.get("NCR_PROXY_SECRET", "").strip()


def from_proxy(request) -> bool:
    s = proxy_secret()
    return bool(s) and hmac.compare_digest(request.headers.get("x-ncr-proxy", "").encode(), s.encode())


def refused_direct(request) -> bool:
    """True when a front proxy is required and this request did not come through it."""
    return bool(proxy_secret()) and request.url.path not in EXEMPT_PATHS and not from_proxy(request)


def client_ip(request) -> str:
    """Peer address; the front proxy's client-address header when the request
    proved it came through that proxy (NCR_CLIENT_IP_HEADER, e.g. Netlify's
    `x-nf-client-connection-ip`); or the first `X-Forwarded-For` hop when the
    deployment says the proxy in front of us is trusted."""
    hdr = os.environ.get("NCR_CLIENT_IP_HEADER", "").strip().lower()
    if hdr and from_proxy(request):
        v = request.headers.get(hdr, "").strip()
        if v:
            return v
    if trust_proxy():
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip() or "unknown"
    client = getattr(request, "client", None)
    return (client.host if client and client.host else "unknown")


class RateLimiter:
    """Sliding-window counter per key. `hit()` returns 0 when the request may
    proceed, else the number of seconds until the window has room again."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_sweep = 0.0

    def hit(self, key: str, limit: int, now: float | None = None) -> float:
        if limit <= 0:
            return 0.0
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits.setdefault(key, deque())
            cutoff = now - WINDOW_S
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                return max(0.1, q[0] + WINDOW_S - now)
            q.append(now)
            if now - self._last_sweep > WINDOW_S:  # forget idle clients
                self._last_sweep = now
                for k in [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]:
                    del self._hits[k]
            return 0.0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


LIMITER = RateLimiter()

# What anonymous visitors may do in a day on an open server (NCR_OPEN_ACCESS):
# (per visitor, everyone together). A burst limit alone still lets one person
# run the queue, fill the disk or spend the AI budget over an afternoon.
# Override with NCR_PUBLIC_DAILY_<KIND>="per,total".
PUBLIC_DAILY = {"assess": (6, 30), "event": (8, 40), "ai": (15, 80), "report": (60, 600),
                "baseline": (6, 40), "label": (400, 4000), "recovery": (200, 2000),
                "count": (20, 200), "visit": (2000, 20000)}
_daily: dict[tuple[str, str, str], int] = {}
_daily_lock = threading.Lock()


def public_daily(request, kind: str) -> None:
    """Count one anonymous action; 429 once the visitor or the site is over."""
    from fastapi import HTTPException

    per, total = PUBLIC_DAILY[kind]
    raw = os.environ.get(f"NCR_PUBLIC_DAILY_{kind.upper()}", "").strip()
    if raw:
        per, total = (int(x) for x in raw.split(","))
    day = time.strftime("%Y-%m-%d", time.gmtime())
    who = client_ip(request)
    with _daily_lock:
        for k in [k for k in _daily if k[0] != day]:
            del _daily[k]
        mine, everyone = _daily.get((day, kind, who), 0), _daily.get((day, kind, "*"), 0)
        if mine >= per:
            raise HTTPException(429, "you have reached today's limit for this without a key; try again tomorrow")
        if everyone >= total:
            raise HTTPException(429, "the site has reached today's limit for this without a key; try again tomorrow")
        _daily[(day, kind, who)] = mine + 1
        _daily[(day, kind, "*")] = everyone + 1


def reset_daily() -> None:
    with _daily_lock:
        _daily.clear()


class BodyLimit:
    """ASGI: refuse a request body past the cap, declared or streamed, before
    a route sees it. Photos are the only large uploads."""

    def __init__(self, app, upload_bytes: int = 17 * 1024 * 1024, other_bytes: int = 1024 * 1024) -> None:
        self.app, self.upload, self.other = app, upload_bytes, other_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        h = {k.lower(): v for k, v in scope.get("headers") or []}
        cap = self.upload if h.get(b"content-type", b"").startswith(b"multipart/form-data") else self.other
        if str(scope.get("path") or "").startswith("/ops/count"):   # a list of reported homes, or a file of crew results
            cap = max(cap, 9 * 1024 * 1024)
        try:
            declared = int(h.get(b"content-length", b"0"))
        except ValueError:
            declared = cap + 1
        if declared > cap:
            return await self._refuse(send)
        seen, started, over = 0, False, False

        async def counted():
            nonlocal seen, over
            m = await receive()
            seen += len(m.get("body") or b"")
            if seen > cap:
                over = True
                raise _TooLarge
            return m

        async def tracked(m):
            nonlocal started
            if over and not started:         # the framework answered for us (a 400): say what was wrong
                started = True
                return await self._refuse(send)
            if over:
                return
            started = started or m["type"] == "http.response.start"
            await send(m)

        try:
            await self.app(scope, counted, tracked)
        except _TooLarge:
            if not started:
                await self._refuse(send)

    @staticmethod
    async def _refuse(send):
        body = b'{"detail":"the upload is too large"}'
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


THREADS = 100            # requests the server works on at once
OTHERS = 64              # of those, the most that anything but crew work may hold


def crew_work(path: str) -> bool:
    """What a crew in the field, or the person running a count, cannot do
    without. None of these waits on an outside source."""
    if path in ("/health", "/ops/me") or path.startswith("/ops/field/reports"):
        return True
    return path.startswith("/ops/count/") and path != "/ops/count/preview" and not path.endswith((".html", ".zip"))


class Reserve:
    """ASGI: keep room for crews. When federal sites hang, everyone looking at
    the map ends up waiting inside the server; without this they fill it, and
    no crew can save a result."""

    def __init__(self, app, others: int = OTHERS, wait_s: float = 10.0) -> None:
        self.app, self.others, self.wait_s = app, others, wait_s
        self._room = None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or crew_work(str(scope.get("path") or "")):
            return await self.app(scope, receive, send)
        import asyncio

        if self._room is None or self._loop is not asyncio.get_running_loop():
            self._loop, self._room = asyncio.get_running_loop(), asyncio.Semaphore(self.others)
        room = self._room
        try:
            await asyncio.wait_for(room.acquire(), self.wait_s)
        except TimeoutError:
            body = b'{"detail":"the server is busy, try again in a moment"}'
            await send({"type": "http.response.start", "status": 503,
                        "headers": [(b"content-type", b"application/json"), (b"retry-after", b"10"), (b"cache-control", b"no-store"),
                                    (b"content-length", str(len(body)).encode())]})
            return await send({"type": "http.response.body", "body": body})
        held = True

        async def out(m):                    # the work is done once the answer starts; a slow reader holds nothing
            nonlocal held
            if held and m["type"] == "http.response.start":
                held = False
                room.release()
            await send(m)

        try:
            await self.app(scope, receive, out)
        finally:
            if held:
                room.release()


class _TooLarge(Exception):
    pass


def _upstream(path: str) -> bool:
    return path in ("/ops/coverage", "/ops/field/suggest") or (path.startswith("/ops/photos/") and "/thumb/" in path)


def limit_for(method: str, path: str) -> tuple[str, int]:
    """(bucket, requests per minute) for a request. One bucket per class so a
    burst of map reads cannot lock an analyst out of submitting a label."""
    if _upstream(path) or (path.startswith("/ops/areas/") and (path.endswith("/opera") or (
            method == "POST" and path.endswith("/alphaearth")))):
        return "upstream", UPSTREAM_PER_MIN
    if path.endswith((".zip", "/brief.html", "/list.html", "/import")):
        return "heavy", HEAVY_PER_MIN
    if path.startswith("/ops/disasters/"):   # one parquet read, sometimes one outside call
        return "lookup", LOOKUP_PER_MIN
    if path == "/ops/geocode":            # one outside lookup per request
        return "lookup", LOOKUP_PER_MIN
    if path.startswith("/ops/corpus/"):   # parquet reads: kept off the cheap read bucket
        return "lookup", LOOKUP_PER_MIN
    if path in ("/ops/lookup", "/ops/owner/chip", "/ops/field/public") or path.startswith("/ops/owner/record"):
        return "lookup", LOOKUP_PER_MIN
    # results from phones: a whole county's crews can share one address
    if method == "POST" and (path == "/ops/field/reports" or (path.startswith("/ops/count/") and path.endswith("/visits"))):
        return "field", FIELD_PER_MIN
    if method in ("POST", "PUT", "PATCH", "DELETE"):
        return "write", WRITE_PER_MIN
    if path == "/feed/aircraft" or path.startswith("/feed/camera/"):
        return "live", LIVE_PER_MIN
    if path.startswith("/feed/"):
        return "feed", FEED_PER_MIN
    return "read", READ_PER_MIN


def check(request) -> float:
    """0 if allowed, else seconds to wait (the caller answers 429)."""
    path = request.url.path
    if path in EXEMPT_PATHS or request.method == "OPTIONS":
        return 0.0
    bucket, limit = limit_for(request.method, path)
    return LIMITER.hit(f"{bucket}:{client_ip(request)}", limit)


# --------------------------------------------------------------------------- #
# CSV output hygiene
# --------------------------------------------------------------------------- #
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(v):
    """A value safe to put in a CSV that someone will open in a spreadsheet.

    A text cell starting with = + - @ (or a tab / carriage return) is run as a
    formula by Excel, LibreOffice and Google Sheets ("CSV injection"): a label
    note or an address read from a third-party layer could otherwise execute
    on an analyst's machine. Such cells get a leading apostrophe (OWASP's
    recommendation); numbers and other types pass through unchanged, and so
    does a string that is just a number ("-82.4012" in a coordinate column is
    a number to a spreadsheet, never a formula, and GIS imports need it as is)."""
    if isinstance(v, str) and v.startswith(_FORMULA_START):
        try:
            float(v)
            return v
        except ValueError:
            return "'" + v
    return v


# --------------------------------------------------------------------------- #
# security headers
# --------------------------------------------------------------------------- #
_INLINE_SCRIPT_RE = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S | re.I)

# Upstreams the browser talks to directly (basemap, radar, feeds that allow
# CORS). Anything else the app needs goes through /feed on this origin.
# Operators add hosts with NCR_CSP_CONNECT="https://host1 https://host2".
_CONNECT = [
    "'self'",
    "blob:",
    "data:",
    "https://basemaps.cartocdn.com",
    "https://*.basemaps.cartocdn.com",
    "https://api.weather.gov",
    "https://api.waterdata.usgs.gov",
    "https://waterdata.usgs.gov",
    "https://api.water.noaa.gov",
    "https://water.noaa.gov",
    "https://mesonet.agron.iastate.edu",
    "https://firms.modaps.eosdis.nasa.gov",
    "https://api.climate.ncsu.edu",
    "https://www.fema.gov",
    # NASA GIBS imagery tiles and time domains (Conditions map, web/src/lib/gibs.ts)
    "https://gibs.earthdata.nasa.gov",
    # USGS National Map imagery tiles under a new assessment's square (web/src/screens/Ops.tsx)
    "https://basemap.nationalmap.gov",
    # AWS Terrain Tiles (terrarium elevation PNGs) for the optional 3-D terrain;
    # MapLibre fetches raster-dem from a worker, so it is a connect-src. Scoped
    # to the bucket path: a bare s3.amazonaws.com would admit every bucket
    "https://s3.amazonaws.com/elevation-tiles-prod/",
]


def inline_script_hashes(web_dist: str | None) -> list[str]:
    """CSP hashes for the inline scripts in the built index.html (the theme
    bootstrap), so the policy can forbid every other inline script."""
    if not web_dist:
        return []
    path = os.path.join(web_dist, "index.html")
    try:
        with open(path, encoding="utf-8") as fh:
            html = fh.read()
    except OSError:
        return []
    out = []
    for body in _INLINE_SCRIPT_RE.findall(html):
        digest = hashlib.sha256(body.encode("utf-8")).digest()
        out.append("'sha256-" + base64.b64encode(digest).decode() + "'")
    return out


def offline() -> bool:
    return os.environ.get("NCR_OFFLINE", "").strip() == "1"


# routes that cannot work without a network: refused at once in offline mode
# instead of hanging on upstream timeouts
_NEEDS_NETWORK = (("POST", "/ops/assess"), ("POST", "/ops/events"), ("GET", "/ops/coverage"),
                  ("GET", "/ops/areas/*/fema-assistance"), ("POST", "/ops/areas/*/reassess"),
                  ("POST", "/ops/areas/*/response"), ("POST", "/ops/areas/*/alphaearth"),
                  ("GET", "/ops/areas/*/opera"), ("GET", "/ops/geocode"), ("GET", "/feed/"))


def needs_network(method: str, path: str) -> bool:
    """True when the server is offline and this route would need the network."""
    if not offline():
        return False
    for m, pat in _NEEDS_NETWORK:
        if method != m:
            continue
        if pat.endswith("/") and path.startswith(pat):
            return True
        if "*" in pat:
            head, tail = pat.split("*", 1)
            if path.startswith(head) and path.endswith(tail) and "/" not in path[len(head):-len(tail) or None]:
                return True
        elif path == pat or path.startswith(pat + "/"):
            return True
    return False


def csp(web_dist: str | None) -> str:
    extra = os.environ.get("NCR_CSP_CONNECT", "").split()
    # offline: the page may reach this server and nothing else, so a missed
    # external URL fails loudly instead of leaking a request or hanging
    connect = "'self' blob: data:" if offline() else " ".join(_CONNECT + extra)
    script = " ".join(["'self'"] + inline_script_hashes(web_dist))
    return "; ".join([
        "default-src 'self'",
        f"script-src {script}",
        "style-src 'self' 'unsafe-inline'",
        "font-src 'self' data:",
        "img-src 'self' data: blob:" + ("" if offline() else " https:"),
        f"connect-src {connect}",
        "worker-src 'self' blob:",
        "child-src blob:",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "object-src 'none'",
    ])


def security_headers(web_dist: str | None) -> dict[str, str]:
    return {
        "Content-Security-Policy": csp(web_dist),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "DENY",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(self), payment=()",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Strict-Transport-Security": "max-age=31536000",
    }
