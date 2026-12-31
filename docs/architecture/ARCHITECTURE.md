# NC Recon architecture

Status: December 2026. This is the map of the whole system: what data comes in,
where it is kept, what turns it into decisions, and who sees what. Facts marked
"checked 2026-12-07" were called live that day; everything else points at the
file or register that records it (`docs/ops/DATA_SOURCES.md`).

## 1. What the system does

NC Recon gives a county emergency office one tool for the three phases of a
disaster, on the forms the office already files:

| Phase | Question the county asks | What NC Recon answers with |
|---|---|---|
| Before | What do we have, and what is coming? | Building baseline (NSI, USA Structures, lidar), past disasters in the county (OpenFEMA), watches, warnings and forecasts (NWS, WPC, NHC, NWPS, FIMAN) |
| During | Which buildings are hurt, how badly, and where do we send people? | A damage count from visits to a drawn sample of homes; imagery, lidar and water level say where to look first (levels only after wildfire); field photo reports with an AI suggestion; live roads, outages, shelters, aircraft, cameras |
| After | What do we file and what will it cost? | FEMA IA and PDA packets, debris and Public Assistance tracking, dollar estimates, volunteer referrals |

## 2. The layers

```
 SOURCES            INGEST              STORE                 ANALYSIS              API               CLIENTS
 federal, state,    connectors with     operational state     evidence channels     FastAPI routers   home page (/)
 county, open       TTL caches,         (JSON, JSONL)         E1 to E5, M1          /ops/*            app (/app/):
 data, field        health checks,      corpus (Parquet +     fusion + calibration  /feed/*             Conditions
 phones             guard buckets,      DuckDB)               flood curves          /ops/corpus/*       Assess
                    snapshot archive    object store          AlphaEarth triage     /ops/field/*        Verify
                                        (imagery, photos)     Claude (photos,       /ops/recovery/*     Field
                                        audit log             brief)                exports             County
                                                              response products                         Sources
                                                                                                       exports: FEMA
                                                                                                       IA/PDA, xlsx,
                                                                                                       GeoJSON, KML
```

Each arrow is one direction only: clients never call a source directly (the
server proxies and caches every feed), and analysis never writes back into a
source's raw snapshot.

## 3. Data sources, ranked by value to a county

Ranking rule: how directly the source changes a decision the county makes in
the first 72 hours, then how hard it is to get elsewhere, then cost. Keyless,
federally published sources come first because a county can run them with no
contract.

### Tier 1: live operations (minutes to hours)

| Source | Decision it drives | Status |
|---|---|---|
| NWS active alerts (api.weather.gov), polygons | Where warnings are in force now | New this round |
| NHC storms and cones | Which storm, when, where | Built |
| WPC Excessive Rainfall Outlook, days 1 to 3 | Flash flood risk before the rain | New this round |
| NC FIMAN gauges (882), NOAA NWPS forecasts, USGS Water Data | Which rivers will flood and when | Built |
| DriveNC closures and cameras | Which roads are open; eyes on the ground | Built (camera popups new) |
| Duke Energy outages, DOE/ORNL ODIN | Who has no power | Built |
| FEMA open shelters | Where people can go | Built |
| FAA TFRs | Whether drones may fly | New this round |
| Aircraft over the area (adsb.lol) | Which recon and medevac helicopters are up | New this round |
| NASA FIRMS fire detections | Wildfire starts | New this round |
| Field photo reports from inspectors' phones | Ground truth, building by building | Built |

### Tier 2: assessment evidence (hours to days)

| Source | Used as | Status |
|---|---|---|
| NOAA NGS emergency response imagery (53 events since 2005) | Post-event aerial, E2 | Built |
| NC OneMap orthos (2020 to 2023 analysis; Helene 2025) | Before and after aerial | Built |
| Civil Air Patrol obliques (159,819 nationally) | Photos beside each building for reviewers | Built |
| Maxar Open Data | Satellite pre and post (where released) | Built |
| NC 2025 QL1 lidar vs USGS 3DEP | Ground change around each building | Built |
| NCEM Helene peak stages, USGS high-water marks | Water depth at buildings, E5 | Built |
| NC landslide inventory, NIFC fire perimeters, USGS ShakeMap | Hazard footprint, channel H | Built |
| AlphaEarth Foundations embeddings (Google DeepMind), 2017 to 2025, 10 m | Area triage: where the land changed between years | New this round |
| NASA OPERA DSWx (surface water) and DIST (disturbance) | Flood extent and disturbance from HLS | Scaffold this round (needs a free Earthdata login) |

### Tier 3: history, training and benchmarks (years)

Counts are OpenFEMA's own `recordCount` (checked 2026-12-07) or the ArcGIS
layer's count recorded in `DATA_SOURCES.md`.

