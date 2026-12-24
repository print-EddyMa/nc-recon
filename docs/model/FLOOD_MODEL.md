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

## Result, scored once on 2026-12-23: the rule was not met

974 buildings, 108 of them on the county's list (19 destroyed, 89 damaged).

| | Before | With this model |
| --- | --- | --- |
| Damage calls | 390 | 30 |
| Of those, on the county list | 44 | 13 |
| Precision | 0.113 | **0.433** |
| Recall | **0.407** | 0.120 |
| Major or Destroyed calls | 209 | 17 |
| Of those, county destroyed | 13 | 6 |

Precision rose and recall fell, so **the model does not replace anything**. The
app keeps the calls it had. Those calls are weak too: 1 in 9 was right, about
the same as picking buildings at random here (108 of 974). The app and the
exports say so.

Three limits on the test. The federal building inventory was offline, so
outlines came from USA Structures and OpenStreetMap only. The two photos were
1.38 pixels apart, over the 1 pixel limit, so pixel change was off and "before"
is the photo classifier nearly alone. And county points are a record of damage
people reported or marked, not a full survey.

## What the model is used for instead

A second look (`mode: review`). It never changes a call or a count. A building
called No damage or Affected that it reads as at least 25% likely damaged goes
to a person, and its signal orders the review list.

This use was chosen after the test, from Swannanoa, so it has no independent
test yet. The Barnardsville column is there for information.

| Damaged buildings that reach a person | Swannanoa (238 damaged) | Barnardsville (108 damaged) |
| --- | --- | --- |
| Before | 66, from 298 reviewed | 51, from 432 reviewed |
| With the second look | 177, from 497 reviewed | 71, from 499 reviewed |

A fair test of the second look needs an area nobody has looked at. Barnardsville
is used up.
