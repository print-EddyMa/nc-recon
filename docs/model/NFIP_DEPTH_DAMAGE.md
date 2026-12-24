# NFIP depth-damage model (`ncrecon-nfip-depth-damage-v0`)

Turns a flood depth at a building into an expected building damage ratio, the
step after NC Recon's flood-depth channel. Trained and scored by
`run.py corpus-train`; the full output is `nfip_depth_damage_eval.json` beside
this file. Code: `pipeline/src/terratriage/ops/corpus/flood_model.py`.

## Data

* OpenFEMA FIMA NFIP redacted claims v3: 2,731,064 claims in the file.
* Usable: 214,239 claims with an interior water depth between 0 and 240 inches,
  a replacement cost of at least $10,000 and a damage amount.
* Depth is `interiorWaterDepth` (inches, interior water marks relative to the
  lowest adjacent grade). The older `waterDepth` field was not used: FEMA's
  dictionary says some values are in feet, and on claims with both fields the two
  are uncorrelated (r = 0.005).
* Target: building damage (actual cash value) / replacement cost, clipped to 0..1.
* Features: depth, floors, basement or crawlspace type, foundation type,
  elevated, occupancy group, year built, post-FIRM, primary residence, cause
  (tidal, riverine, rainfall, other). No location.
* Learner: scikit-learn HistGradientBoostingRegressor, absolute-error loss.

## Split (fixed before fitting)

| Set | Rule | Claims |
|---|---|---:|
| Train | losses before 2023 | 163,384 |
| Test | losses in 2023 and later | 50,855 |
| NC Helene | NC claims with flood event "Hurricane Helene" (inside the test years) | 1,072 |

Nothing was tuned after looking at a test number; this is the first and only run
of v0.

## Baselines

* **USACE EGM 01-03** generic curve, one story, no basement, structure, with a
  fixed 1 ft first-floor height. The table is transcribed in the code; check it
  against the memorandum before quoting it outside this report.
* **Depth only**: the same learner given depth alone.

## Results

Level = the FEMA-style level implied by the ratio using NC Recon's money bins
(under 1% none, 1-10% Affected, 10-25% Minor, 25-50% Major, over 50% Destroyed).
Substantial damage = damage at least 50% of the building's pre-flood actual cash
value (44 CFR 59.1), the call county floodplain administrators must make after a
flood.

**Test, 2023 on (50,855 claims; 24.9% substantially damaged)**

| | MAE of ratio | Level exact | Level within one | Substantial damage P / R / F1 |
|---|---:|---:|---:|---|
| Model | **0.125** | **0.458** | **0.878** | 0.530 / 0.376 / **0.440** |
| Depth only | 0.150 | 0.342 | 0.822 | 0.502 / 0.140 / 0.219 |
| USACE EGM 01-03 | 0.170 | 0.298 | 0.738 | 0.455 / 0.134 / 0.207 |

**NC Helene (1,072 claims; 45.9% substantially damaged)**

| | MAE of ratio | Level exact | Level within one | Substantial damage P / R / F1 |
|---|---:|---:|---:|---|
| Model | 0.218 | 0.298 | 0.738 | 0.767 / 0.187 / 0.301 |
| Depth only | **0.194** | 0.310 | **0.834** | 0.651 / 0.258 / 0.370 |
| USACE EGM 01-03 | 0.204 | **0.355** | 0.755 | 0.641 / 0.482 / **0.550** |

## What this says

* Nationally, the claims-trained model beats the generic USACE curve on every
  measure for losses it never saw (2023 on).
* On Helene in the North Carolina mountains it does **not**: it under-calls the
  most severe damage (recall 0.19 for substantial damage, against 0.48 for the
  USACE curve). Helene's damage came from fast, debris-laden water on steep
  ground, which the national claims (mostly slow coastal and riverine flooding)
  do not teach. Depth alone cannot see velocity.
* So NC Recon does **not** put this model into the Helene flood channel. For
  mountain flash floods the USACE curve stays the reference, and a velocity or
  stream-power feature is the next thing to try, scored on a future NC event,
  not on Helene again.

## Limits

* Claims are insured buildings only, and damage is the adjuster's actual cash
  value, not replacement cost.
* Interior depth is from grade; the curve baseline assumes a 1 ft floor.
* Locations are rounded by FEMA to 0.1 degree; nothing location-specific is
  learned.
