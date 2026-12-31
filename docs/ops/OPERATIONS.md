# Event-time playbook (ops mode)

Prereqs: `pipeline/.venv`, the `terratriage-tf` conda env (CNN), and
`web` built with `VITE_API_URL` set. The app has two tabs, **Map** and **Field**;
the search finds places and disasters, and everything else is in the menu (top right). Set `TERRATRIAGE_TOKEN` on any server
reachable beyond localhost: it gates addresses, labels and exports.

```bash
cd pipeline
.venv/bin/python scripts/run.py ops-health          # every source green/amber/red
.venv/bin/python server.py                           # API incl. /ops/*
```

## T−72 h to landfall
1. Menu → Data sources: every source green (or know which are red).
2. Map → New assessment → A new event: name + incident start date. Add the FEMA disaster number(s) and the NOAA
   emergency-imagery folder once they exist (re-register with the number; the
   event id is derived from name + year). Windows are derived from the start
   date and enforced: no image from before the incident can be used as "after".
3. Map: watch river forecasts (NWPS), NWS alerts, NHC storms.

## T0 to T+48 h
1. Map: alerts, damage reports, rivers; closed roads and cameras under Layers. Label anything shared as
   "exposure / early evidence": no damage layer exists yet.

## T+2 to T+10 days (imagery arrives)
1. Map → New assessment for each town (or search the town and press Assess
   here): pick the point (the square is the ground it will cover) and **Run
   assessment**. It first checks that photos cover the spot (NC OneMap post-event orthos, NOAA emergency aerials, or
   Maxar satellite, in the event's order of preference).
   One runs at a time; the rest queue. **In progress** shows every job's step
   and run time and lets you cancel one.
2. Open the area: brief the numbers from the expected counts with ranges, not
   from coloured-building counts. Read "Data caveats". Switch **Imagery under
   the structures** between After and Before to check calls against the
   images the assessment read.
3. Work the review queue (most severe × most occupied first). Every label is
   ground truth.
4. **GIS export** for GIS / field teams (Survey123 sheet included, and
   `<area>_fema_ia.csv/.geojson`: homes in the field layout of FEMA's IA damage
   survey, verify-first rows on top, to load as a layer for field teams);
   **Situation brief** for leadership; **Public summary** (tract level, no
   addresses) for public maps.
5. **FEMA damage assessment packet** (More actions, or `run.py ops-ida --area X`)
   for the state's IDA: `<area>_ida.xlsx` (IA homes in FEMA survey fields,
   counts by level and dwelling type, roads cut with reasons, a site-visit
   schedule), `<area>_ida.gpkg`, and `<area>_pda_narrative.html`, FEMA's PDA
   narrative (Appendix F of the July 2025 PDA guide) pre-filled where imagery
   can answer; every other item says "Not observed from imagery". Run the
   response plan (Summary → Response plan) first so inaccessible homes are counted.
   Inaccessible is its own column: a home keeps its remote level.
6. **Owner records.** For an owner or renter whom a partner (legal aid, the
   county call centre) has verified, open the building and use **Owner record →
   Create owner link**: a private link, 7 to 90 days, showing that building's
   call, before and after images and evidence, printable for a FEMA appeal or
   an insurer. Withdraw it from the same panel. Set `NCR_OWNER_SECRET` on the
   server (links are refused without it outside dev mode). Never for TEST areas.
7. **Public pages**, no building-level data: `#/check` answers "how does my
   street look" from a typed address (no need to say which town, unless the street
   is in two) with banded shares for the buildings within about 250 m (no
   answer under 8 buildings); `#/index` and `GET /ops/index` are the NC Recon
   Index, preliminary counts with 80% ranges per area, for newsrooms, aid groups
   and other apps.

## T+2 to T+6 weeks
1. `run.py ops-eval` → accuracy report (TUNE and TEST separately).
2. `run.py ops-calibrate` (TUNE labels only) → calibrated probabilities and
   conformal sets; re-run assessments (**Run again** on each operational area
   reuses its stored imagery and keeps its labels; TUNE / TEST areas are
   re-run with `run.py ops-assess`).
3. Open **FEMA assistance by ZIP code** on an area (or `run.py ops-reference`)
   once Individual Assistance is flowing: households FEMA approved in each ZIP
   beside what the assessment expects there. A ZIP is larger than the area and
   the units differ, so read it for gross disagreement only.
4. `run.py ops-backup` and keep the labels safe.
5. Update `BIAS_AUDIT.md` with stratified results.

## Reading the output
* After a flood or wind: imagery gives **no level and no total**, only where to look
  first. The number to report comes from visits (docs/count/METHOD.md).
* After a wildfire: **expected counts with the 80% range**, an estimate until crews
  have been.
* `needs_review` + reasons: why a human must look. Until calibration every
  Major/Destroyed call is reviewed.
* "Evidence unavailable": what could not be checked (e.g. no water-surface
  source on this reach).
* "Not assessed": inventory structures without a building outline.
