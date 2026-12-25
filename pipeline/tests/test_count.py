"""Damage counts: the estimator (ops/count.py), the wave log (ops/survey.py)
and who may see and change what (ops/count_api.py)."""
import io
import json
import uuid
import zipfile

import numpy as np
import pytest

from terratriage.ops import count, survey
from test_county import ADMIN, _key, client, county  # noqa: F401 - fixtures

AT = "2026-10-01T12:00:00Z"


@pytest.fixture
def store(county, monkeypatch):  # noqa: F811
    monkeypatch.setenv("NCR_COUNT_DIR", str(county / "count"))
    return county


def _csv(n=800, seed=1):
    rng = np.random.default_rng(seed)
    rows = "\n".join(f"{35.6 + rng.random() * .03:.6f},{-82.4 + rng.random() * .03:.6f},{i} Main St" for i in range(n))
    return "Latitude,Longitude,Address\n" + rows


def _truth(doc, share=0.2):
    """Damage in the south-west corner and scattered beyond it."""
    rng = np.random.default_rng(5)
    return {h[0]: "destroyed" if h[2] < 35.606 or rng.random() < share / 4 else "minor" for h in doc["homes"]}


def _visits(cid, truth, skip=()):
    out = []
    for s in survey.state(cid, homes=True)["visits"]:
        for h in s["homes"]:
            if h["outcome"] is None and h["id"] not in skip:
                out.append({"id": str(uuid.uuid4()), "home": h["id"], "level": truth[h["id"]], "at": AT})
    return out


# ------------------------------------------------------------- estimator --
def test_a_full_visit_gives_the_exact_number():
    e = count.estimate([{"homes": 10, "hit": [2, 1], "seen": [5, 5], "lost": [0, 0]}])
    assert (e["found"], e["estimate"], e["low"], e["high"]) == (3, 3, 3, 3)


def test_unreached_homes_open_the_range_both_ways():
    seen = {"homes": 1000, "hit": [1, 0, 1, 0] * 10, "seen": [4] * 40, "lost": [0] * 40}
    lost = {**seen, "seen": [3] * 40, "lost": [1] * 40}
    a, b = count.estimate([seen]), count.estimate([lost])
    assert b["high"] > a["high"] and b["low"] <= a["low"] * 1.35
    assert b["high"] >= b["found"] + b["unreached"]


def test_a_part_of_the_list_nobody_visited_is_not_assumed_fine():
    e = count.estimate([{"homes": 50, "hit": [1], "seen": [4], "lost": [0]}, {"homes": 300, "hit": [], "seen": [], "lost": []}])
    assert not e["complete"] and e["high"] >= 300


def test_the_same_seed_draws_the_same_list_and_a_changed_list_shows():
    k = dict(ids=list(range(200)), lon=np.linspace(-82, -81.9, 200), lat=[35.6] * 200, score=[.1] * 200, stops=20, per_stop=4)
    a, b = count.plan(**k, seed=3), count.plan(**k, seed=3)
    assert a == b and count.plan(**k, seed=4)["fingerprint"] != a["fingerprint"]
    o = b["strata"][0]["order"]
    o[0], o[1] = o[1], o[0]
    assert count.fingerprint(b) != a["fingerprint"]


# --------------------------------------------------------------- the log --
def test_the_number_moves_only_when_a_wave_closes(store):
    doc = survey.create("Creek", {"kind": "list", "csv": _csv()}, "Pat", True, seed=1)
    cid, truth = doc["id"], _truth(doc)
    survey.open_wave(cid, "Pat", crews=3)
    v = _visits(cid, truth)
    assert len(v) == 160 and {s["crew"] for s in survey.state(cid, homes=True)["visits"]} == {1, 2, 3}
    survey.add_visits(cid, v[:100], "Pat")
    assert survey.state(cid)["looks"] == []
    with pytest.raises(ValueError):
        survey.open_wave(cid, "Pat")
    survey.close_wave(cid, "Pat")
    k = survey.state(cid)["looks"][0]
    assert (k["visited"], k["unreached"]) == (100, 60)
    survey.add_visits(cid, v[100:], "Pat")              # a phone finds signal after the wave closed
    k2 = survey.state(cid)["looks"][0]
    assert (k2["visited"], k2["unreached"]) == (160, 0) and k2["high"] - k2["low"] < k["high"] - k["low"]


