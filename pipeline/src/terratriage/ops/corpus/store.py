"""DuckDB over the raw parquet, and the derived (suppressed) tables NC Recon serves.

Nothing here returns a row-level IHP record. ``build()`` writes aggregates only,
with every cell under ``MIN_CELL`` households suppressed before it is written.

FEMA level from an IHP inspection
---------------------------------
FEMA publishes the five degree-of-damage levels as observable criteria in the
Individual Assistance damage matrix of the Preliminary Damage Assessment Guide
(July 1, 2025 edition, appendix "Individual Assistance damage matrix",
https://www.fema.gov/sites/default/files/documents/fema_pda_individual-assistance-damage-matrix.pdf).
For flooding the matrix keys the level to the waterline in an essential living
space: below the floor system (Affected), in the living space below the
electrical outlets (Minor), at or above the outlets (Major), at or above the
ceiling (Destroyed). The 2021 edition gave the outlet line as 18 inches.

IHP registrations do not carry a level. They carry what the FEMA inspector
recorded. The crosswalk below is **NC Recon's inference** from those fields to
the matrix, not a FEMA product:

========== =============================================================
Destroyed  ``destroyed`` is true (OpenFEMA's definition of the flag matches
           the matrix: two or more major structural components, only the
           foundation left, water to the roof, imminent collapse), or the
           high-water mark is in the attic or over the roof (waterline at or
           above the ceiling).
Major      high-water mark on a living floor (1st, 2nd, 3rd) at 18 inches or
           more; any water on the living floor of a manufactured home or
           travel trailer (the matrix puts water above a manufactured home's
           floor system at Major); or verified foundation damage.
Minor      water on a living floor below 18 inches; or roof damage; or the
           inspector recorded that repairs are needed for habitability.
Affected   some FEMA-verified real-property loss (``rpfvl`` > 0) or water
           only below the living space (basement, crawlspace, access road),
           and none of the above.
none       inspected, no verified loss and none of the above. FEMA's matrix
           has no "no damage" row for a registration; kept separate.
========== =============================================================

``waterLevel`` is "total depth of water affected the damaged dwelling, in
inches" (OpenFEMA field definition); whether it is measured from the floor or
from grade is not stated, so the 18 inch rule is approximate.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

from . import MIN_CELL, derived_dir, raw_dir

LEVELS = ("affected", "minor", "major", "destroyed")
TUNE_COUNTIES = {"37021": "Buncombe", "37111": "McDowell", "37121": "Mitchell"}

# SQL CASE implementing the table in the module docstring.
LEVEL_SQL = """
CASE
  WHEN NOT coalesce(inspnReturned, false) THEN NULL
  WHEN coalesce(destroyed, false) OR highWaterLocation IN ('A', 'R') THEN 'destroyed'
  WHEN (highWaterLocation IN ('1', '2', '3') AND coalesce(waterLevel, 0) >= 18)
    OR (residenceType IN ('M', 'T') AND highWaterLocation IN ('1', '2', '3') AND coalesce(waterLevel, 0) > 0)
    OR coalesce(foundationDamage, false) THEN 'major'
  WHEN (highWaterLocation IN ('1', '2', '3') AND coalesce(waterLevel, 0) > 0)
    OR coalesce(roofDamage, false) OR coalesce(habitabilityRepairsRequired, false) THEN 'minor'
  WHEN coalesce(rpfvl, 0) > 0 OR highWaterLocation IN ('B', 'N', 'S', 'O') THEN 'affected'
  ELSE 'none'
