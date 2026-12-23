"""Access control for responder-only data. Fails closed.

* `TERRATRIAGE_TOKEN` set  -> requests need `Authorization: Bearer <token>`
  (constant-time compare).
* no token                 -> responder endpoints are **refused**, unless the
  operator explicitly runs in development mode with `NCR_DEV_OPEN=1`.

There is deliberately no "localhost is trusted" rule: behind a reverse proxy
(Caddy / nginx on the same host, the normal way to add HTTPS) every internet
request arrives from 127.0.0.1, so a loopback exemption would make all
building-level data public.

`NCR_PUBLIC_READ=1` (a demo switch) lets anyone *read* responder data: GET and
HEAD requests pass without the token, and every write still needs it. The
server middleware marks each request's method (`read_only_request`).

`NCR_OPEN_ACCESS=1` (the operator's choice for an open launch) needs no key at
all: anyone may read the assessments and do the day-to-day work (run and review
assessments, file field reports, keep county records) as the `public`
principal. What an anonymous visitor writes is never taken as an official
record: field reports wait as unconfirmed, review labels and Verify answers are
kept apart from ground truth, and everything is capped per day
(`guard.public_daily`). A real key is still needed to manage keys, delete an
assessment, confirm a field report, see an unconfirmed report's photo and
notes, void a recovery record or stop someone else's run (`keyed=True`). A key,
when sent, still identifies its holder.
"""
from __future__ import annotations

import contextvars
from dataclasses import dataclass
import hmac
import os

from fastapi import HTTPException


def token() -> str:
    return os.environ.get("TERRATRIAGE_TOKEN", "").strip()


def dev_open() -> bool:
    return os.environ.get("NCR_DEV_OPEN", "").strip() == "1"


# set per request by the server middleware: True for GET / HEAD
read_only_request: contextvars.ContextVar[bool] = contextvars.ContextVar("read_only_request", default=False)


def public_read() -> bool:
    return os.environ.get("NCR_PUBLIC_READ", "").strip() == "1"


def open_access() -> bool:
    return os.environ.get("NCR_OPEN_ACCESS", "").strip() == "1"


@dataclass(frozen=True)
class Principal:
    """Who is asking: a named key's person and role, or the service token."""
    name: str
    role: str
    key_id: str | None = None


# everyone, when the operator runs with NCR_OPEN_ACCESS=1
PUBLIC = Principal("public", "admin")


def principal(authorization: str | None) -> Principal | None:
    """The person behind a bearer value, or None when it matches nothing."""
    if not authorization or not authorization.startswith("Bearer "):
        return None
    secret = authorization[len("Bearer "):].strip()
    t = token()
    if t and hmac.compare_digest(secret.encode(), t.encode()):
        return Principal("service token", "admin")
    from . import keys

    row = keys.lookup(secret)
    return Principal(row["name"], row["role"], row["id"]) if row else None


def is_public(authorization: str | None) -> bool:
    """An anonymous visitor on an open server (no valid key)."""
    return open_access() and principal(authorization) is None


def check(authorization: str | None, keyed: bool = False) -> None:
    """Responder routes. Any live key may read; only an admin may change
    things here (field reports and debris loads use `require`). `keyed`
    routes need a real admin key even under NCR_OPEN_ACCESS."""
    if public_read() and read_only_request.get():
        return
    p = principal(authorization)
    if p is None and open_access() and not keyed:
        return
    if p:
        if p.role != "admin" and not read_only_request.get():
            raise HTTPException(403, f"a {p.role} key cannot do this; ask an admin")
        return
    if token() or _any_keys():
        raise HTTPException(401, "responder token required")
    if dev_open():
        return
    raise HTTPException(403, "responder access is disabled: the server has no TERRATRIAGE_TOKEN configured")


def require(authorization: str | None, roles: tuple[str, ...] = ("admin", "inspector", "viewer"),
            keyed: bool = False) -> Principal:
    """Strict check for private material (field photos, reporters, keys):
    never opened by NCR_PUBLIC_READ. Under NCR_OPEN_ACCESS a request without a
    key acts as `PUBLIC`, except on `keyed` routes."""
    p = principal(authorization)
    if p is None and open_access() and not keyed:
        return PUBLIC
    if p is None:
        # development mode only when no token is configured, like `check`
        if not token() and not _any_keys():
            if dev_open():
                return Principal("local development", "admin")
            raise HTTPException(403, "responder access is disabled: the server has no TERRATRIAGE_TOKEN configured")
        raise HTTPException(401, "sign in with your NC Recon key")
    if p.role not in roles:
        raise HTTPException(403, f"a {p.role} key cannot do this")
    return p


def _any_keys() -> bool:
    from . import keys

    return any(not r.get("revoked_utc") for r in keys.list_keys())


def startup_check(host: str) -> None:
    """Refuse to serve beyond this machine without a token (unless dev mode)."""
    if token() or dev_open():
        if dev_open() and host not in ("127.0.0.1", "localhost", "::1"):
            raise SystemExit("NCR_DEV_OPEN=1 is for local development only; unset it or bind HOST=127.0.0.1")
        return
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("refusing to start on a non-loopback address without TERRATRIAGE_TOKEN "
                         "(responder data would be unprotected). Set TERRATRIAGE_TOKEN.")