def test_sent_twice_corrected_and_wrong_clock(store):
    doc = survey.create("Creek", {"kind": "list", "csv": _csv()}, "Pat", True, seed=1)
    cid = doc["id"]
    survey.open_wave(cid, "Pat")
    h = survey.state(cid, homes=True)["visits"][0]["homes"][0]["id"]
    v = {"id": str(uuid.uuid4()), "home": h, "level": "major", "at": "2099-01-01T00:00:00Z"}
    assert survey.add_visits(cid, [v], "Pat") == 1 and survey.add_visits(cid, [v], "Pat") == 0
    first = survey._progress(survey._log(cid))[1][h]
    assert first["at"] < "2099"                          # a fast clock is cut back to now
    survey.add_visits(cid, [{"id": str(uuid.uuid4()), "home": h, "level": "affected", "at": "2099-01-01T00:00:00Z"}], "Pat")
    assert survey._progress(survey._log(cid))[1][h]["level"] == "affected"
    assert sum(r["e"] == "visit" for r in survey._log(cid)) == 2      # both calls stay in the log
    never = next(g[0] for s in doc["plan"]["strata"] for g in s["order"][s["first_round"]:])
    with pytest.raises(ValueError):
        survey.add_visits(cid, [{"id": str(uuid.uuid4()), "home": never, "level": "major", "at": AT}], "Pat")


def test_to_the_end_and_checked_by_someone_else(store, tmp_path):
    doc = survey.create("Creek", {"kind": "list", "csv": _csv()}, "Pat", True, seed=1)
    cid, truth = doc["id"], _truth(doc)
    total = sum(v == "destroyed" for v in truth.values())
    for _ in range(12):
        survey.open_wave(cid, "Pat")
        survey.add_visits(cid, _visits(cid, truth), "Pat")
        survey.close_wave(cid, "Pat")
        if survey.state(cid)["advice"]["do"] == "finish":
            break
    survey.finish(cid, "Pat")
    st = survey.state(cid)
    k = st["looks"][-1]
    assert st["finished"] and k["low"] <= total <= k["high"] and (k["high"] - k["low"]) / 2 <= .3 * k["estimate"]
    with pytest.raises(ValueError):
        survey.add_visits(cid, [{"id": str(uuid.uuid4()), "home": doc["homes"][0][0], "level": "major", "at": AT}], "Pat")
    p = tmp_path / "x.zip"
    p.write_bytes(survey.export_zip(cid))
    assert survey.verify(str(p)) == []
    for name, old, new in (("log.jsonl", '"minor"', '"destroyed"'), ("plan.json", '"seed":1,', '"seed":2,')):
        bad = tmp_path / "bad.zip"
        with zipfile.ZipFile(p) as a, zipfile.ZipFile(bad, "w") as b:
            for n in a.namelist():
                t = a.read(n)
                b.writestr(n, t.decode().replace(old, new, 40).encode() if n == name else t)
        assert survey.verify(str(bad))


def test_a_late_result_shows_on_the_statement_and_still_checks(store, tmp_path):
    doc = survey.create("Creek", {"kind": "list", "csv": _csv()}, "Pat", True, seed=1)
    cid, truth = doc["id"], _truth(doc)
    survey.open_wave(cid, "Pat")
    v = _visits(cid, truth)
    survey.add_visits(cid, v[:120], "Pat")
    survey.close_wave(cid, "Pat")
    before = survey.state(cid)["asof"]
    survey.add_visits(cid, v[120:], "Pat")
    after = survey.state(cid)["asof"]
    assert (before["results"], after["results"]) == (120, 160) and (after["low"], after["high"]) != (before["low"], before["high"])
    assert "from 160 results received" in survey.sheet_html(cid)
    p = tmp_path / "x.zip"
    p.write_bytes(survey.export_zip(cid))
    assert survey.verify(str(p)) == []
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(p) as a, zipfile.ZipFile(bad, "w") as b:
        for n in a.namelist():
            b.writestr(n, json.dumps({**json.loads(a.read(n)), "low": 1}) if n == "stated.json" else a.read(n))
    assert "the statement says 1 to" in survey.verify(str(bad))[0]


def test_hard_to_reach_homes_come_before_more_visits(store):
    doc = survey.create("Creek", {"kind": "list", "csv": _csv()}, "Pat", True, seed=1)
    cid, truth = doc["id"], _truth(doc)
    for _ in range(3):
        survey.open_wave(cid, "Pat")
        v = _visits(cid, truth)
        for x in v[::4]:
            x["level"] = "unreached"
        survey.add_visits(cid, v, "Pat")
        survey.close_wave(cid, "Pat")
    a = survey.state(cid)["advice"]
    k = survey.state(cid)["looks"][-1]
    assert a["do"] == "reach" and a["homes"] == k["unreached"] and a["high"] - a["low"] < k["high"] - k["low"]


