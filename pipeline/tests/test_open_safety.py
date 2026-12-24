"""An open server (NCR_OPEN_ACCESS=1): what an anonymous visitor writes is never
taken as official, private material stays private, and everything is capped."""
from __future__ import annotations

import csv
import uuid

import pytest
from test_county import ADMIN, IDS, X0, Y0, _photo, _post_report, client, county  # noqa: F401

from terratriage.ops import api, audit, field, field_ai, geocode_api, guard, jobs, truth


@pytest.fixture
def opened(county, monkeypatch):  # noqa: F811
    monkeypatch.setenv("NCR_OPEN_ACCESS", "1")
    monkeypatch.setattr(api, "LABELS", str(county / "labels"))
    monkeypatch.setenv("NCR_TRUTH_DIR", str(county / "truth"))
    guard.reset_daily()
    yield county
    guard.reset_daily()


def test_public_report_waits_and_its_photo_and_notes_stay_private(opened, client):  # noqa: F811
    rid = str(uuid.uuid4())
    r = _post_report(client, {}, rid=rid, level="destroyed", notes="family inside")
    assert r.status_code == 200 and r.json()["status"] == "unconfirmed"
    assert field.calls("town") == {}                         # the map and the counts do not move
    seen = client.get("/ops/field/reports").json()[0]
    assert not {"notes", "reporter", "ncr_id", "fd_id", "link_m"} & set(seen) and seen["lon"] == round(X0, 3)
    assert client.get(f"/ops/field/photo/{rid}.jpg").status_code == 401
    assert client.post(f"/ops/field/reports/{rid}/review", json={"level": "destroyed"}).status_code == 401
    assert client.get("/ops/field/referrals.csv").status_code == 401      # lists single homes
    assert client.get("/ops/field/referrals.csv", headers=ADMIN).status_code == 200
    # a key holder sees it all and can confirm it
    full = client.get("/ops/field/reports", headers=ADMIN).json()[0]
    assert full["notes"] == "family inside"
    assert client.get(f"/ops/field/photo/{rid}.jpg", headers=ADMIN).status_code == 200
    assert client.post(f"/ops/field/reports/{rid}/review", json={"level": "destroyed"}, headers=ADMIN).status_code == 200
    assert field.calls("town")


def test_keyed_report_is_still_an_inspectors(opened, client):  # noqa: F811
    assert _post_report(client, ADMIN).json()["status"] == "confirmed"


def test_public_labels_and_answers_are_not_ground_truth(opened, client):  # noqa: F811
    body = {"area": "town", "ncr_id": IDS[0], "label": "major", "labeler": "Anon"}
    assert client.post("/ops/labels", json=body).json()["suggestion"] is True
    assert not (opened / "labels" / "town.csv").exists()
    assert len(list(csv.DictReader(open(opened / "labels" / "public" / "town.csv")))) == 1
    assert client.get("/ops/labels/town").json() == []
    assert client.post("/ops/labels", json=body, headers=ADMIN).json()["suggestion"] is False
    for who in ("a", "b", "c"):
        assert client.post("/ops/truth/judgments", json={"area": "town", "ncr_id": IDS[1], "label": "major", "worker": who}).status_code == 200
    assert truth.consensus("town").get(IDS[1]) is None       # three strangers settle nothing
    assert len(truth.load_judgments("town", public=True)) == 3


