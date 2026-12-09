# Pre-registration: IHP block-group comparison on TEST areas

Written 2026-12-08, before any TEST-area comparison was computed. The code
(`ops/corpus/bg_compare.py`) refuses TEST areas; this note fixes what will be
computed when it is allowed.

**When:** once, after each TEST area (Chimney Rock, Canton, Burnsville,
Marshall) has at least 200 labels under `ncr-label-v1` and the fused pipeline
that will be reported is frozen. Altadena is spent and is not part of this.

**What:** for every 2020 block group whose housing units are at least 50%
inside the assessed area:

1. NC Recon count of residential buildings called Major or Destroyed.
2. IHP DR-4827 count of inspected households NC Recon's crosswalk calls Major or
   Destroyed (suppressed cells excluded, not imputed).
3. The rank correlation (Spearman) of 1 against 2 across all qualifying block
   groups of the four areas together, and the ratio of the sums.

**Reported as context, not accuracy:** households are not buildings, and not
every damaged household registered. No threshold, crosswalk or calibration may
change because of this result.

**TUNE areas** (Swannanoa, Old Fort, Spruce Pine) are compared already; output in
`helene_blockgroup_tune.json`. In those, many block groups lie only partly
inside the area, and several IHP cells are withheld under 10 households.