END
"""


def connect():
    import duckdb

    c = duckdb.connect()
    c.execute("SET threads TO 4")
    c.execute("SET enable_progress_bar = false")
    rd = raw_dir()
    for name in ("nfip_claims", "ihp_registrations", "ia_large_disasters", "declarations",
                 "hgda_observed", "dins"):
        p = rd / f"{name}.parquet"
        if p.exists():
            c.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet('{p.as_posix()}')")
    return c


def _have(c, name: str) -> bool:
    return bool(c.execute("SELECT count(*) FROM information_schema.tables WHERE table_name = ?",
                          [name]).fetchone()[0])


def suppress(df, count_cols: list[str], values: dict[str, list[str]] | None = None):
    """Withhold every nonzero count under MIN_CELL, and the dollar columns tied to it."""
    import numpy as np

    df = df.copy()
    for col in count_cols:
        small = df[col].notna() & (df[col] < MIN_CELL) & (df[col] > 0)
        df[col] = df[col].astype("float64")
        df.loc[small, col] = np.nan
        for v in (values or {}).get(col, []):
            df[v] = df[v].astype("float64")
            df.loc[small, v] = np.nan
    return df


def build(log: Callable[[str], None] = print) -> dict[str, Any]:
    dd = derived_dir()
    dd.mkdir(parents=True, exist_ok=True)
    c = connect()
    out: dict[str, Any] = {}
    t0 = time.time()

    if _have(c, "ihp_registrations"):
        c.execute(f"""CREATE TEMP TABLE ihp_l AS SELECT disasterNumber, damagedStateAbbreviation AS state,
                      fips, censusGeoid, residenceType, rpfvl, {LEVEL_SQL} AS level
                      FROM ihp_registrations""")
        piv = ", ".join(f"count(*) FILTER (WHERE level = '{lv}') AS n_{lv}" for lv in LEVELS + ("none",))
        dol = ", ".join(f"sum(rpfvl) FILTER (WHERE level = '{lv}') AS rpfvl_{lv}" for lv in LEVELS)
        for grain, keys in (("county", "disasterNumber, state, fips"),
                            ("block_group", "disasterNumber, state, fips, censusGeoid")):
            df = c.execute(f"""SELECT {keys}, count(*) AS n_registrations,
                               count(level) AS n_inspected, {piv}, {dol}
                               FROM ihp_l GROUP BY ALL""").df()
            cols = ["n_registrations", "n_inspected"] + [f"n_{lv}" for lv in LEVELS + ("none",)]
            df = suppress(df, cols, {f"n_{lv}": [f"rpfvl_{lv}"] for lv in LEVELS})
            df.to_parquet(dd / f"ihp_levels_by_{grain}.parquet", index=False)
            log(f"  ihp_levels_by_{grain}: {len(df):,} cells")
        # Dollars per level, national / NC / Helene NC, by residence group. Only
        # inspections with a verified loss (rpfvl > 0): FEMA records no loss for
        # many insured homes, so zeros say "IHP paid nothing", not "no damage".
        # ``share_with_loss`` keeps the zeros visible.
        cal = c.execute(f"""SELECT scope, home, level, count(*) AS n_inspected,
                count(*) FILTER (WHERE rpfvl > 0) AS n,
                count(*) FILTER (WHERE rpfvl > 0) / count(*) AS share_with_loss,
                quantile_cont(rpfvl, 0.25) FILTER (WHERE rpfvl > 0) AS p25,
                quantile_cont(rpfvl, 0.5) FILTER (WHERE rpfvl > 0) AS p50,
                quantile_cont(rpfvl, 0.75) FILTER (WHERE rpfvl > 0) AS p75,
                avg(rpfvl) FILTER (WHERE rpfvl > 0) AS mean
            FROM (SELECT 'us' AS scope, CASE WHEN residenceType IN ('M','T') THEN 'manufactured' ELSE 'conventional' END AS home, level, rpfvl FROM ihp_l
                  UNION ALL SELECT 'nc', CASE WHEN residenceType IN ('M','T') THEN 'manufactured' ELSE 'conventional' END, level, rpfvl FROM ihp_l WHERE state = 'NC'
                  UNION ALL SELECT 'helene_nc', CASE WHEN residenceType IN ('M','T') THEN 'manufactured' ELSE 'conventional' END, level, rpfvl FROM ihp_l WHERE disasterNumber = 4827 AND state = 'NC')
            WHERE level IS NOT NULL GROUP BY ALL ORDER BY scope, home, level""").df()
        cal = cal[cal["n"] >= MIN_CELL]
        cal.to_parquet(dd / "ihp_dollars_by_level.parquet", index=False)
        out["ihp_inspected"] = int(c.execute("SELECT count(level) FROM ihp_l").fetchone()[0])
        log(f"  ihp_dollars_by_level: {len(cal)} rows")

    if _have(c, "nfip_claims"):
        paid = ("sum(coalesce(amountPaidOnBuildingClaim, 0) + coalesce(amountPaidOnContentsClaim, 0)"
                " + coalesce(amountPaidOnIncreasedCostOfComplianceClaim, 0))")
        for grain, key in (("year", "yearOfLoss AS year"), ("event", "floodEvent AS event")):
            where = "countyCode IS NOT NULL" + (" AND floodEvent IS NOT NULL" if grain == "event" else "")
            df = c.execute(f"""SELECT state, countyCode AS fips, {key}, count(*) AS n_claims, {paid} AS paid_usd
                FROM nfip_claims WHERE {where} GROUP BY ALL""").df()
            df = suppress(df, ["n_claims"], {"n_claims": ["paid_usd"]})
            df.to_parquet(dd / f"nfip_by_county_{grain}.parquet", index=False)
            log(f"  nfip_by_county_{grain}: {len(df):,} cells")
        df = c.execute(f"""SELECT state, countyCode AS fips, count(*) AS n_claims, {paid} AS paid_usd
            FROM nfip_claims WHERE countyCode IS NOT NULL GROUP BY ALL""").df()
        suppress(df, ["n_claims"], {"n_claims": ["paid_usd"]}).to_parquet(dd / "nfip_by_county.parquet", index=False)

    if _have(c, "declarations"):
        df = c.execute("""SELECT DISTINCT disasterNumber, femaDeclarationString AS declaration, state,
                fipsStateCode || fipsCountyCode AS fips, designatedArea, incidentType, declarationTitle AS title,
                CAST(declarationDate AS DATE) AS declared, CAST(incidentBeginDate AS DATE) AS began,
                CAST(incidentEndDate AS DATE) AS ended, ihProgramDeclared AS ih, iaProgramDeclared AS ia,
                paProgramDeclared AS pa, hmProgramDeclared AS hm
            FROM declarations""").df()
        df.to_parquet(dd / "declarations_by_county.parquet", index=False)
        log(f"  declarations_by_county: {len(df):,} rows")

    bench = []
    if _have(c, "hgda_observed"):
        bench.append(c.execute("""SELECT 'fema_hgda' AS source, EVENT_NAME AS event, DIS_NUMBER AS disaster,
                count(*) AS n, count(*) FILTER (WHERE DMG_LEVEL='NOD') AS n_unaffected,
                count(*) FILTER (WHERE DMG_LEVEL='AFF') AS n_affected, count(*) FILTER (WHERE DMG_LEVEL='MIN') AS n_minor,
                count(*) FILTER (WHERE DMG_LEVEL='MAJ') AS n_major, count(*) FILTER (WHERE DMG_LEVEL='DES') AS n_destroyed
            FROM hgda_observed GROUP BY ALL""").df())
    if _have(c, "dins"):
        bench.append(c.execute("""SELECT 'cal_fire_dins' AS source, INCIDENTNAME AS event, NULL AS disaster,
                count(*) AS n, count(*) FILTER (WHERE DAMAGE ILIKE 'No Damage%') AS n_unaffected,
                count(*) FILTER (WHERE DAMAGE ILIKE 'Affected%') AS n_affected, count(*) FILTER (WHERE DAMAGE ILIKE 'Minor%') AS n_minor,
                count(*) FILTER (WHERE DAMAGE ILIKE 'Major%') AS n_major, count(*) FILTER (WHERE DAMAGE ILIKE 'Destroyed%') AS n_destroyed
            FROM dins GROUP BY ALL""").df())
    if bench:
        import pandas as pd

        df = pd.concat(bench, ignore_index=True)
        df.to_parquet(dd / "benchmark_events.parquet", index=False)
        log(f"  benchmark_events: {len(df):,} events")

    st = stats(c)
    st["built_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    (dd / "stats.json").write_text(json.dumps(st, indent=2))
    log(f"  built in {time.time() - t0:.0f} s")
    return st


def stats(c=None) -> dict[str, Any]:
    """Record counts read from the files on disk. The only source of corpus numbers."""
    c = c or connect()
    q = {
        "nfip_claims": ("NFIP flood insurance claims", "SELECT count(*) FROM nfip_claims"),
        "ihp_registrations": ("FEMA Individuals and Households Program registrations",
                              "SELECT count(*) FROM ihp_registrations"),
        "ihp_inspected": ("of which FEMA inspected", "SELECT count(*) FROM ihp_registrations WHERE inspnReturned"),
        "ihp_helene_nc": ("of which Hurricane Helene, NC (DR-4827)",
                          "SELECT count(*) FROM ihp_registrations WHERE disasterNumber = 4827 AND damagedStateAbbreviation = 'NC'"),
        "ia_large_disasters": ("FEMA IA housing registrants, large disasters (overlaps IHP)",
                               "SELECT count(*) FROM ia_large_disasters"),
        "hgda_observed": ("FEMA building damage assessments, imagery-observed",
                          "SELECT count(*) FROM hgda_observed"),
        "dins": ("CAL FIRE damage inspections", "SELECT count(*) FROM dins"),
        "declarations": ("FEMA declaration area records", "SELECT count(*) FROM declarations"),
    }
    view = {"ihp_inspected": "ihp_registrations", "ihp_helene_nc": "ihp_registrations"}
    sources: dict[str, Any] = {}
    for k, (label, sql) in q.items():
        if not _have(c, view.get(k, k)):
            continue
        sources[k] = {"label": label, "records": int(c.execute(sql).fetchone()[0])}
    # Headline: building-level damage records that are distinct sources (IA large
    # disasters overlaps IHP, declarations are not damage records).
    head_keys = ("nfip_claims", "ihp_inspected", "hgda_observed", "dins")
    have = [k for k in head_keys if k in sources]
    headline = {
        "records": sum(sources[k]["records"] for k in have),
        "parts": have,
        "label": "official building damage records (NFIP claims, FEMA-inspected registrations, "
                 "FEMA imagery assessments, CAL FIRE inspections)",
    }
    return {"sources": sources, "headline": headline}


def cached_stats() -> dict[str, Any] | None:
    p = derived_dir() / "stats.json"
    return json.loads(p.read_text()) if p.exists() else None


def _read(name: str):
    import pandas as pd

    p = derived_dir() / f"{name}.parquet"
    if not p.exists():          # a new copy has no corpus; the disaster list ships with the code
        p = Path(__file__).resolve().parents[4] / "config" / f"{name}.parquet"
    return pd.read_parquet(p) if p.exists() else None


def _clean(v):
    import math

    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if hasattr(v, "isoformat"):
        return v.isoformat()[:10]
    if hasattr(v, "item"):
        return _clean(v.item())
    return v


def county_history(fips: str) -> dict[str, Any]:
    """Past declarations, FEMA inspection levels and NFIP claims for one county (suppressed)."""
    fips = str(fips).zfill(5)
    out: dict[str, Any] = {"fips": fips, "suppression_min_cell": MIN_CELL}
    dec = _read("declarations_by_county")
    ihp = _read("ihp_levels_by_county")
    nfip = _read("nfip_by_county")
    if dec is not None:
        d = dec[(dec["fips"] == fips) & (dec["declaration"].str.startswith("DR"))]
        d = d.sort_values("declared", ascending=False).drop_duplicates("disasterNumber")
        out["declarations"] = [{k: _clean(r[k]) for k in ("disasterNumber", "declaration", "title", "incidentType",
                                                          "declared", "began", "ended", "ih", "ia", "pa", "hm")}
                               for _, r in d.iterrows()]
    if ihp is not None:
        i = ihp[ihp["fips"] == fips].sort_values("disasterNumber", ascending=False)
        out["inspections"] = [{"disasterNumber": _clean(r["disasterNumber"]),
                               "registrations": _clean(r["n_registrations"]),
                               "inspected": _clean(r["n_inspected"]),
                               **{lv: _clean(r[f"n_{lv}"]) for lv in LEVELS}}
                              for _, r in i.iterrows()]
    if nfip is not None:
        tot = nfip[nfip["fips"] == fips]
        yrs = _read("nfip_by_county_year")
        evs = _read("nfip_by_county_event")
        if len(tot) and tot["n_claims"].notna().any():
            r0 = tot.iloc[0]
            y = yrs[(yrs["fips"] == fips) & yrs["n_claims"].notna()].sort_values("year") if yrs is not None else []
            e = (evs[(evs["fips"] == fips) & evs["n_claims"].notna()].sort_values("n_claims", ascending=False)
                 if evs is not None else [])
            out["nfip"] = {
                "claims": _clean(r0["n_claims"]),
                "paid_usd": _clean(round(float(r0["paid_usd"]))),
                "years": [{"year": _clean(r["year"]), "claims": _clean(r["n_claims"]),
                           "paid_usd": _clean(round(float(r["paid_usd"])))} for _, r in y.iterrows()],
                "events": [{"event": r["event"], "claims": _clean(r["n_claims"]),
                            "paid_usd": _clean(round(float(r["paid_usd"])))} for _, r in e.head(8).iterrows()],
                "note": "Years and named events with fewer than the suppression minimum of claims are left out.",
            }
    return out


def events(limit: int = 200) -> list[dict[str, Any]]:
    b = _read("benchmark_events")
    if b is None:
        return []
    b = b.sort_values("n", ascending=False).head(limit)
    return [{k: _clean(r[k]) for k in b.columns} for _, r in b.iterrows()]


def dollars_by_level(scope: str = "nc", home: str = "conventional") -> dict[str, dict[str, float]] | None:
    """Median and quartiles of FEMA-verified real-property loss per level, from IHP inspections."""
    cal = _read("ihp_dollars_by_level")
    if cal is None:
        return None
    sub = cal[(cal["scope"] == scope) & (cal["home"] == home)]
    if not len(sub):
        return None
    return {r["level"]: {"n": int(r["n"]), "n_inspected": int(r["n_inspected"]),
                         "share_with_loss": float(r["share_with_loss"]), "p25": float(r["p25"]), "p50": float(r["p50"]),
                         "p75": float(r["p75"]), "mean": float(r["mean"])} for _, r in sub.iterrows()}
