# History-and-benchmark corpus

NC Recon keeps a local copy of the official US damage records it learns from and
is scored against. Every number below was printed by `run.py corpus-stats` on
2026-12-08 from the files on disk; rerun it to refresh them.

```
python scripts/run.py corpus-pull     # ~1.4 GB of parquet, resumable
python scripts/run.py corpus-build    # derived, suppressed tables + stats.json (about 10 s)
python scripts/run.py corpus-train    # NFIP depth-damage model + held-out report; TUNE block-group comparison
python scripts/run.py corpus-stats    # counts, read from the files
```

Files live in `pipeline/data/corpus/` (`NCR_CORPUS_DIR`), git-ignored:
`raw/` holds the downloads and `manifest.json`; `derived/` holds the aggregates
the API serves; `models/` holds the trained depth-damage model.

## Sources and counts

| Records | Source | Licence | Used for |
|---:|---|---|---|
| 2,731,064 | OpenFEMA FIMA NFIP redacted claims v3 (`NfipClaimsV3.parquet`, 108 MB) | US Government, public domain | flood depth-damage model; county claim history |
| 26,303,700 | OpenFEMA Individuals and Households Program valid registrations v2 (841 MB) | US Government | FEMA inspection levels by county and block group; dollars per level |
| 13,803,404 | of which FEMA inspected (`inspnReturned`) | | |
| 282,707 | of which Hurricane Helene in NC (DR-4827) | | |
| 6,367,334 | OpenFEMA IA housing registrants, large disasters v1 (465 MB; 8 disasters 2017 to 2021, no Helene; overlaps IHP) | US Government | counted, not in the headline |
| 266,545 | FEMA Historical Geospatial Damage Assessment database, observed records only (`ASMT_TYPE='RS'`) | US Government | benchmark events with building-level FEMA levels |
| 132,522 | CAL FIRE DINS damage inspections | State of California, as-is | wildfire benchmark events |
| 70,702 | OpenFEMA disaster declarations summaries v2 | US Government | county declaration history |

**Headline: 16,933,535 official building damage records** = NFIP claims +
FEMA-inspected IHP registrations + HGDA observed + CAL FIRE DINS. IA large
disasters is left out (it overlaps IHP) and declarations are not damage records.
Say it as "NC Recon's corpus holds 16.9 million official building damage
records"; do not say the imagery model was trained on them (it was not: see
`docs/model/MODEL_CARD.md`). What was trained on them is listed below.

## What uses the corpus

* **Flood depth-damage model** (`ops/corpus/flood_model.py`): trained on 163,384
  NFIP claims with an interior water depth (losses before 2023), tested on 50,855
  claims from 2023 on and on 1,072 NC Helene claims. Report:
  `docs/model/NFIP_DEPTH_DAMAGE.md`.
* **Dollars per FEMA level** (`ihp_dollars_by_level`): FEMA-verified real-property
  loss of inspected homes at each level, US, NC and Helene NC, conventional and
  manufactured. `ops/response/money.py` adds `fema_verified_loss_usd` from the NC
  table (set `NCR_MONEY_IHP=0` to turn it off). It is what IHP verifies for
  habitability, not full repair cost, and it sits beside the existing NSI-value
  range rather than replacing it.
* **County history** (`GET /ops/corpus/county/{fips}`, County screen, Baseline
  tab, History): past major-disaster declarations, IHP inspection levels per
  disaster, NFIP claims and payments.
* **Benchmark events** (`GET /ops/corpus/events`): FEMA HGDA and DINS level counts
  per event, the catalogue a pre-registered benchmark run picks from.
* **Helene block groups** (TUNE areas only): `docs/model/helene_blockgroup_tune.json`.

## FEMA level from an IHP inspection

IHP rows carry what the inspector recorded, not a level. NC Recon reads a level
from those fields against FEMA's IA damage matrix (PDA Guide, July 2025); the
table is in `ops/corpus/store.py` and is **NC Recon's inference, not a FEMA
product**. In short: destroyed flag or waterline in the attic or over the roof
is Destroyed; waterline 18 inches or more on a living floor, any water on a
manufactured home's floor, or foundation damage is Major; less water on a
living floor, roof damage or repairs needed for habitability is Minor; other
verified loss or water only below the living space is Affected.

## Privacy rules

* IHP rows include income band, age band, household make-up and needs flags.
  They never leave `ops/corpus`: only aggregates are written to `derived/`, and
  a test checks that no derived table has those columns.
* Every count under 10 households (or claims) is withheld, with the dollar
  figures tied to it. The UI shows "<10".
* NFIP locations are rounded by FEMA to one decimal degree; NC Recon uses only
  state, county and event.
* DINS: damage, structure type, incident, date and point only (no address,
  parcel or assessed value). HGDA: level, type, event, disaster, point.