def test_daily_caps_and_ai_budget(opened, client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("NCR_PUBLIC_DAILY_AI", "2,3")
    monkeypatch.setattr(field_ai, "suggest", lambda j: {"level": "major"})
    ask = lambda h: client.post("/ops/field/suggest", headers=h, files={"photo": ("p.jpg", _photo(), "image/jpeg")}).status_code  # noqa: E731
    assert [ask({}) for _ in range(3)] == [200, 200, 429]
    assert ask(ADMIN) == 200                                 # a key is not capped


def test_only_the_starter_or_a_key_stops_a_run(opened, client, monkeypatch):  # noqa: F811
    j = jobs.Job(id="abc123", area="x", event="e", name="n", lon=0, lat=0, half_m=400, owner="someone-else")
    monkeypatch.setitem(jobs._jobs, "abc123", j)
    monkeypatch.setattr(jobs, "_save", lambda: None)
    assert "owner" not in j.to_dict()
    assert client.delete("/ops/assess/abc123").status_code == 401
    assert client.delete("/ops/assess/abc123", headers=ADMIN).status_code == 200


def test_me_says_whether_a_key_is_in_use(opened, client):  # noqa: F811
    assert client.get("/ops/me").json()["keyed"] is False
    assert client.get("/ops/me", headers=ADMIN).json()["keyed"] is True


def test_oversized_bodies_are_refused(opened, client):  # noqa: F811
    big = "x" * (1024 * 1024 + 10)
    assert client.post("/ops/labels", content=big, headers={"content-type": "application/json"}).status_code == 413

    def stream():
        for _ in range(20):
            yield b"x" * 100_000
    assert client.post("/ops/labels", content=stream(), headers={"content-type": "application/json"}).status_code == 413


def test_audit_records_the_visitor_behind_the_proxy(monkeypatch):
    monkeypatch.setenv("NCR_PROXY_SECRET", "s")
    monkeypatch.setenv("NCR_CLIENT_IP_HEADER", "x-ncr-client-ip")

    class Q:
        headers = {"x-ncr-proxy": "s", "x-ncr-client-ip": "203.0.113.9"}
        client = type("C", (), {"host": "127.0.0.1"})()
    assert audit.client_addr(Q()) == "203.0.113.9"


def test_geocode_is_cached_and_fails_politely(opened, client, monkeypatch):  # noqa: F811
    calls = []

    def fake(url, **k):
        calls.append(k["params"]["q"])
        return [{"lat": "35.31", "lon": "-82.46", "addresstype": "town", "name": "Hendersonville",
                 "address": {"town": "Hendersonville", "county": "Henderson County", "state": "North Carolina"}}]
    monkeypatch.setattr("terratriage.ops.collect.base.http_json", fake)
    geocode_api._cache.clear()
    for q in ("Hendersonville", " hendersonville "):
        r = client.get("/ops/geocode", params={"q": q}).json()["results"]
    assert r == [{"label": "Hendersonville, Henderson County, North Carolina", "lon": -82.46, "lat": 35.31, "kind": "town"}]
    assert len(calls) == 1

    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr("terratriage.ops.collect.base.http_json", boom)
    assert client.get("/ops/geocode", params={"q": "Asheville"}).status_code == 502


def test_geocode_looks_in_north_carolina_first(monkeypatch):
    asked = []

    def fake(url, **k):
        asked.append((k["params"]["q"], k["params"]["bounded"]))
        if k["params"]["bounded"] == "1" and "Marion" not in k["params"]["q"]:
            return []
        return [{"lat": "35.68", "lon": "-82.0", "addresstype": "road", "name": "Main Street",
                 "address": {"city": "Marion", "state": "North Carolina"}}]
    monkeypatch.setattr("terratriage.ops.collect.base.http_json", fake)
    monkeypatch.setattr(geocode_api.time, "sleep", lambda s: None)
    geocode_api._cache.clear()
    assert geocode_api.search("200 Main St, Marion")
    assert geocode_api.search("Chicago Loop")
    assert geocode_api.search("Bristol, TN 37620")
    assert geocode_api.search("200 Main St, Marion NC")
    assert asked == [("200 Main St, Marion", "1"), ("Chicago Loop", "1"), ("Chicago Loop", "0"),
                     ("Bristol, TN 37620", "0"), ("200 Main St, Marion NC", "1")]


@pytest.mark.parametrize("q, elsewhere", [
    ("12 Oak Ct", False), ("Buncombe Co", False), ("Rocky Mt", False), ("200 Main St, Washington", False),
    ("5 River Rd, Marion NC", False), ("Virginia Ave, Asheville", False), ("28752", False),
    ("Bristol, TN", True), ("Bristol TN 37620", True), ("Marion, Virginia", True), ("Greenville South Carolina 29601", True),
])
def test_only_a_named_state_leaves_north_carolina(q, elsewhere):
    assert bool(geocode_api._OTHER_STATE.search(q)) is elsewhere


def test_a_grid_reference_is_read_here_and_never_sent_out(monkeypatch):
    def out(*a, **k):
        raise AssertionError("a grid reference went to the address service")
    monkeypatch.setattr("terratriage.ops.collect.base.http_json", out)
    r = geocode_api.search("17S LV 7512 3781")[0]
    assert r["kind"] == "grid" and abs(r["lat"] - 35.576) < 0.01 and abs(r["lon"] + 82.378) < 0.01
    assert geocode_api.search("17slv75123781")[0]["lat"] == r["lat"]


def test_the_building_index_is_read_once_and_warmed(opened, client):  # noqa: F811
    import threading
    field._index.update(key=None, cells={}, n=0)
    field.warm()
    for t in threading.enumerate():
        if t.name == "field-warm":
            t.join(20)
    assert field._index["key"] is not None and field.nearby(X0, Y0)
