"""Results from the crews' own form (ops/crewfile.py), drills and paper lists
(ops/crewsheet.py), and what the count store does when things go wrong."""
import csv
import io
import json
import os
import zipfile

import pytest

from terratriage.ops import crewfile, crewsheet, ratings, survey
from test_count import _csv, _truth, store  # noqa: F401 - fixtures
from test_county import ADMIN, client, county  # noqa: F401 - fixtures

FORM = {"no_damage": "Structure - Unaffected", "affected": "Structure - Affected", "minor": "Structure - Minor", "major": "Structure - Major",
        "destroyed": "Structure - Destroyed", "cannot_tell": "Structure - Unknown"}
HEAD = ["ObjectID", "GlobalID", "Event Name", "Team Name", "Address or Location", "Structural Damage", "Damage Comments", "Follow-Up",
        "CreationDate", "Creator", "EditDate", "Editor", "x", "y"]


@pytest.fixture
def out(store):  # noqa: F811
    """A count with its first wave out, and the homes on the visit list."""
    doc = survey.create("Creek", {"kind": "list", "csv": _csv()}, "Pat", True, seed=1)
    survey.open_wave(doc["id"], "Pat", 2)
    homes = [h for s in survey.state(doc["id"], homes=True)["visits"] for h in s["homes"]]
    return doc, homes


def _row(h, level, gid, note="", when="1/2/2099 3:04:05 PM", event="Creek flood", edit="", dx=0.0, addr=""):
    return ["1", gid, event, "A", addr, FORM.get(level, level), note, "", when, "pat", edit, "pat", h["lon"] + dx, h["lat"]]


def _file(rows, head=HEAD):
    b = io.StringIO()
    w = csv.writer(b)
    w.writerow(head)
    w.writerows(rows)
    return "\ufeff" + b.getvalue()


def _load(doc, rows, save=True, **k):
    return survey.load_file(doc["id"], "Pat", _file(rows), save, **k)


def test_the_states_form_loads_by_code(out):
    doc, homes = out
    truth = _truth(doc)
    rows = [_row(h, truth[h["id"]], f"g{i}", f"{h['code'].lower()} porch gone") for i, h in enumerate(homes)]
    look = _load(doc, rows, save=False)
    assert (look["new"], look["homes"], look["coded"], look["ask"]) == (160, 160, 160, [])
    assert not survey.state(doc["id"], homes=True)["visits"][0]["homes"][0]["outcome"]       # a look saves nothing
    _load(doc, rows)
    got = {h["id"]: h["outcome"] for s in survey.state(doc["id"], homes=True)["visits"] for h in s["homes"]}
    assert got == {h["id"]: truth[h["id"]] for h in homes}
    again = _load(doc, rows)
    assert (again["new"], again["changed"], again["same"]) == (0, 0, 160)


def test_a_record_corrected_in_the_form_is_corrected_here(out):
    doc, homes = out
    a, b = homes[0], homes[9]
    calls = lambda: survey._progress(survey._log(doc["id"]))[1]  # noqa: E731
    _load(doc, [_row(a, "major", "g1", a["code"])])
    assert _load(doc, [_row(a, "minor", "g1", a["code"])])["changed"] == 1
    assert calls()[a["id"]]["level"] == "minor"
    _load(doc, [_row(a, "major", "g1", a["code"])])               # and back again
    assert calls()[a["id"]]["level"] == "major"
    _load(doc, [_row(b, "major", "g1", b["code"])])               # it was the wrong home
    assert a["id"] not in calls() and calls()[b["id"]]["level"] == "major"


def test_a_pin_on_a_home_another_crew_coded_is_asked():
    homes = crewfile.Homes([["a", -82.4, 35.6, ""], ["b", -82.4 + 25 / 90600, 35.6, ""], ["c", -82.39, 35.6, ""]], {"a": "R1A", "b": "R1B"})
    head = "GlobalID,Structural Damage,Damage Comments,y,x\n"
    text = head + "1,Structure - Major,R1A roof,35.6,-82.4\n2,Structure - Unaffected,,35.6,-82.39998\n"
    got = crewfile.sort_out(text, homes, "2026-01-01T00:00:00Z")
    assert [(t["home"], t["level"]) for t in got["take"]] == [("a", "major")]     # not overwritten by the house next door
    r = got["ask"][0]
    assert [h["id"] for h in r["homes"]] == ["a", "b"]
    got = crewfile.sort_out(text, homes, "2026-01-01T00:00:00Z", picks={r["src"]: "b"})
    assert not got["ask"] and {t["home"]: t["level"] for t in got["take"]} == {"a": "major", "b": "no_damage"}
    same = crewfile.sort_out(text.replace("Unaffected", "Major"), homes, "2026-01-01T00:00:00Z")
    assert not same["ask"]                                                        # two crews agree: nothing to ask


