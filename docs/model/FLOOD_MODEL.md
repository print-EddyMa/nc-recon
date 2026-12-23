# NC Recon flood and landslide model (`ncrecon-flood-v1`)

## Rule, written 2026-12-23 before the test area was scored

**Question.** On flood and landslide damage, is this model better than the
photo classifier and pixel-change evidence the app used until now?

**Training.** Buildings in the map cells Buncombe County and its partners
finished marking after Helene (NEMAC points), with state photos from before
(2020 to 2023) and two sets from after (NOAA, October 2024; state, spring
2025). A building within 15 m of a "structure destroyed" or "structure damage"
point takes that outcome; the rest of a finished cell is undamaged; buildings
near a point but not matched to it are left out.

**Kept out.** Swannanoa plus about 400 m around it was not trained on, but was
looked at while choosing settings, so it is a development result.
Barnardsville (cells 741, 742, 743, 757, 758, 768, 769, 771 and 773) was kept
out of training, settings and every look at scores. It is scored once.

**Test.** Run the full pipeline on a 3 km square centred on -82.4500, 35.7760,
first as it was, then with this model. Same photos, same building outlines,
same county points, same 15 m match. A damage call is Minor, Major or
Destroyed. A damaged building is one with a county damage or destroyed point.
Only outlines inside finished cells count.

**Decision.** The model replaces the photo classifier and the pixel-change
vote for North Carolina floods and landslides only if **both** the precision
and the recall of damage calls are higher than before. Otherwise the app keeps
what it had. The result is reported either way.