def test_lists_are_cleaned_and_short_ones_refused(store):
    homes, note = survey.homes_from_csv("\ufefflat,LON,name,damage\n35.6,-82.4,=1+1,Destroyed\n35.6,-82.4,again,\nx,y,z,\n35.7,-82.4,B,minor\n0,0,sea,\n")
    assert [h[0] for h in homes] == ["r1", "r4"] and homes[0][4] > homes[1][4] and "1 repeats" in note and "2 rows" in note
    with pytest.raises(ValueError, match="visit them all"):
        survey.create("x", {"kind": "list", "csv": _csv(20)}, "Pat", True)
    with pytest.raises(ValueError):
        survey.gather({"kind": "area", "area": "../../etc"})


# ------------------------------------------------------------- the routes --
def _new(client, headers, **kw):  # noqa: F811
    return client.post("/ops/count", json={"name": "Creek", "source": {"kind": "list", "csv": _csv()}, **kw}, headers=headers)


def test_a_county_count_over_http(store, client):  # noqa: F811
    H, view = _key("inspector"), _key("viewer", "Vic")
    r = client.post("/ops/count/preview", json={"kind": "list", "csv": _csv()}, headers=H).json()
    assert (r["homes"], r["first_wave_stops"], r["first_wave_homes"]) == (800, 40, 160)
    st = _new(client, H).json()
    cid = st["id"]
    assert st["official"] and _new(client, view).status_code == 403 and _new(client, {}).status_code == 401
    st = client.post(f"/ops/count/{cid}/wave", json={"crews": 2}, headers=H).json()
    v = [{"id": str(uuid.uuid4()), "home": h["id"], "level": "major" if i % 5 == 0 else "no_damage", "at": AT}
         for i, h in enumerate(h for s in st["visits"] for h in s["homes"])]
    assert client.get(f"/ops/count/{cid}/sheet.html", headers=H).status_code == 409
    assert client.post(f"/ops/count/{cid}/visits", json={"visits": v[:3]}, headers=view).status_code == 403
    assert client.post(f"/ops/count/{cid}/visits", json={"visits": v}, headers=H).json() == {"taken": 160}
    assert client.post(f"/ops/count/{cid}/visits", json={"visits": v}, headers=H).json() == {"taken": 0}
    k = client.post(f"/ops/count/{cid}/close", headers=H).json()["looks"][-1]
    assert k["found"] == 32 and k["low"] < 160 < k["high"]
    sheet = client.get(f"/ops/count/{cid}/sheet.html", headers=H)
    assert f"At least {k['low']} homes" in sheet.text and "—" not in sheet.text
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/ops/count/{cid}/export.zip", headers=H).content))
    assert set(z.namelist()) == {"count.html", "visits.csv", "plan.json", "log.jsonl", "stated.json", "README.txt"}
    log = [json.loads(x) for x in open(store / "audit.log")]
    drawn = next(i for i, x in enumerate(log) if x["action"] == "count_drawn")
    assert log[drawn]["fingerprint"] == st["fingerprint"] and any(x["action"] == "count_stated" for x in log[drawn:])
    assert client.get("/ops/count/" + "0" * 32, headers=H).status_code == 404
    assert client.get("/ops/count/..%2f..%2fkeys", headers=H).status_code == 404


def test_without_a_key_it_is_practice_and_county_homes_stay_private(store, client, monkeypatch):  # noqa: F811
    H = _key("inspector")
    cid = _new(client, H).json()["id"]
    client.post(f"/ops/count/{cid}/wave", json={}, headers=H)
    monkeypatch.setenv("NCR_OPEN_ACCESS", "1")
    seen = client.get(f"/ops/count/{cid}").json()
    assert "visits" not in seen and seen["homes"] == 800
    assert client.get(f"/ops/count/{cid}/export.zip").status_code == 401
    assert client.get(f"/ops/count/{cid}/homes").status_code == 401
    for path in ("wave", "close", "finish"):
        assert client.post(f"/ops/count/{cid}/{path}", json={}).status_code == 401
    p = _new(client, {}).json()
    assert p["official"] is False
    st = client.post(f"/ops/count/{p['id']}/wave", json={}).json()
    assert st["visits"] and [c["id"] for c in client.get("/ops/count").json()] == [cid]


def test_the_packet_carries_the_count_but_not_the_homes_to_strangers(store, client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(survey, "MIN_HOMES", 4)
    monkeypatch.setattr(survey, "OPS_OUT", str(store / "ops"))
    doc = survey.create("Town", {"kind": "area", "area": "town"}, "Pat", True, seed=1)
    cid = doc["id"]
    assert len(doc["homes"]) == 6
    survey.open_wave(cid, "Pat")
    survey.add_visits(cid, _visits(cid, {h[0]: "major" for h in doc["homes"]}), "Pat")
    survey.close_wave(cid, "Pat")
    assert set(survey.for_packet("town", homes=True)) == {"town_count.html", "town_count_visits.csv"}
    assert set(survey.for_packet("town", homes=False)) == {"town_count.html"}
    assert survey.for_packet("elsewhere", homes=True) == {}
