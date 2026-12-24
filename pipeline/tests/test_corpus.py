"""History-and-benchmark corpus: level crosswalk, suppression, counts, routes. No network.

Fixture rows are trimmed copies of the OpenFEMA field layout as downloaded on
2026-12-07 (IHP valid registrations v2, NFIP claims v3, declarations v2); values
are synthetic.
"""

import json

import numpy as np
import pandas as pd
import pytest


def _ihp_rows():
    base = dict(disasterNumber=4827, damagedStateAbbreviation="NC", fips="37021", censusGeoid="370210030021",
                residenceType="H", inspnReturned=True, destroyed=False, highWaterLocation=None, waterLevel=0,
                foundationDamage=False, roofDamage=False, habitabilityRepairsRequired=False, rpfvl=0.0,
                grossIncome="$60,001-$120,000", specialNeeds=False)
    rows = []
    # 12 destroyed, 11 major by water depth, 10 minor by roof, 10 affected by basement water, 3 none
    rows += [{**base, "destroyed": True, "rpfvl": 90000.0}] * 12
    rows += [{**base, "highWaterLocation": "1", "waterLevel": 24, "rpfvl": 20000.0}] * 11
    rows += [{**base, "roofDamage": True, "rpfvl": 2000.0}] * 10
    rows += [{**base, "highWaterLocation": "B", "waterLevel": 10, "rpfvl": 300.0}] * 10
    rows += [{**base}] * 3
    rows += [{**base, "inspnReturned": False}] * 5
    # a manufactured home with any water on the floor is Major
    rows += [{**base, "residenceType": "M", "highWaterLocation": "1", "waterLevel": 2, "rpfvl": 5000.0}]
    # attic waterline is Destroyed even without the flag
    rows += [{**base, "highWaterLocation": "A", "waterLevel": 100, "rpfvl": 60000.0}]
    return rows


@pytest.fixture()
def corpus(tmp_path, monkeypatch):
    monkeypatch.setenv("NCR_CORPUS_DIR", str(tmp_path))
    raw = tmp_path / "raw"
    raw.mkdir()
    pd.DataFrame(_ihp_rows()).to_parquet(raw / "ihp_registrations.parquet", index=False)
    nfip = pd.DataFrame([
        dict(state="NC", countyCode="37021", yearOfLoss=2024, floodEvent="Hurricane Helene",
             amountPaidOnBuildingClaim=50000.0, amountPaidOnContentsClaim=1000.0,
             amountPaidOnIncreasedCostOfComplianceClaim=0.0)] * 15 + [
        dict(state="NC", countyCode="37021", yearOfLoss=2004, floodEvent="Tropical Storm Ivan",
             amountPaidOnBuildingClaim=1000.0, amountPaidOnContentsClaim=0.0,
             amountPaidOnIncreasedCostOfComplianceClaim=0.0)] * 4)
    nfip.to_parquet(raw / "nfip_claims.parquet", index=False)
    pd.DataFrame([dict(disasterNumber=4827, femaDeclarationString="DR-4827-NC", state="NC", fipsStateCode="37",
                       fipsCountyCode="021", designatedArea="Buncombe (County)", incidentType="Tropical Storm",
                       declarationTitle="TROPICAL STORM HELENE", declarationDate=pd.Timestamp("2024-09-28"),
                       incidentBeginDate=pd.Timestamp("2024-09-25"), incidentEndDate=pd.Timestamp("2024-12-18"),
                       ihProgramDeclared=True, iaProgramDeclared=False, paProgramDeclared=True,
                       hmProgramDeclared=True)]).to_parquet(raw / "declarations.parquet", index=False)
    pd.DataFrame([dict(OBJECTID=i, DMG_LEVEL=lv, DMG_TYPE="FL", ASMT_TYPE="RS", IMG_DATE=None,
                       EVENT_NAME="2018 Hurricane Michael", DIS_NUMBER="DR-4399", lon=-85.0, lat=30.0)
                  for i, lv in enumerate(["AFF", "MIN", "MAJ", "DES", "DES"])]).to_parquet(
        raw / "hgda_observed.parquet", index=False)
    from terratriage.ops.corpus import store
    store.build(log=lambda *_: None)
    return tmp_path


def test_level_crosswalk_and_suppression(corpus):
    df = pd.read_parquet(corpus / "derived" / "ihp_levels_by_county.parquet")
    r = df[df["disasterNumber"] == 4827].iloc[0]
    assert r["n_destroyed"] == 13          # 12 flagged + 1 attic waterline
    assert r["n_minor"] == 10 and r["n_affected"] == 10
    assert np.isnan(r["n_none"])           # 3 households: under the minimum, withheld
    assert r["n_inspected"] == 48 and r["n_registrations"] == 53
    # the manufactured home with 2 in of water is Major: 12 in all
    assert r["n_major"] == 12


