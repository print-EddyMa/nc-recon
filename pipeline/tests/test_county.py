"""County system: named keys, the baseline, field reports, recovery tracking
(ops/keys.py, baseline.py, field.py, field_ai.py, recovery.py, county_api.py)."""
import io
import json
import os
import sys
import uuid

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from terratriage.ops import api, baseline, field, field_ai, guard, keys, recovery, truth

HERE = os.path.dirname(__file__)
IDS = [str(uuid.UUID(int=i + 1)) for i in range(12)]
X0, Y0 = -82.40, 35.60


def _feat(i, lvl):
    x, y = X0 + i * 3e-4, Y0
    probs = {k: 0.0 for k in ("no_damage", "affected", "minor", "major", "destroyed")}
    probs[lvl] = 1.0
    p = {"ncr_id": IDS[i], "centroid": [x, y], "usng_10m": f"17S LV {i}", "damage_level": lvl,
         "damage_probs": probs, "needs_review": False, "occupancy": "RES1-1SNB", "cbfips_2010": "371990000001000",
         "source_ids": {"nsi_fd_id": 1000 + i}, "fema": {"IMG_DATE": "2025-03-01"}}
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [x, y]}, "properties": p}


def _photo(exif: bool = True) -> bytes:
    im = Image.new("RGB", (640, 480), (120, 90, 60))
    buf = io.BytesIO()
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "PhoneMaker"          # Make
        ex[0xA431] = "SERIAL-123456"       # BodySerialNumber
        im.save(buf, "JPEG", exif=ex.tobytes())
    else:
        im.save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture
