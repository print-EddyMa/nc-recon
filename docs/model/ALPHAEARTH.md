# AlphaEarth change layer

An overlay on the Assess map that shows where the ground changed more between two
years than it normally changes. It is **area-level triage**: a pointer to slides,
debris fields, moved channels and cleared or rebuilt blocks. It is **not** a
building-level evidence channel. It never changes a damage level, never moves a
probability, and never gates an export.

Code: `pipeline/src/terratriage/ops/collect/alphaearth.py` (reader),
`pipeline/src/terratriage/ops/analyze/aef_change.py` (analysis),
`pipeline/src/terratriage/ops/alphaearth_api.py` (routes),
`web/src/lib/alphaearth.ts` and `web/src/components/ops/AlphaEarthLayer.tsx` (map).

## Data

The AlphaEarth Foundations Satellite Embedding dataset (Google DeepMind) gives every
10 m pixel on land a 64-number summary of one year of satellite observations, for each
year from 2017 to 2025. Each vector has length 1, so two years compare with a dot
product.

NC Recon reads the keyless Source Cooperative mirror (`tge-labs/aef`), which the mirror
says is not officially supported by Google. The licence is CC BY 4.0, and this
attribution is required: "The AlphaEarth Foundations Satellite Embedding dataset is
produced by Google and Google DeepMind."

Access details are in `docs/ops/DATA_SOURCES.md`:

- the tile index;
- windowed reads through each file's `.vrt`, because the files are stored bottom-up;
- de-quantization.

## Method

1. Read three years on a 10 m grid snapped to the embedding's own lattice. The grid
   covers the area's footprints padded by 400 m. The three years are:
   - **before**: 2023;
   - **after**: 2025;
   - **control**: 2021 and 2023, a two-year pair with no disaster between.

   For Helene, the 2024 annual is avoided. It blends about nine months before the
   storm with three after.
2. Per pixel, change = 1 - cosine similarity, for the after pair and the control pair.
3. **Display floor**: the 99th percentile of the control pair's change over the same
   grid. Only pixels whose after-pair change exceeds the floor are drawn, amber to red.
   The rule uses no labels and was not tuned.
4. **Per building**: mean and max of the after-pair change over the footprint buffered
   by 10 m, counting every pixel the shape touches. A building counts as "above normal
   change" when its mean exceeds the floor.
5. Counts are reported by NC Recon level and, where a search-team extract exists, by
   search-team level. They are a description, not a validated rule.

## What it showed on the TUNE areas (2026-12-07)

All three areas are TUNE areas. The method was not changed after seeing any of these
numbers.

| Area | Floor (control p99) | Pixels above floor | Buildings above normal |
|---|---|---|---|
| Swannanoa | 0.113 | 4,397 of 57,600 | 89 of 823 measured |
| Old Fort | 0.087 | 20,063 of 370,872 | 105 of 1,693 |
| Spruce Pine | 0.105 | 20,110 of 372,100 | 28 of 1,590 |

**Swannanoa, by Buncombe search-team (SARCOP) level, matched buildings only:**

| Search-team level | Above normal | Median building change |
|---|---|---|
| Destroyed | 23 of 45 | 0.113 |
| Major | 21 of 69 | 0.091 |
| Minor | 0 of 16 | 0.049 |
| Affected | 0 of 6 | 0.042 |
| No damage | 1 of 126 | 0.038 |

The changed ground follows the Swannanoa River corridor, where the search teams logged
most destroyed homes.

By NC Recon's own imagery level, the split is much weaker:

- Destroyed: 25 of 98 above normal.
- No damage: 50 of 518 above normal.

On Old Fort and Spruce Pine, the share above normal is small at every NC Recon level. At
Spruce Pine, none of the 32 buildings NC Recon called Destroyed is above normal.

No search-team reference exists for Old Fort or Spruce Pine, so they have no
ground-truth table.

**What this supports.** The layer separates buildings that search teams called Destroyed
or Major from buildings they called No damage, on one TUNE area. That is enough to show
it as a triage overlay.

**What it does not support.** It does not support any accuracy claim. It does not
support using the layer as evidence for one building. It does not support a threshold
for flagging buildings.

A validation would have to be pre-registered and scored once on an area not yet used.
It also needs a reference that covers undamaged buildings, so false positives can be
counted.

## Caveats

- 10 m pixels are larger than most houses, so a building's value mixes in its yard,
  street and neighbours.
- One embedding summarises a whole year. The 2025 embedding includes clean-up,
  demolition and rebuilding.
- Change is not damage. Harvests, new construction, leaf changes and river-bar shifts
  also change the embedding.
- The floor comes from one control pair. In an area that changed a lot from 2021 to
  2023, the floor rises and fewer pixels are drawn.

## Hold-out hygiene

`compare_area` refuses TEST areas: Chimney Rock, Canton, Burnsville, Marshall and
Altadena. The API refuses them too: `POST` returns 409 and `GET` reports `refused`.
Only Swannanoa, Old Fort and Spruce Pine have been measured.

## Running it

```bash
cd pipeline && .venv/bin/python scripts/run.py aef-change --area swannanoa
```

Or, with an admin key, `POST /ops/areas/{area}/alphaearth`. It takes about a minute
for a small area the first time, and seconds once the windows are cached under
`data/cache/ops/alphaearth/`.

## NASA OPERA (scaffold)

`collect/opera.py` searches NASA's Common Metadata Repository without a login for three
products:

- DSWx-HLS, surface water from optical imagery;
- DSWx-S1, surface water from radar;
- DIST-ALERT, vegetation disturbance.

`GET /ops/areas/{area}/opera?product=dswx-s1` lists the granules over the area.
Downloading them needs an Earthdata Login, set with `NCR_EARTHDATA_TOKEN` or `~/.netrc`.
Without one, the health board shows OPERA as unconfigured. Nothing from OPERA feeds a
damage level yet.