def test_no_row_level_or_sensitive_fields_in_derived(corpus):
    for p in (corpus / "derived").glob("*.parquet"):
        cols = set(pd.read_parquet(p).columns)
        assert not cols & {"grossIncome", "specialNeeds", "applicantAge", "id", "damagedCity"}, p.name


def test_stats_headline_counts_files(corpus):
    from terratriage.ops.corpus import store
    st = store.stats()
    assert st["sources"]["ihp_registrations"]["records"] == 53
    assert st["sources"]["ihp_inspected"]["records"] == 48
    assert st["sources"]["nfip_claims"]["records"] == 19
    assert st["headline"]["records"] == 19 + 48 + 5
    assert "ia_large_disasters" not in st["headline"]["parts"]


def test_county_history_suppresses_small_nfip_cells(corpus):
    from terratriage.ops.corpus import store
    h = store.county_history("37021")
    assert h["declarations"][0]["declaration"] == "DR-4827-NC"
    assert h["inspections"][0]["destroyed"] == 13
    years = {y["year"] for y in h["nfip"]["years"]}
    assert years == {2024}                 # 2004 had 4 claims: withheld
    assert h["nfip"]["claims"] == 19       # the county total is 19, above the minimum


def test_dollars_by_level_and_money(corpus, monkeypatch):
    from terratriage.ops.corpus import store
    from terratriage.ops.response import money
    d = store.dollars_by_level("nc", "conventional")
    assert d["destroyed"]["p50"] == 90000.0 and d["destroyed"]["n"] == 13  # 12 flagged + the attic row
    monkeypatch.setenv("NCR_MONEY_IHP", "0")
    assert money.ihp_calibration() is None
    monkeypatch.setenv("NCR_MONEY_IHP", "1")
    assert money.ihp_calibration()["conventional"]["minor"]["p50"] == 2000.0


def test_benchmark_events(corpus):
    from terratriage.ops.corpus import store
    ev = store.events()
    assert ev[0]["event"] == "2018 Hurricane Michael" and ev[0]["n_destroyed"] == 2


def test_bg_compare_refuses_test_areas(tmp_path):
    from terratriage.ops.corpus import bg_compare
    for a in ("chimney_rock", "canton", "burnsville", "marshall", "altadena", "elsewhere"):
        with pytest.raises(PermissionError):
            bg_compare.compare(a, tmp_path)


def test_flood_baseline_and_metrics():
    from terratriage.ops.corpus import flood_model as fm
    # 12 in interior depth = 0 ft above a 1 ft first floor: 13.4 %
    assert fm.usace_baseline(np.array([12.0]))[0] == pytest.approx(0.134)
    assert fm.usace_baseline(np.array([0.0]))[0] == pytest.approx(0.025)
    assert list(fm.level_of(np.array([0.0, 0.05, 0.2, 0.3, 0.9]))) == [0, 1, 2, 3, 4]
    y = np.array([0.6, 0.1]); p = np.array([0.55, 0.1])
    m = fm.metrics(y, p, rc=np.array([100.0, 100.0]), acv=np.array([100.0, 100.0]), damage=np.array([60.0, 10.0]))
    assert m["level_exact"] == 1.0 and m["substantial_damage"]["f1"] == 1.0


def test_routes(corpus, monkeypatch):
    import os
    import sys

    from fastapi.testclient import TestClient
    from terratriage.ops import guard, keys
    monkeypatch.setenv("NCR_KEYS_FILE", str(corpus / "keys.json"))
    monkeypatch.setenv("TERRATRIAGE_TOKEN", "admin-token")
    monkeypatch.setenv("NCR_PUBLIC_READ", "1")
    for env in ("NCR_DEV_OPEN", "NCR_PROXY_SECRET"):
        monkeypatch.delenv(env, raising=False)
    keys._cache.update(mtime=None, rows=[])
    guard.LIMITER.reset()
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    import server
    c = TestClient(server.app)
    r = c.get("/ops/corpus/stats")
    assert r.status_code == 200 and r.json()["headline"]["records"] == 72
    assert c.get("/ops/corpus/county/37021").json()["inspections"][0]["minor"] == 10
    assert c.get("/ops/corpus/county/abc").status_code == 400
    assert c.get("/ops/corpus/events").json()["events"]
    assert "nfip_depth_damage" in c.get("/ops/corpus/models").json()
    assert json.dumps(c.get("/ops/corpus/county/37021").json()).find("grossIncome") == -1