def test_a_home_nobody_drew_never_counts(out):
    doc, homes = out
    drawn = {h["id"] for h in homes}
    other = [h for h in doc["homes"] if h[0] not in drawn][:30]
    got = _load(doc, [_row({"lon": h[1], "lat": h[2]}, "destroyed", f"n{i}", addr=h[3]) for i, h in enumerate(other)])
    assert got["undrawn"] == 30 and got["new"] == 0


def test_a_pin_between_a_drawn_home_and_its_neighbour_is_asked(store):  # noqa: F811
    homes = [["a", -82.4, 35.6, "", .1], ["b", -82.39985, 35.6, "", .1], ["c", -82.39, 35.6, "", .1]]      # a and b are 13 m apart
    H = crewfile.Homes(homes, {"a": "R1A"})
    assert H.match((-82.39993, 35.6), "", "", False) == ("ask", ["b", "a"]) or H.match((-82.39993, 35.6), "", "", False)[0] == "ask"
    assert H.match((-82.39, 35.6), "", "", False) == ("undrawn", "c")
    assert H.match((-82.3950, 35.6), "", "", False)[0] == "off"
    assert H.match((-82.39993, 35.6), "R1A door gone", "", False) == ("home", "a")
    assert H.match((-82.39, 35.6), "R1A door gone", "", False)[0] == "ask"                                 # the code and the pin disagree
    assert H.match((-82.39, 35.6), "R1A door gone", "", True) == ("home", "a")                             # a drill: everyone sits in one room


def test_asked_records_are_settled_by_a_person(out):
    doc, homes = out
    a = homes[0]
    row = _row(a, "major", "g1", f"{a['code']} or {homes[5]['code']}")
    ask = _load(doc, [row])["ask"]
    assert {h["code"] for h in ask[0]["homes"]} >= {a["code"], homes[5]["code"]}
    assert _load(doc, [row], picks={ask[0]["src"]: a["id"]})["new"] == 1
    assert _load(doc, [_row(a, "major", "g2", "R1A R2A")], picks={"x": "y"})["new"] == 0


def test_many_records_on_one_spot_are_not_one_home(out):
    doc, homes = out
    got = _load(doc, [_row(homes[0], lv, f"g{i}") for i, lv in enumerate(["major", "minor", "destroyed", "affected"])])
    assert got["new"] == 0 and len(got["ask"]) == 4


def test_old_records_and_other_events_stay_out(out):
    doc, homes = out
    h = homes[0]
    assert _load(doc, [_row(h, "major", "g1", h["code"], when="9/28/2024 1:00:00 PM")], save=False)["older"] == 1
    assert _load(doc, [_row(h, "major", "g1", h["code"], when="9/28/2024 1:00:00 PM")], save=False, older=True)["new"] == 1
    two = [_row(h, "major", "g1", h["code"], when="9/28/2098 1:00:00 PM", event="Helene"), _row(homes[1], "minor", "g2", homes[1]["code"])]
    got = _load(doc, two, save=False)
    assert (got["event"], got["new"], got["other_event"]) == ("Creek flood", 1, 1)
    assert _load(doc, two, save=False, event="")["new"] == 2


def test_columns_are_found_by_name_and_by_what_they_hold(out):
    doc, homes = out
    h = homes[0]
    x, y = crewfile.math.radians(h["lon"]) * 6378137, crewfile.math.log(crewfile.math.tan(crewfile.math.pi / 4 + crewfile.math.radians(h["lat"]) / 2)) * 6378137
    f = _file([["Major Damage", x, y, h["code"]]], ["How bad is it?", "X", "Y", "Notes"])               # Web Mercator, a renamed question
    assert survey.load_file(doc["id"], "Pat", f, False)["new"] == 1
    d, m = int(abs(h["lon"])), (abs(h["lon"]) % 1) * 60
    f = _file([["Destroyed", f"{int(h['lat'])}° {(h['lat'] % 1) * 60:.4f}' N", f"{d}° {m:.4f}' W", h["code"]]], ["Damage Level", "Latitude", "Longitude", "Notes"])
    assert survey.load_file(doc["id"], "Pat", f, False)["new"] == 1
    f = _file([["Leaning a lot", h["lat"], h["lon"], h["code"]]], ["Damage", "Lat", "Lon", "Notes"])
    assert survey.load_file(doc["id"], "Pat", f, False)["columns"]["level"] is None
    got = survey.load_file(doc["id"], "Pat", f, False, col={"level": "Damage"}, levels={"Leaning a lot": "major"})
    assert got["new"] == 1 and got["levels"] == [{"value": "Leaning a lot", "records": 1, "as": "major"}]