| Source | Records | Use |
|---|---|---|
| OpenFEMA IHP valid registrations v2 | 26,332,929 (Helene DR-4827: 282,711) | Inspected damage by block group; Helene comparison; dollars per level |
| OpenFEMA IA housing registrants, large disasters | 6,367,334 (NC: 139,810; no Helene) | Inspected damage with roof, foundation, flood flags |
| OpenFEMA NFIP claims v3 | 2,731,064 | Flood depth to damage curves |
| FEMA Historical Geospatial Damage Assessments | 930,839 points, 19 events (about 266,000 imagery-observed) | Building-level benchmark on past events |
| OpenFEMA PA funded project details | 852,365 | Public Assistance cost history by category |
| CAL FIRE DINS | 132,522 inspections | Wildfire benchmark |
| Buncombe SARCOP; UNCA NEMAC damage points | 12,891; 6,401 | Helene comparison (TUNE areas only) |

The two registration sets come from the same FEMA applications, so their
counts are never added together. The claim NC Recon makes is only ever the one
a script prints:
`python scripts/run.py corpus-stats` counts what is actually loaded, and each
model card says which records trained it and which were held out.

### Tier 4: context

NASA GIBS satellite layers, GOES imagery, USGS earthquakes, CDC SVI, Census
population, OSM lifelines, FEMA hospitals, USACE dams, EPA facilities and
water systems. All built.

### Considered and left out

| Source | Why not |
|---|---|
| Google Flood Hub API | Access by application only; revisit with a county partner |
| Google Photorealistic 3D Tiles | Paid key and display terms; NC Recon draws its own 3D from footprints and heights |
| OpenSky Network | Terms are non-commercial; adsb.lol is used instead |
| Licence-plate readers, social media scraping, anything that tracks a person | Privacy; not needed for damage assessment |

## 4. The strongest outside tools, and how NC Recon uses each

| Tool | Owner | How NC Recon uses it |
|---|---|---|
| AlphaEarth Foundations Satellite Embedding | Google DeepMind | Year-over-year change per 10 m pixel, read keyless from the Source Cooperative mirror (CC BY 4.0). Triage layer, not a damage call |
| OPERA DSWx and DIST | NASA JPL | Surface water and disturbance from Landsat and Sentinel-2, searched through CMR |
| FIRMS, GIBS, Black Marble | NASA | Fire detections; satellite layers on Conditions; night lights for outage checks (planned) |
| NWS, NHC, WPC, NWPS, National Water Model | NOAA | Watches, warnings, outlooks, river forecasts |
| Emergency response imagery | NOAA NGS | Main post-event aerial |
| Water Data, STN high-water marks, ShakeMap, 3DEP | USGS | Gauges, water marks, shaking, elevation |
| National Structure Inventory | USACE | Occupancy, stories, foundation, value |
| OpenFEMA, PDA guide, Hazus curves | FEMA | Event registry, history, damage vocabulary, baseline curves |
| FIMAN, FRIS, NC OneMap | NCEM, NC CGIA | Gauges, flood risk, orthos and lidar |
| Claude (claude-opus-5-5) | Anthropic | Suggests a level from a field photo; drafts the situation brief. Always shown as a suggestion, never filed on its own |

Candidates to evaluate next: Google Research's open-source Skai damage model
as an extra imagery channel, NASA Black Marble for outage confirmation, and
NOAA's National Water Model inundation maps as a forecast flood layer.

## 5. Storage

The design goal is that one county laptop can run everything offline, and the
same code scales to a hosted service without a rewrite.

| Kind of data | Today | When hosted for many counties |
|---|---|---|
| Operational state: assessments, labels, judgments, field reports, debris loads, PA projects, keys | JSON and append-only JSONL under `pipeline/data/`, one server per data directory | Postgres with PostGIS; the JSONL files become the migration input |
| Audit log | Append-only JSONL with the person's name on every change | Same, shipped to write-once storage |
| Corpus (Tier 3) | Parquet files queried with DuckDB under `pipeline/data/corpus/` (git-ignored); only aggregates leave it | Same files in object storage; DuckDB still runs the queries |
| Imagery, photos, tiles | Files under `data/cache/` and `data/field/`; photos re-encoded, no EXIF | S3-compatible object storage, private bucket for photos |
| Live feeds | In-memory and disk TTL caches per source | Plus a snapshot archive, since Duke outages and FIMAN keep no history |

Privacy rules that hold in every mode: IHP and IA rows carry income, age and
special-needs fields, so only block-group or larger aggregates with cells under
10 suppressed ever leave the corpus; addresses and reporter names never reach
public routes; field photos are behind the strict check that public read never
opens.

## 6. Backend

* **Runtime:** Python 3.13, FastAPI, Uvicorn. One process serves the API and
  the built web app.
* **Routers:** assessments (`/ops/areas/*`), response products, offline
  packs, brief, self-checks, owner portal, county system (baseline, field,
  recovery, keys), corpus, live feeds (`/feed/*`), AlphaEarth.
