"""Named access keys with roles, so every action has a person behind it.

  admin      everything, including issuing and revoking keys
  inspector  read responder data, file field reports, log debris loads
  viewer     read responder data only

The service token (`TERRATRIAGE_TOKEN`) stays the admin key. Other keys are
issued by an admin (`POST /ops/keys` or `python -m terratriage.ops.keys add`)
and shown once; only their SHA-256 is stored (`NCR_KEYS_FILE`, default
data/keys.json), so a copy of the file cannot be used to sign in. NC's
security policy rules out shared credentials: give each person their own key
and revoke it when they leave.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import threading
import time
from typing import Any

from . import DATA_DIR

ROLES = ("admin", "inspector", "viewer")
PREFIX = "ncr_"
_NAME = re.compile(r"[^\w .@'-]")
_lock = threading.Lock()
_cache: dict[str, Any] = {"mtime": None, "rows": []}


def path() -> str:
    return os.environ.get("NCR_KEYS_FILE") or os.path.join(DATA_DIR, "keys.json")


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _load() -> list[dict[str, Any]]:
    p = path()
    try:
        mt = os.path.getmtime(p)
    except OSError:
        return []
    if _cache["mtime"] != mt:
        with open(p, encoding="utf-8") as fh:
            _cache["rows"] = json.load(fh).get("keys", [])
        _cache["mtime"] = mt
    return _cache["rows"]


def _save(rows: list[dict[str, Any]]) -> None:
    p = path()
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    tmp = p + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"keys": rows}, fh, indent=1)
    os.replace(tmp, p)
    _cache["mtime"] = None


def clean_name(v: str) -> str:
    v = _NAME.sub("", (v or "").strip())[:60].strip()
    if not v:
        raise ValueError("a key needs the person's name")
    return v


def public(row: dict[str, Any]) -> dict[str, Any]:
    return {k: row.get(k) for k in ("id", "name", "role", "county", "created_utc", "created_by", "revoked_utc")}


def create(name: str, role: str, county: str | None = None, created_by: str | None = None) -> tuple[dict, str]:
    """A new key: (its public record, the secret, shown once)."""
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    secret = PREFIX + secrets.token_urlsafe(24)
    row = {"id": secrets.token_hex(4), "name": clean_name(name), "role": role,
           "county": (county or "").strip()[:60] or None,
           "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "created_by": created_by, "revoked_utc": None, "sha256": _digest(secret)}
    with _lock:
        rows = list(_load())
        rows.append(row)
        _save(rows)
    return public(row), secret


def list_keys() -> list[dict[str, Any]]:
    return [public(r) for r in _load()]


def revoke(key_id: str) -> dict[str, Any]:
    with _lock:
        rows = [dict(r) for r in _load()]
        for r in rows:
            if r["id"] == key_id:
                r["revoked_utc"] = r.get("revoked_utc") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                _save(rows)
                return public(r)
    raise KeyError(key_id)


def lookup(secret: str) -> dict[str, Any] | None:
    """The live key a secret belongs to, or None."""
    if not secret.startswith(PREFIX):
        return None
    d = _digest(secret)
    for r in _load():
        if r.get("sha256") == d and not r.get("revoked_utc"):
            return r
    return None


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m terratriage.ops.keys")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--name", required=True)
    a.add_argument("--role", choices=ROLES, default="inspector")
    a.add_argument("--county")
    sub.add_parser("list")
    r = sub.add_parser("revoke")
    r.add_argument("id")
    args = ap.parse_args()
    if args.cmd == "add":
        row, secret = create(args.name, args.role, args.county, created_by="command line")
        print(f"{row['name']} ({row['role']}), key id {row['id']}. Give them this key; it is not shown again:\n{secret}")
    elif args.cmd == "list":
        for r in list_keys():
            print(f"{r['id']}  {r['role']:<9} {r['name']}" + ("  (revoked)" if r["revoked_utc"] else ""))
    else:
        print(revoke(args.id))


if __name__ == "__main__":
    main()