@pytest.mark.parametrize("said,means", [
    ("Structure - Unaffected", "no_damage"), ("No Damage", "no_damage"), ("no_damage", "no_damage"), ("Structure - Affected", "affected"), ("MAJOR", "major"),
    ("Minor Damage", "minor"), ("Structure - Unknown", "cannot_tell"), ("Inaccessible", "unreached"), ("Destroyed", "destroyed"),
    ("Road - Washed out", None), ("", None), ("Damage", None), ("Major road damage", None)])
def test_words_for_damage(said, means):
    assert crewfile.outcome(said) == means


@pytest.mark.parametrize("text", ["", "PK\x03\x04zip", "Damage\nMajor", "a,b\n"])
def test_a_file_that_is_not_a_list_says_so(text):
    with pytest.raises(ValueError):
        crewfile.read(text)


def test_homes_the_list_does_not_have_are_reported_not_counted(out):
    doc, homes = out
    edge = max(doc["homes"], key=lambda h: h[2])
    row = _row({"lon": edge[1], "lat": edge[2] + 0.001}, "destroyed", "g1")
    assert _load(doc, [row])["off"] == 1
    assert survey.state(doc["id"])["off_list"] == 1
    _load(doc, [_row(homes[0], "destroyed", "g1", homes[0]["code"])])        # the pin was wrong: it was a home on the list
    assert survey.state(doc["id"])["off_list"] == 0


# ------------------------------------------------------------------ drill --
def test_a_drill_from_list_to_sealed_answer(store, client):  # noqa: F811
    r = client.post("/ops/count", headers=ADMIN, json={"name": "January drill", "source": {"kind": "list", "csv": _csv(300)}, "drill": "flood"}).json()
    cid = r["id"]
    assert r["drill"] == "flood" and not r["official"] and r["truth"] is None
    assert client.post(f"/ops/count/{cid}/wave", headers=ADMIN, json={"crews": 3}).status_code == 200
    cards = client.get(f"/ops/count/{cid}/cards.html", headers=ADMIN).text
    paper = crewsheet.crew_list(cid, maps=False)
    assert "DRILL" in cards and "DRILL" in paper
    ans = survey._answer(cid)
    st = client.get(f"/ops/count/{cid}", headers=ADMIN).json()
    homes = [h for s in st["visits"] for h in s["homes"]]
    assert all(f"<b>{h['code']}</b>" in cards for h in homes) and all(h["code"] in paper for h in homes)
    z = lambda: zipfile.ZipFile(io.BytesIO(client.get(f"/ops/count/{cid}/export.zip", headers=ADMIN).content))  # noqa: E731
    # everyone is in one room, so the pins mean nothing: the codes do
    rows = [_row({"lon": -78.6, "lat": 35.7}, ans[h["id"]][0], f"g{i}", h["code"]) for i, h in enumerate(homes) if not ans[h["id"]][1]]
    got = client.post(f"/ops/count/{cid}/import", headers=ADMIN, json={"csv": _file(rows), "save": True}).json()
    assert got["new"] == len(rows)
    client.post(f"/ops/count/{cid}/close", headers=ADMIN)
    assert "answer.json" not in z().namelist() and "The sealed answer" not in client.get(f"/ops/count/{cid}/sheet.html", headers=ADMIN).text
    assert client.get(f"/ops/count/{cid}", headers=ADMIN).json()["truth"] is None
    done = client.post(f"/ops/count/{cid}/finish", headers=ADMIN).json()
    assert done["truth"] == sum(v[0] in survey.SEVERE for v in ans.values()) and done["result"]["right"] == len(rows)
    text = client.get(f"/ops/count/{cid}/sheet.html", headers=ADMIN).text
    assert "DRILL" in text and "The sealed answer" in text and "—" not in text
    p = store / "drill.zip"
    p.write_bytes(client.get(f"/ops/count/{cid}/export.zip", headers=ADMIN).content)
    assert survey.verify(str(p)) == []
    assert survey.listing() == [] and survey.for_area("t") is None


def test_the_cards_never_name_the_level_and_every_kind_has_one():
    for hz, levels in ratings.CARDS.items():
        assert set(levels) == set(survey.FEMA) == set(ratings.GUIDE)
        for lv, both in levels.items():
            for text in (*both[0], *both[1]):
                assert not any(w in text.lower() for w in ("minor", "major", "destroyed", "affected")), text


# ------------------------------------------------------- when things break --
def test_a_line_cut_short_by_a_crash_is_dropped_and_sent_again(out):
    doc, homes = out
    p = os.path.join(survey._dir(doc["id"]), "log.jsonl")
    v = {"id": "a" * 32, "home": homes[0]["id"], "level": "major", "at": "2026-10-01T12:00:00Z"}
    survey.add_visits(doc["id"], [v], "Pat")
    size = os.path.getsize(p)
    os.truncate(p, size - 20)                                                   # the power went half way through
    assert survey.state(doc["id"], homes=True)["visits"]
    assert survey.add_visits(doc["id"], [v], "Pat") == 1                        # the phone was never told, so it sends it again
    assert survey.add_visits(doc["id"], [v], "Pat") == 0
    assert survey._progress(survey._log(doc["id"]))[1][homes[0]["id"]]["level"] == "major"