* **Ingest:** every source is a connector in `ops/collect/` with a schema
  check, a TTL cache, a health probe on the Sources board and a guard bucket.
  A source that fails degrades to "unavailable" on the board; it never fails
  an assessment silently.
* **Analysis:** evidence channels E1 to E5 plus NC Recon's own model M1, fused
  and calibrated per building; self-checks gate the verdict; response
  products (lifelines, access, landing zones, water, money, sectors, needs)
  run on the result.
* **Auth:** named personal keys with roles (admin, inspector, viewer), only
  hashes stored. Next: OIDC single sign-on, because NC's state security
  manual forbids shared credentials.
* **Guard:** per-client rate limits by route group, strict CSP, no caching of
  API responses.

## 7. Frontend

* React 19, Vite, Tailwind, MapLibre with deck.gl for 3D buildings.
* Home page at `/` (short, static, no tracking); the app at `/app/`.
* Screens: Conditions (live map), Assess (per-building damage), Verify
  (human review), Field (phone reports with an offline outbox), County
  (baseline, history, recovery), Sources (every connector's status and
  licence), Help.
* Works on a phone in the field; the field outbox keeps reports in IndexedDB
  until there is signal.

## 8. Deployment modes

| Mode | Who | How |
|---|---|---|
| County laptop | A county with no IT contract, or no internet | `scripts/run.py` with an offline pack; everything local |
| Hosted demo (now) | The public and pilot partners | Netlify serves `/` and `/app/`; the API runs on a Mac behind a Cloudflare tunnel |
| Hosted service | Several counties | Docker image behind Caddy on a GovRAMP-authorised cloud; Postgres and object storage |

## 9. Security and compliance path

Built: token and personal keys, roles, audit log, rate limits, CSP, EXIF
stripping, SBOMs and dependency audits in CI, refuse-to-start without a token
on a public address. Next, in order: SSO, encrypted backups, a written
incident response plan, then a GovRAMP readiness assessment before any cloud
contract (GovRAMP applies to NC cloud contracts from April 2026).

## 10. How accuracy is reported

* Test areas (Chimney Rock, Canton, Burnsville, Marshall for Helene;
  Altadena for wildfire) are never opened or tuned on.
* Every model card names its training records, its held-out records and the
  single score it got on them.
* Benchmarks against FEMA HGDA and IHP are pre-registered before they are run.
* The home page quotes only numbers a script prints.

## 11. Partners in the workflow

NCEM (FIMAN, Survey Applications, Recovery, Western Branch), county emergency
management (Buncombe, McDowell, Mitchell first), UNC Coastal Resilience
Center, NC State Center for Geospatial Analytics, UNCA NEMAC, and NC VOAD
member organisations, who take the volunteer referral list for muck-outs,
tarps and debris.

## 12. Results of the December 2026 build

All counts below were printed by scripts in this repo on 2026-12-08.

* **Corpus** (`python scripts/run.py corpus-stats`): 16,933,535 official
  building damage records = 2,731,064 NFIP claims + 13,803,404 FEMA-inspected
  IHP registrations + 266,545 imagery-observed HGDA assessments + 132,522 CAL
  FIRE inspections. The 6,367,334 large-disaster registrants overlap IHP and
  are not added. The imagery damage model was not trained on these records.
* **Flood depth-damage model** (`docs/model/NFIP_DEPTH_DAMAGE.md`): trained
  on 163,384 NFIP claims before 2023 (of 214,239 with a water depth). On
  50,855 claims from 2023 on it beats the USACE EGM 01-03 curve (mean error of
  damage ratio 0.125 vs 0.170; level exact 0.458 vs 0.298). On 1,072 NC Helene
  claims it does worse than the curve (0.218 vs 0.204), so it is not used in
  the flood channel.
* **Dollars per FEMA level** from NC IHP inspections (median verified loss,
  conventional homes): Affected $164, Minor $1,446, Major $7,227, Destroyed
  $201,052. Shown beside the existing estimate (`NCR_MONEY_IHP=0` turns it off).
* **AlphaEarth change** (`docs/model/ALPHAEARTH.md`), Swannanoa (TUNE), a
  label-free threshold at the 99th percentile of 2021 to 2023 change: above it
  are 23 of 45 buildings Buncombe's search teams called Destroyed, 21 of 69
  Major, 0 of 22 Minor or Affected and 1 of 126 No damage. Triage overlay only.
* **Live feeds** checked 2026-12-08: NWS alerts, WPC rainfall outlook, FAA
  TFRs, adsb.lol aircraft (ODbL), NASA FIRMS, NCDOT camera stills; all on the
  Sources screen with licence and use.
* **Volunteer referral list** for NC VOAD partners: `GET
  /ops/field/referrals.csv`, no names, notes or photos.
