# The damage count

**Purpose, in one sentence:** in the first days after a disaster, NC Recon tells
a county how many homes are badly damaged, with a range it can defend, from a few
hundred visits, and tells crews which homes to visit next.

"Badly damaged" means FEMA's Major or Destroyed. Imagery and maps decide where to
look. Visits decide the number.

## The decision it serves

A county damage assessment officer has to tell the state how many homes are badly
damaged while most of them have not been seen. The state decides from that whether
to ask FEMA for a joint preliminary damage assessment (PDA), and where to send it
first. Under-counting delays the request. Over-counting is found out at the joint
assessment.

- The extent of uninsured home losses is a principal factor for household aid
  ([44 CFR 206.48(b)](https://www.ecfr.gov/current/title-44/chapter-I/subchapter-D/part-206/subpart-B/section-206.48)).
  FEMA has no set number of homes that qualifies.
- A 2017 Congressional Research Service review found the median gap between the PDA
  estimate for Individual Assistance and what was finally obligated was 67.6% of the
  obligations, with estimates as likely to be too high as too low
  ([R44977](https://www.congress.gov/crs_external_products/R/PDF/R44977/R44977.4.pdf)).

FEMA's PDA guide asks for the validation method, the number of homes at each level,
the number that could not be reached, and a visit schedule. The count gives those.
**It does not replace the list of damaged homes FEMA asks for.**

## How it works

1. **The list.** An assessed place, the homes around a point (USACE National
   Structure Inventory), or an uploaded list of reported homes. The count is only
   ever about the homes on the list.
2. **Stops.** Up to four neighbouring homes, so crews are not crossing the county
   for one door.
3. **Groups.** Stops are put in up to three groups by the prior chance of bad damage
   (imagery, or the flood zone, or the reported level). If there is no prior, there
   is one group.
4. **The draw.** Stops are shuffled with a random seed. The order is hashed
   (SHA-256) and the hash goes into the audit log before the first visit.
5. **Waves.** 40 stops, then 20 at a time. A wave enters the number only once it is
   closed. A home not visited by then counts as not reached. A result that arrives
   later, from a phone that had no signal or a crew that went back, replaces that,
   so the number can still move. Every statement gives the time of the last result.
6. **The range.** Exact (Clopper-Pearson) limits for each group on the effective
   number of homes, which is lower than the number visited when neighbours are alike
   (Korn and Graubard, as used by the National Center for Health Statistics). Groups
   are combined by drawing from those limits. Homes nobody could rate are undamaged
   in the low end and badly damaged in the high end.
7. **When to stop.** When the range is within 30% of the estimate, or at 400 stops.
   If homes nobody could rate are what keeps the range wide, the app says to go back
   to those instead of visiting more.

The range is worked out at 95% and stated as "9 times in 10", because looking after
every wave and stopping when it is tight costs some certainty.

Code: `pipeline/src/terratriage/ops/count.py` (statistics), `survey.py` (waves, log,
statement), `count_api.py` (routes).

## Results

The pass mark was written down before scoring ([RULE.md](RULE.md)). Half the
disasters were used to build the method. The other half, plus Hurricane Helene in
North Carolina and the Eaton fire, were scored once, on 2026-12-25
([holdout.json](holdout.json)): **444 places in 153 disasters. All four rules passed.**

The true numbers are FEMA's home inspections after floods and storms (levels
inferred by our rule from the inspection fields), and CAL FIRE's door-to-door
surveys after fires.

Counted the way the app does it, everyone reachable:

| Places, imagery | Range held the truth | "At least" was right | Median error | Median homes visited |
|---|---|---|---|---|
| Counties, no imagery | 94.8% | 97.4% | 10.0% | 418 |
| Counties, flood imagery | 95.2% | 97.6% | 9.6% | 400 |
| Counties, fire imagery | 98.7% | 98.7% | 5.5% | 478 |
| Fires, no imagery | 96.7% | 98.8% | 7.4% | 239 |
| Fires, flood imagery | 94.8% | 97.9% | 7.1% | 240 |
| Fires, fire imagery | 98.1% | 98.3% | 5.5% | 160 |

By share of homes badly damaged, same design:

| Badly damaged | Counties: range held | Counties: median homes visited | Fires: range held | Fires: median homes visited |
|---|---|---|---|---|
| Under 1% | 99.0% | 1,119 | 100% | 1,185 |
| 1 to 3% | 99.1% | 799 | | |
| 3 to 10% | 94.6% | 560 | 98.9% | 320 |
| 10 to 30% | 95.4% | 319 | 95.6% | 320 |
| Over 30% | 96.3% | 160 | 95.9% | 160 |

**Helene, 30 North Carolina counties, held out:** the range held the truth in 96.7%
of 180 runs.

**With NC Recon's real imagery readings and real ground calls**
([areas.json](areas.json), 1,000 draws each):

- Swannanoa after Helene: rescue teams rated 178 homes and called 64 badly damaged.
  Imagery alone said 19. After 88 visits the count typically says 61, range 45 to 86.
- Altadena after the Eaton fire: 1,533 homes, 1,121 badly damaged. Imagery alone said
  948. After 160 visits the count typically says 1,126, range 959 to 1,253.

The replay in the app is one draw on Swannanoa with a seed fixed before the result
was known (4827, the disaster number). It said 79, range 59 to 99, after 96 visits.
The true number was 64.

## Where it is weak

- **Rare damage.** Where under 3% of homes are badly damaged the range stays wide or
  takes many hundreds of visits. Count a smaller place or a list of reported homes.
- **Homes missing from the list.** The range is about the homes on the list and
  nothing else. In Swannanoa, rescue teams marked 93 homes Major or Destroyed inside
  the assessed area. 78 are on the list the count is drawn from, 7 are there but not
  as homes, and 8 are not there at all. That is one place, measured with
  `pipeline/scripts/list_gaps.py`, so do not read 16% as a general rate. It is also a least number: a point counts as
  on the list when a listed home is within 25 m, so a missing house beside a listed
  one is not noticed. Crews can
  report homes that are not on the list, and those are shown beside the number, never
  inside it.
- **Homes nobody can reach.** With 10% out of reach, the range in counties went from
  26% either side of the truth to 44%. In fires, from 23% to 27%. That is real
  uncertainty, and the app shows it.
- **Short lists.** Under about 300 homes, crews end up visiting most of them
  ([small.txt](small.txt), development disasters). Under 100 the app says to visit
  them all.
- **Imagery saves few visits after floods:** 400 against 418. After fires it saved a
  third, 160 against 239, with imagery errors simulated at the rate measured in
  Altadena.
- **What the tests cover.** FEMA's records are of people who applied for aid, not of
  every home. In the counties, streets inside a block group are not known, so we also
  tested the worst case, all the damage of a block group side by side: the range
  still held at least 94.5% of the time.
- **Not tested on their own:** the ranges for each FEMA level, and flood zone as a
  prior. A poor prior makes the range wider. It does not bias the number.
- **The visits themselves are trusted.** The method cannot see a crew that rates
  homes too high or too low. In 200 simulated counts per line, rating one home in five
  one level too high put the estimate 11% too high, and the range held the truth 89%
  of the time instead of 96.5% ([mess.txt](mess.txt), development areas, made-up
  damage). The log keeps who recorded what.
- **Records loaded from another form.** Records without our home code are matched by
  their pin. With pins 20 to 35 m off, 2 to 5% landed on the house next door and the
  estimate came out 14 to 18% high, inside its range. About one record in five is left
  for a person to place. Typed codes avoid this.
- **Drills are practice.** The sealed answer in a drill is made-up damage on real
  homes. It tests the crews and the workflow, not the imagery.
  In a short drill (about 200 homes, one wave, about 52 homes visited), 200 draws each
  for flood and wind, the range held the sealed answer 97.5% and 98.5% of the time, and
  was typically 64 homes wide (`pipeline/scripts/drill_check.py`).
- **Never yet used in a live disaster.**

## When things break

- **No signal, or the server is down.** A crew's list and its map stay on the phone,
  the page opens without a connection, and results wait and send themselves. Tested
  by stopping the server, reloading the page, rating homes with a photo and starting it
  again, on the same layout as ncrecon.com. In a Chromium browser only: an iPhone has
  not been tried yet.
- **Federal sites hang.** Outside sources that accept a connection and never answer
  used to fill the server until no crew could save. Now part of the server is kept for
  crews. With every outside source hanging and 80 people on the map, 60 of 60 results
  saved, the slowest in 0.1 seconds (`pipeline/scripts/feeds_stall.py`).
- **The server dies while crews are sending.** `pipeline/scripts/count_stress.py`
  sends results from many crews at one internet address and kills the server without
  warning. 10 crews with two kills and 20 crews with one: 160 homes each time, none
  lost, none changed, none recorded twice. The server was back in 1.2 seconds, with
  or without an outside connection.

## Checking a count

`Download with visit log` gives the list, the seed, the drawn order, every step and
the number as it stood.
Anyone can redraw the list and work the numbers out again:

```bash
python -m terratriage.ops.survey verify ncrecon-count-xxxxxxxx.zip
```

This proves the list matches the seed and the numbers match the log. That the list
was drawn *before* the visits rests on the fingerprint in the server's audit log, so
send the fingerprint to the state when the count starts.

## Who can see and change what

A count made with a county key is a county record. Only key holders can change it or
see single homes; others see totals. A count made without a key is practice. It is
marked as practice, never listed, and never goes in a FEMA packet, but anyone with
its link can open and change it.

## References

- Clopper and Pearson (1934), exact limits for a proportion.
- Korn and Graubard (1998), exact limits for survey data.
- National Center for Health Statistics, data presentation standards for proportions
  (Series 2, No. 175, 2017).
- Dalenius and Hodges (1959), group boundaries. Neyman (1934), sharing out visits.