def test_a_damaged_line_in_the_middle_is_not_ignored(out):
    doc, _ = out
    p = os.path.join(survey._dir(doc["id"]), "log.jsonl")
    lines = open(p).read().splitlines()
    open(p, "w").write("\n".join([lines[0], lines[1][5:], ""]))
    with pytest.raises(ValueError):
        survey._log(doc["id"])


def test_a_full_disk_leaves_the_log_as_it_was(out, monkeypatch):
    doc, homes = out
    p = os.path.join(survey._dir(doc["id"]), "log.jsonl")
    before = open(p).read()
    monkeypatch.setattr(survey.os, "fsync", lambda fd: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    v = {"id": "b" * 32, "home": homes[0]["id"], "level": "major", "at": "2026-10-01T12:00:00Z"}
    with pytest.raises(OSError):
        survey.add_visits(doc["id"], [v], "Pat")
    assert open(p).read() == before
    with pytest.raises(OSError):
        survey.create("Full", {"kind": "list", "csv": _csv()}, "Pat", True)
    assert len(os.listdir(survey.store_dir())) == 1


def test_a_full_disk_is_said_to_the_phone(store, client, monkeypatch):  # noqa: F811
    cid = client.post("/ops/count", headers=ADMIN, json={"name": "Creek", "source": {"kind": "list", "csv": _csv()}}).json()["id"]
    st = client.post(f"/ops/count/{cid}/wave", headers=ADMIN, json={"crews": 1}).json()
    monkeypatch.setattr(survey, "_append", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    v = {"id": "c" * 32, "home": st["visits"][0]["homes"][0]["id"], "level": "major", "at": "2026-10-01T12:00:00Z"}
    assert client.post(f"/ops/count/{cid}/visits", headers=ADMIN, json={"visits": [v]}).status_code == 507


def test_a_county_sized_file_is_taken(store, client):  # noqa: F811
    big = _csv(30_000)
    big = big.replace(" Main St", " Main St with a long note about the place" + "x" * 20)
    assert len(big) > 1_500_000
    assert client.post("/ops/count/preview", headers=ADMIN, json={"kind": "list", "csv": big}).json()["homes"] > 25_000


def test_a_county_count_takes_results_from_key_holders_only(store, client):  # noqa: F811
    cid = client.post("/ops/count", headers=ADMIN, json={"name": "Creek", "source": {"kind": "list", "csv": _csv()}}).json()["id"]
    client.post(f"/ops/count/{cid}/wave", headers=ADMIN, json={"crews": 1})
    assert client.post(f"/ops/count/{cid}/import", json={"csv": "a,b\n1,2"}).status_code == 401
    assert client.get(f"/ops/count/{cid}/list.html").status_code == 401


def test_backup_and_restore_bring_a_count_back(out, tmp_path):
    import subprocess
    import sys

    doc, homes = out
    survey.add_visits(doc["id"], [{"id": "d" * 32, "home": homes[0]["id"], "level": "major", "at": "2026-10-01T12:00:00Z"}], "Pat")
    run = os.path.join(os.path.dirname(__file__), "..", "scripts", "run.py")
    none = {k: str(tmp_path / "none" / k) for k in ("NCR_LABELS_DIR", "NCR_OPS_REGISTRY", "NCR_AUDIT_LOG", "NCR_OWNER_REVOKED", "NCR_OPS_OUT", "NCR_RUNS_DIR",
                                                    "NCR_CALIBRATION_DIR", "NCR_FIELD_DIR", "NCR_RECOVERY_DIR", "NCR_TRUTH_DIR", "NCR_KEYS_FILE")}
    env = {**os.environ, **none, "NCR_COUNT_DIR": survey.store_dir()}
    a = str(tmp_path / "b.tar.gz")
    assert subprocess.run([sys.executable, run, "ops-backup", "--out", a], env=env, capture_output=True).returncode == 0
    refused = subprocess.run([sys.executable, run, "ops-restore", a], env=env, capture_output=True, text=True)
    assert refused.returncode and "nothing was changed" in refused.stderr
    new = str(tmp_path / "back" / "count")
    assert subprocess.run([sys.executable, run, "ops-restore", a], env={**env, "NCR_COUNT_DIR": new}, capture_output=True).returncode == 0
    os.environ["NCR_COUNT_DIR"] = new                      # the fixture puts it back
    assert survey._progress(survey._log(doc["id"]))[1][homes[0]["id"]]["level"] == "major"
    assert json.load(open(os.path.join(new, doc["id"], "plan.json")))["plan"] == doc["plan"]
