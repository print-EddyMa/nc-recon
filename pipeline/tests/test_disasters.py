"""Past-disaster search (ops/disasters.py): offline."""
from __future__ import annotations

import os
import sys

import pytest
from fastapi.testclient import TestClient

from terratriage.ops import disasters as d

HERE = os.path.dirname(os.path.abspath(__file__))


def row(decl, title, typ, began, ended="", fips="37023", state="NC"):
    return {"disasterNumber": int(decl.split("-")[1]), "declaration": f"{decl}-{state}", "state": state, "fips": fips,
            "incidentType": typ, "title": title, "began": began, "ended": ended}


ROWS = [
    row("EM-3617", "HURRICANE HELENE", "Tropical Storm", "2024-09-25", "2024-12-18"),
    row("DR-4827", "TROPICAL STORM HELENE", "Tropical Storm", "2024-09-25", "2024-12-18", "37111"),
    row("DR-4827", "TROPICAL STORM HELENE", "Tropical Storm", "2024-09-25", "2024-12-18", "37000"),
    row("DR-1292", "HURRICANE FLOYD & IRENE MAJOR DISASTER DECLARATIONS", "Hurricane", "1999-09-15", "1999-09-21"),
    row("EM-3146", "HURRICANE FLOYD EMERGENCY DECLARATIONS", "Hurricane", "1999-09-14", "1999-09-20"),
    row("DR-1969", "SEVERE STORMS, TORNADOES, AND FLOODING", "Severe Storm", "2011-04-16", "2011-04-16"),
    row("DR-4487", "COVID-19 PANDEMIC", "Biological", "2020-01-20"),
    row("DR-4085", "HURRICANE SANDY", "Hurricane", "2012-10-27", "2012-11-08", "36061", "NY"),
    row("DR-1", "TORNADO", "Tornado", "2011-04-27", "2011-04-27", "01001", "AL"),
]


@pytest.fixture(autouse=True)
def table(monkeypatch):
    monkeypatch.setattr(d, "_all", None)
    monkeypatch.setattr(d, "_rows", lambda: ROWS)
    from terratriage.ops.collect import incidents

    monkeypatch.setattr(incidents, "_cache", {})


def test_a_storm_declared_twice_is_one_disaster():
    nc = {e["title"]: e for e in d.listing("NC")}
    h = nc["Hurricane Helene"]
    assert h["declarations"] == ["DR-4827-NC", "EM-3617-NC"] and h["id"] == 4827
    assert h["fips"] == ["37023", "37111"]                       # tribal and statewide rows are not counties
    assert nc["Hurricane Floyd and Irene"]["began"] == "1999-09-14"
    assert not any("Covid" in t for t in nc)


@pytest.mark.parametrize("q,first", [
    ("helene", 4827), ("floyd 1999", 1292), ("DR-4827", 4827), ("4827", 4827), ("tornado 2011", 1969),
    ("sandy", 4085), ("hurricane sandy ny", 4085),
])
def test_search(q, first):
    assert d.search(q)[0]["id"] == first


def test_search_says_nothing_for_nonsense():
    assert d.search("zzqx") == [] and d.search("") == [] and d.search("the storm") == []


def test_a_new_copy_knows_every_past_disaster(monkeypatch, tmp_path):
    from terratriage.ops.corpus import store

    monkeypatch.undo()
    monkeypatch.setattr(store, "derived_dir", lambda: tmp_path)
    monkeypatch.setattr(d, "_all", None)
    assert d.search("hurricane floyd")[0]["began"].startswith("1999") and len(d.every()) > 3000
    d._all = None


def test_newer_declarations_come_from_the_feed(monkeypatch):
    from terratriage.ops.collect import incidents

    new = {"disaster_number": 5000, "declaration_type": "DR", "incident": "Flood", "title": "Severe storms and flooding",
           "date": "2026-12-20"}
    old = {**new, "disaster_number": 4827, "date": "2024-09-25", "incident": "Tropical Storm", "title": "Tropical Storm Helene"}
    monkeypatch.setattr(incidents, "_cache", {"NC": (0, {"declarations": [new, old]})})
    got = d.listing("NC")
    assert got[0]["id"] == 5000 and got[0]["hazard"] == "riverine_flood"
    assert sum(e["id"] == 4827 for e in got) == 1


def test_api(monkeypatch):
    sys.path.insert(0, os.path.join(HERE, ".."))
    import server

    monkeypatch.setattr(d, "detail", lambda n: None)
    c = TestClient(server.app)
    assert len(c.get("/ops/disasters").json()["disasters"]) == 3
    assert c.get("/ops/disasters?q=sandy").json()["disasters"][0]["state"] == "NY"
    assert c.get("/ops/disasters/12").status_code == 404


def test_photo_check_never_registers_the_event(monkeypatch):
    sys.path.insert(0, os.path.join(HERE, ".."))
    import server
    from terratriage.ops import jobs
    from terratriage.ops.plan import events

    def nothing(ev, lon, lat):
        raise LookupError("no post-event imagery covers this point")

    monkeypatch.setenv("NCR_DEV_OPEN", "1")
    monkeypatch.setattr(jobs, "choose_post_source", nothing)
    before = set(events.load_events())
    c = TestClient(server.app)
    r = c.post("/ops/coverage", json={"lon": -82.0, "lat": 35.7, "incident_begin": "2011-04-16", "hazards": ["tornado"]})
    assert r.status_code == 200 and r.json()["covered"] is False
    assert set(events.load_events()) == before
    assert c.post("/ops/coverage", json={"lon": -82.0, "lat": 35.7}).status_code == 400


def test_the_oldest_storms_have_the_names_people_know():
    got = d.group([dict(zip(("disasterNumber", "declaration", "state", "fips", "incidentType", "title", "began", "ended"),
                                    (28, "DR-28-NC", "NC", "37019", "Hurricane", "HURRICANE", "1954-10-17", "")))])
    assert got[0]["title"] == "Hurricane Hazel"