def county(tmp_path, monkeypatch):
    out = tmp_path / "ops"
    out.mkdir()
    for m in (api, field, truth):
        monkeypatch.setattr(m, "OPS_OUT", str(out))
    for env, sub in (("NCR_TRUTH_DIR", "truth"), ("NCR_FIELD_DIR", "field"), ("NCR_BASELINE_DIR", "baseline"),
                     ("NCR_RECOVERY_DIR", "recovery")):
        monkeypatch.setenv(env, str(tmp_path / sub))
    monkeypatch.setenv("NCR_KEYS_FILE", str(tmp_path / "keys.json"))
    monkeypatch.setattr("terratriage.ops.audit.PATH", str(tmp_path / "audit.log"))
    monkeypatch.setenv("TERRATRIAGE_TOKEN", "admin-token")
    monkeypatch.delenv("NCR_DEV_OPEN", raising=False)
    monkeypatch.delenv("NCR_PUBLIC_READ", raising=False)
    monkeypatch.delenv("NCR_OPEN_ACCESS", raising=False)
    monkeypatch.delenv("NCR_PROXY_SECRET", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    feats = [_feat(i, "destroyed" if i < 3 else "no_damage") for i in range(6)]
    fc = {"type": "FeatureCollection", "features": feats,
          "properties": {"run_id": "r", "generated_utc": "2026-10-01T00:00:00Z",
                         "event": {"id": "e", "name": "Test flood", "declarations": ["DR-4999-NC"]},
                         "aoi": {"id": "town", "role": "TUNE", "county": "Yancey", "state": "NC"}}}
    (out / "town.geojson").write_text(json.dumps(fc))
    keys._cache.update(mtime=None, rows=[])
    field._index.update(key=None, cells={}, n=0)
    guard.LIMITER.reset()
    api._cache.clear()
    yield tmp_path
    guard.LIMITER.reset()


@pytest.fixture
def client():
    sys.path.insert(0, os.path.join(HERE, ".."))
    import server
    return TestClient(server.app)


ADMIN = {"Authorization": "Bearer admin-token"}


def _key(role, name="Pat Field"):
    _, secret = keys.create(name, role)
    return {"Authorization": f"Bearer {secret}"}


def _post_report(client, headers, rid=None, level="major", lon=X0, lat=Y0, **extra):
    data = {"id": rid or str(uuid.uuid4()), "lon": str(lon), "lat": str(lat), "level": level, **extra}
    return client.post("/ops/field/reports", data=data, headers=headers,
                       files={"photo": ("p.jpg", _photo(), "image/jpeg")})


# ------------------------------------------------------------------ keys --
def test_keys_store_only_a_hash_and_revoke(county):
    row, secret = keys.create("Sam Lee", "inspector")
    assert secret.startswith("ncr_") and "sha256" not in row
    stored = json.loads((county / "keys.json").read_text())["keys"][0]
    assert secret not in json.dumps(stored) and stored["sha256"]
    assert keys.lookup(secret)["name"] == "Sam Lee"
    keys.revoke(row["id"])
    assert keys.lookup(secret) is None


def test_roles_decide_what_a_key_can_do(county, client):
    viewer, inspector = _key("viewer", "Vi"), _key("inspector", "In")
    assert client.get("/ops/me", headers=inspector).json() == {"name": "In", "role": "inspector",
                                                                "key_id": keys.list_keys()[1]["id"], "open": False, "keyed": True}
    assert client.get("/ops/field/reports", headers=viewer).status_code == 200
    assert _post_report(client, viewer).status_code == 403
    assert _post_report(client, inspector).status_code == 200
    # a named key can read responder data but not change it
    assert client.get("/ops/areas/town", headers=viewer).status_code == 200
    assert client.delete("/ops/assess/nope", headers=viewer).status_code == 403
    # only an admin issues keys; the secret comes back once
    assert client.post("/ops/keys", json={"name": "X", "role": "viewer"}, headers=inspector).status_code == 403
    r = client.post("/ops/keys", json={"name": "New Person", "role": "viewer"}, headers=ADMIN).json()
    assert r["key"].startswith("ncr_")
    assert all("key" not in k and "sha256" not in k for k in client.get("/ops/keys", headers=ADMIN).json())
    assert client.get("/ops/me").status_code == 401


def test_public_read_never_opens_field_material(county, client, monkeypatch):
    monkeypatch.setenv("NCR_PUBLIC_READ", "1")
    _post_report(client, ADMIN, rid=IDS[0])
    for path in ("/ops/field/reports", f"/ops/field/photo/{IDS[0]}.jpg", "/ops/field/summary",
                 "/ops/keys", "/ops/recovery", "/ops/baseline", "/ops/field/nearby?lon=-82.4&lat=35.6"):
        assert client.get(path).status_code == 401, path
    assert client.get("/ops/areas/town").status_code == 200   # the demo switch still opens the assessment


def test_open_access_needs_no_key_except_for_keys_and_deleting(county, client, monkeypatch):
    monkeypatch.setenv("NCR_OPEN_ACCESS", "1")
    assert client.get("/ops/me").json() == {"name": "public", "role": "admin", "key_id": None, "open": True, "keyed": False}
    # day-to-day work is open: field reports, county records, responder data
    assert _post_report(client, {}).status_code == 200
    for path in ("/ops/field/reports", "/ops/field/summary", "/ops/baseline", "/ops/recovery", "/ops/areas/town"):
        assert client.get(path).status_code == 200, path
    # keys and deleting an assessment still need a real admin key
    assert client.get("/ops/keys").status_code == 401
    assert client.post("/ops/keys", json={"name": "X", "role": "admin"}).status_code == 401
    assert client.delete("/ops/areas/town").status_code == 401
    assert client.get("/ops/keys", headers=ADMIN).status_code == 200
    # a key still identifies its holder
    assert client.get("/ops/me", headers=_key("inspector", "In")).json()["name"] == "In"


# ----------------------------------------------------------------- field --
def test_photo_is_reencoded_without_exif(county):
    full, thumb, size = field.clean_photo(_photo(exif=True))
    assert b"SERIAL-123456" not in full and b"PhoneMaker" not in full
    assert Image.open(io.BytesIO(full)).format == "JPEG" and size == (640, 480)
    assert max(Image.open(io.BytesIO(thumb)).size) <= field.THUMB_SIDE
    with pytest.raises(field.BadPhoto):
        field.clean_photo(b"<svg onload=alert(1)>")


def test_report_links_to_nearest_building_and_is_idempotent(county, client):
    rid = str(uuid.uuid4())
    r1 = _post_report(client, ADMIN, rid=rid, lon=X0 + 1e-5, lat=Y0 + 1e-5, accuracy_m="6").json()
    assert r1["created"] and r1["ncr_id"] == IDS[0] and r1["area"] == "town" and r1["county_fips"] == "37199"
    assert r1["status"] == "confirmed" and r1["remote_level"] == "destroyed"
    r2 = _post_report(client, ADMIN, rid=rid, level="minor").json()
    assert not r2["created"] and r2["level"] == "major"            # a retry never files twice
    assert len(field.reports()) == 1
    # an inspector's call also lands in Verify as a field judgment
    js = truth.load_judgments("town")
    assert js and js[0]["kind"] == "field" and js[0]["label"] == "major"


def test_far_report_stays_a_loose_point(county, client):
    r = _post_report(client, ADMIN, lon=X0 + 0.01, lat=Y0 + 0.01).json()
    assert r["ncr_id"] is None and r["area"] is None


def test_resident_reports_wait_for_an_inspector(county, client, monkeypatch):
    data = {"id": str(uuid.uuid4()), "lon": str(X0), "lat": str(Y0), "level": "destroyed"}
    files = {"photo": ("p.jpg", _photo(), "image/jpeg")}
    assert client.post("/ops/field/public", data=data, files=files).status_code == 404   # off by default
    monkeypatch.setenv("NCR_FIELD_PUBLIC", "1")
    r = client.post("/ops/field/public", data=data, files={"photo": ("p.jpg", _photo(), "image/jpeg")})
    assert r.json() == {"received": True}
    assert field.summary(area="town")["buildings"] == 0 and field.summary(area="town")["unconfirmed"] == 1
    rid = data["id"]
    rv = client.post(f"/ops/field/reports/{rid}/review", json={"level": "major"}, headers=_key("inspector"))
    assert rv.json()["status"] == "confirmed" and rv.json()["reviewed_by"] == "Pat Field"
    assert field.summary(area="town")["counts"]["major"] == 1


def test_summary_values_losses_from_the_baseline(county, client):
    nsi = {"features": [{"properties": {"fd_id": 1000 + i, "x": X0 + i * 3e-4, "y": Y0, "occtype": "RES1-1SNB",
                                        "num_story": 1, "val_struct": 200000, "val_cont": 100000,
                                        "firmzone": "AE" if i == 0 else "X", "pop2pmu65": 2, "pop2pmo65": 1}}
                        for i in range(6)]}
    s = baseline.build("37199", data=nsi)
    assert s["county"] == "Yancey" and s["buildings"] == 6 and s["value_usd"] == 1_800_000 and s["in_flood_zone"] == 1
    _post_report(client, ADMIN, level="destroyed")
    sm = client.get("/ops/field/summary?area=town", headers=ADMIN).json()
    assert sm["counts"]["destroyed"] == 1
    assert sm["loss_usd"]["low"] == 150_000 and sm["loss_usd"]["high"] == 300_000


def test_field_call_replaces_remote_call_in_packet_and_losses(county, client):
    from terratriage.ops.disseminate.exports import fema_ia_rows
    from terratriage.ops.response.money import _probs

    _post_report(client, ADMIN, level="minor")                   # building 0 was "destroyed" remotely
    fc = json.loads((county / "ops" / "town.geojson").read_text())
    assert field.overlay("town", fc["features"]) == 1
    p0 = fc["features"][0]["properties"]
    assert p0["field_level"] == "minor" and _probs(p0)["minor"] == 1.0
    rows = [{"lon": f["properties"]["centroid"][0], "lat": f["properties"]["centroid"][1], "address": ""}
            for f in fc["features"]]
    ia, _, _ = fema_ia_rows(fc, rows)
    r0 = next(r for r in ia if r["ncr_id"] == IDS[0])
    assert r0["level_of_damage_assessed"] == "minor" and r0["ncr_assessment_type"] == "Field"
    assert "remote call from imagery was Destroyed" in r0["additional_narrative"]
    ia, _, _ = fema_ia_rows(fc, rows, remote=False)              # after a flood, only what a person saw is a level
    assert [r["level_of_damage_assessed"] for r in ia if r["ncr_id"] != IDS[0]] == [""] * (len(ia) - 1)
    assert next(r for r in ia if r["ncr_id"] == IDS[0])["level_of_damage_assessed"] == "minor"


def test_nearby_lists_baseline_buildings_without_an_assessment(county, client):
    baseline.build("37199", data={"features": [{"properties": {"fd_id": 5, "x": -82.30, "y": 35.90,
                                                                "occtype": "COM1", "num_story": 2, "val_struct": 1,
                                                                "val_cont": 1}}]})
    b = client.get("/ops/field/nearby?lon=-82.30001&lat=35.90001", headers=ADMIN).json()["buildings"]
    assert b[0]["kind"] == "baseline" and b[0]["fd_id"] == 5


# --------------------------------------------------------------- Claude --
class _Block:
    def __init__(self, text):
        self.type, self.text = "text", text


class _Resp:
    def __init__(self, text, stop="end_turn"):
        self.content, self.stop_reason, self.model = [_Block(text)], stop, "claude-opus-5-5"


class _Client:
    def __init__(self, resp):
        self.resp, self.sent = resp, None
        self.beta = self
        self.messages = self

    def create(self, **kw):
        self.sent = kw
        return self.resp


def test_suggestion_sees_only_the_photo_and_is_checked(county):
    c = _Client(_Resp('{"level": "major", "reason": "The roof framing has collapsed."}'))
    out = field_ai.suggest(b"\xff\xd8jpeg", client=c)
    assert out["level"] == "major" and out["model"] == "claude-opus-5-5"
    content = c.sent["messages"][0]["content"]
    assert [b["type"] for b in content] == ["image", "text"]
    assert field_ai.suggest(b"x", client=_Client(_Resp('{"level": "gone", "reason": ""}'))) == {"error": "no suggestion"}
    assert "error" in field_ai.suggest(b"x", client=_Client(_Resp("", stop="refusal")))
    assert "error" in field_ai.suggest(b"x")                      # no key: off, never raises


# -------------------------------------------------------------- recovery --
def test_recovery_loads_projects_and_export(county, client, tmp_path):
    insp = _key("inspector")
    load = client.post("/ops/recovery/helene-yancey/load", headers=insp,
                       json={"capacity_cy": 40, "load_pct": 75, "material": "vegetative", "truck": "T-1"}).json()
    assert load["cy"] == 30.0
    assert client.post("/ops/recovery/helene-yancey/load", headers=insp,
                       json={"capacity_cy": 40, "load_pct": 140}).status_code == 400
    assert client.post("/ops/recovery/helene-yancey/project", headers=insp,
                       json={"title": "Bridge", "category": "C"}).status_code == 403
    pr = client.post("/ops/recovery/helene-yancey/project", headers=ADMIN,
                     json={"title": "Main St bridge", "category": "C", "estimated_usd": 250000}).json()
    client.post(f"/ops/recovery/helene-yancey/project/{pr['id']}", headers=ADMIN,
                json={"status": "obligated", "obligated_usd": 240000})
    got = client.get("/ops/recovery/helene-yancey", headers=ADMIN).json()
    assert got["summary"]["debris"]["cy"] == 30.0
    assert got["summary"]["projects"]["totals"]["obligated_usd"] == 240000
    assert got["projects"][0]["status"] == "obligated" and got["projects"][0]["estimated_usd"] == 250000
    client.post(f"/ops/recovery/helene-yancey/load/{load['id']}/void", headers=ADMIN, json={"reason": "duplicate"})
    assert recovery.summary("helene-yancey")["debris"]["loads"] == 0
    x = client.get("/ops/recovery/helene-yancey/export.xlsx", headers=ADMIN)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert client.get("/ops/recovery/BAD NAME", headers=ADMIN).status_code in (400, 404)


def test_field_uploads_and_suggestions_have_their_own_limits():
    assert guard.limit_for("POST", "/ops/field/reports")[0] == "field"
    assert guard.limit_for("POST", "/ops/field/suggest")[0] == "upstream"
    assert guard.limit_for("POST", "/ops/field/public")[0] == "lookup"


def test_inspector_keys_can_verify_and_viewers_cannot(county, client):
    body = {"area": "town", "ncr_id": IDS[3], "label": "minor", "worker": "typed name"}
    assert client.post("/ops/truth/judgments", json=body, headers=_key("viewer", "Vee")).status_code == 403
    r = client.post("/ops/truth/judgments", json=body, headers=_key("inspector", "Ines Park"))
    assert r.status_code == 200, r.text
    assert truth.load_judgments("town")[-1]["worker"] == "Ines Park"   # the key's name, not a typed one
