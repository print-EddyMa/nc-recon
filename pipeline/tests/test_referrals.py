"""Volunteer referral list (ops/disseminate/referrals.py, GET /ops/field/referrals.csv)."""
import csv
import io
import json

from terratriage.ops import field
from terratriage.ops.disseminate import referrals

from test_county import ADMIN, IDS, X0, Y0, _photo, client, county  # noqa: F401  (fixtures)


def test_work_type_rules():
    assert referrals.work_types("mud to the outlets, tree on the porch") == [("muck_out", "notes"),
                                                                            ("tree_removal", "notes")]
    assert ("debris", "evidence") in referrals.work_types("", ["H_LANDSLIDE_SOURCE"], "")
    assert referrals.work_types("", None, "Hurricane Helene")[0] == ("muck_out", "event")
    assert referrals.work_types("", None, "") == []


def _file(level, i, source="inspector", notes=""):
    return field.submit(rid=IDS[i], photo=_photo(), lon=X0 + i * 3e-4, lat=Y0, level=level, source=source,
                        reporter="Pat Jones", role="inspector", notes=notes, area="town", ncr_id=IDS[i])[0]


def test_referrals_rows_and_privacy(county, client, monkeypatch):
    monkeypatch.setattr(referrals, "OPS_OUT", str(county / "ops"))
    _file("major", 3, notes="mud in the crawlspace, call 555-0100")
    _file("minor", 4, source="resident")          # unconfirmed: left out
    _file("no_damage", 5)                         # not a lead
    rows = referrals.build(area="town", include_remote=True)
    field_rows = [r for r in rows if r["source"] == "field"]
    assert [r["level"] for r in field_rows] == ["major"]
    assert field_rows[0]["work_types"].startswith("muck_out")
    # remote leads: the three destroyed buildings, residential flag missing in the fixture -> none
    assert all(r["source"] == "field" for r in rows)

    r = client.get("/ops/field/referrals.csv?area=town", headers=ADMIN)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    body = r.text
    assert "Pat Jones" not in body and "555-0100" not in body and "crawlspace" not in body
    got = list(csv.DictReader(io.StringIO(body)))
    assert got[0]["level"] == "major" and got[0]["confirmed"] == "yes"


def test_remote_leads_residential_only(county, monkeypatch):
    monkeypatch.setattr(referrals, "OPS_OUT", str(county / "ops"))
    p = county / "ops" / "town.geojson"
    fc = json.loads(p.read_text())
    fc["features"][0]["properties"]["flags"] = {"residential": True}
    fc["features"][1]["properties"]["flags"] = {"residential": False}
    p.write_text(json.dumps(fc))
    rows = referrals.build(area="town", include_remote=True)
    assert [r["building_id"] for r in rows] == [IDS[0]]
    assert rows[0]["source"] == "remote" and rows[0]["confirmed"] == "no"
    assert "muck_out:event" in rows[0]["why"]      # event name "Test flood"


def test_referrals_need_a_worker_key(county, client):
    assert client.get("/ops/field/referrals.csv").status_code in (401, 403)
    assert client.get("/ops/field/referrals.csv?remote=1", headers=ADMIN).status_code == 400
