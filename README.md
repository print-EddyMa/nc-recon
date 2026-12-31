<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/logo-dark.png">
    <img src="docs/brand/logo-light.png" alt="NC Recon" width="420">
  </picture>
</p>

<h3 align="center">How many homes did the storm wreck?<br>Visit a few hundred. Get a number you can defend.</h3>

<p align="center">
  <a href="https://ncrecon.com/app/"><b>Open the app</b></a> ·
  <a href="https://ncrecon.com">ncrecon.com</a> ·
  <a href="docs/count/METHOD.md">How the count works</a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-Apache--2.0-ff5a1f?style=flat-square" alt="Licence: Apache 2.0"></a>
  <img src="https://img.shields.io/badge/API_keys-none_needed-2b2b2b?style=flat-square" alt="No API keys needed">
  <img src="https://img.shields.io/badge/data-public-2b2b2b?style=flat-square" alt="Public data">
  <img src="https://img.shields.io/badge/runs-on_a_laptop-2b2b2b?style=flat-square" alt="Runs on a laptop">
</p>

<p align="center">
  <a href="#five-minutes-with-it"><img src="docs/media/drill.gif" alt="A flood drill in Boone, North Carolina. Crews' ratings fill the map wave by wave, the number narrows, and the sealed true answer is revealed inside the range" width="100%"></a>
</p>
<p align="center"><sub>A drill in Boone, North Carolina: real homes, made-up damage. After the first wave the range just missed the sealed answer, 112. NC Recon asked for another wave, and the second range held it.</sub></p>

<p align="center">
  <a href="#run-it">Run it</a> ·
  <a href="#five-minutes-with-it">Five minutes with it</a> ·
  <a href="#does-it-work">Does it work?</a> ·
  <a href="#what-it-cannot-do">What it cannot do</a> ·
  <a href="#where-the-data-comes-from">Data</a> ·
  <a href="CONTRIBUTING.md">Contribute</a>
</p>

## Why this exists

In September 2024 Hurricane Helene hit western North Carolina. In the days after
a storm like that, a county has to tell the state how many homes are destroyed or
have major damage. Most of them have not been seen yet. Count too low and help is
asked for late. Count too high and it comes apart when FEMA checks.

We first tried to answer it from the air. After a wildfire that
held up in our one held-out test. After a flood it did not: from above, a house with four feet of water in it looks like a
house. So we changed the question. **Imagery and flood maps say where to look.
People at the door decide the number.**

NC Recon picks which homes to visit, in an order nobody can steer, and turns the
answers into one line an official can sign: *at least this many, best estimate,
range, and how it was worked out.*

## See it

<table>
  <tr>
    <td width="33%" valign="top"><img src="docs/media/app-map.jpg" alt="The live map of North Carolina with alerts, damage reports and rivers over flood stage"></td>
    <td width="33%" valign="top" align="center"><img src="docs/media/app-crew.jpg" alt="A crew's visit list on a phone, with one button for each FEMA damage level" width="62%"></td>
    <td width="33%" valign="top"><img src="docs/media/drill-cards.jpg" alt="Printed drill cards, each describing made-up damage at one home"></td>
  </tr>
  <tr>
    <td valign="top"><sub><b>One live map.</b> Alerts, damage reports, rivers over flood stage, shelters and road closures. One search for any town, address or past disaster.</sub></td>
    <td valign="top"><sub><b>One tap per home.</b> Stops of four neighbours. Keeps working with no signal and sends later.</sub></td>
    <td valign="top"><sub><b>Practise before the storm.</b> Print the cards, send people round a building, and see if the count finds the sealed answer.</sub></td>
  </tr>
</table>

## Run it

You need macOS or Linux, [Python 3.12 or newer](https://www.python.org/downloads/) and [Node 22 or newer](https://nodejs.org/). No keys, no account.

```bash
git clone --depth 1 https://github.com/print-EddyMa/nc-recon.git
cd nc-recon
./run.sh
```

Open <http://127.0.0.1:8000>. The first run downloads about 250 MB, takes
about 1 GB of disk, and took 81 seconds on our laptop. After that it starts in
seconds. We test it on macOS with Python 3.13.

`./run.sh --models` adds the wildfire model. The flood and wind model is a separate
[474 MB download](pipeline/weights/README.md). To put it on a server for
a county, with sign-in, HTTPS and backups, see [DEPLOYMENT.md](docs/ops/DEPLOYMENT.md).

## Five minutes with it

1. Open the menu, then **Count damaged homes**.
2. Choose **Around a place**, search a town you know, and change the distance until the list has about 200 homes. The first wave is then about 50 of them. Any place in the country works.
3. Tick **This is a drill**, choose flood or wind, and press **Draw the drill**. The true number is now sealed.
4. Send a wave. Open crew 1's list in another tab and the damage cards beside it, and rate the homes from the cards.
5. Close the wave. You have a number and a range, and NC Recon tells you whether to send another wave or stop.
6. Finish, and the sealed answer is opened. Did your range hold it?

Then try the search on the map: `Hurricane Floyd`, `flood 2018`, or your own town. It knows federal disasters back to 1954.

Your copy answers only to your own computer. To use it from phones, [put it on a server](docs/ops/DEPLOYMENT.md) or use [ncrecon.com/app](https://ncrecon.com/app/).

## Does it work?

**We replayed 153 past disasters it was never tuned on, and the range held the true
number at least 9 times in 10**, counting the homes on the building list. The visits
were simulated. The true numbers are FEMA's and CAL FIRE's own inspections. We wrote the pass
mark down first, scored once, and published it: [the rule](docs/count/RULE.md),
[the results](docs/count/METHOD.md#results), [the raw file](docs/count/holdout.json).

| What we tested | What happened |
|---|---|
| The count, on 444 places in 153 disasters | Range held the truth in 94.8% to 98.7% of simulated counts. Median error of the estimate 5.5% to 10% |
| The count, Helene, 30 North Carolina counties | Range held the truth in 96.7% of 180 simulated counts |
| Wildfire imagery, Eaton fire 2025, 2,246 buildings held out | 95.7% of the buildings it called badly damaged were, and it found 94.2% of them ([model card](docs/model/MODEL_CARD.md)) |
| **Flood imagery, Barnardsville after Helene** | **About as good as chance.** 44 of 390 calls were right ([what happened](docs/model/FLOOD_MODEL.md)). So after a flood, NC Recon gives no damage level or total from imagery |
| Crash test: 20 crews sending at once, server killed mid-way | 160 of 160 homes kept, none changed, none twice |

## What it cannot do

- **It has never been used in a live disaster.** It is ready for a drill, or to run beside your usual process.
- It counts only the homes on the list. In Swannanoa at least 15 of 93 badly damaged homes were missing from it.
- It does not replace the list of damaged homes FEMA asks for. It tells you how long that list is likely to be, and where to go next.
- If crews rate homes too high, the number is too high. It cannot see that.
- Where under 3 homes in 100 are badly damaged, the range is wide or takes many hundreds of visits.

NC Recon is decision support. It is not an official FEMA or state damage
assessment, and neither has endorsed it.

<details>
<summary><b>Everything else it does</b></summary>

<br>

- **Assess.** Type a FEMA disaster number. It reads the declaration, finds before and after imagery, finds every building, and says which ones a person should look at first. Damage levels from imagery only after wildfire.
- **Load your own records.** Survey123 and CrisisTrack exports, or results typed in from paper.
- **Respond.** Roads likely cut, people cut off, lifelines at risk, landing-zone candidates and 1 km search sectors in US National Grid, as KML for TAK and Google Earth.
- **Export.** FEMA's damage survey fields, GeoPackage, File Geodatabase, KML, CSV, a one-page statement, and the state's initial damage assessment packet.
- **Field reports.** Photos and notes from a phone, kept when there is no signal.
- **Check itself.** Every assessment recounts its totals a second way, checks imagery dates and alignment, and labels the exports if a check fails.
- **Brief.** The situation in six lines, every figure tied to numbered evidence. Fixed rules by default. With an Anthropic key on the server, Claude can write it from area totals only, and code drops any line whose numbers do not trace.
- **"Is my street OK?"** A public answer for an area that never shows one home.

</details>

<details>
<summary><b>The models, and how far to trust each</b></summary>

<br>

| Model | What it does | Where it is used | How well it is known |
|---|---|---|---|
| **ncrecon-dmg-v0** (NC Recon's own) | Before and after chips of each building, a frozen ResNet-18 and a logistic regression, five FEMA damage levels. Trained only on public-domain imagery (USDA NAIP, NOAA NGS) and CAL FIRE labels. | Wildfire, replacing the general model | Eaton fire, one pre-registered held-out test: precision 95.7%, recall 94.2%, 2,246 buildings. [Model card](docs/model/MODEL_CARD.md) |
| **General image model** (xView2 baseline, CMU SEI, BSD-3) | A Keras classifier exported to ONNX, read on onnxruntime. Released as a checked download (SHA-256 `711fbdd4…`). | Flood and wind (channel E1) | Trained on xBD (non-commercial terms). Close to chance on flood and landslide damage in our one test. [Weights](pipeline/weights/README.md) |
| **ncrecon-flood-v1** (NC Recon's own) | The same method trained on Buncombe County's Helene damage points. | North Carolina floods and landslides: sends buildings to review and orders the list, never makes a call | Did not meet its pre-set rule. Weights are not published. [Result](docs/model/FLOOD_MODEL.md) |
| **Change signal** (E2) | Pixel change inside each footprint against the whole town, on a co-registered pair. Switched off when the pair is misaligned by more than 1 pixel. | Every hazard | An independent second route the self-checks compare against. |
| **Context channels** | Blue tarps (E4), published river crests for flood depth (E5), lidar ground change (E6), hazard footprints (fire perimeters, ShakeMap, landslides). | Per hazard | Each reports when it is unavailable and why. |
| **Fusion** | Combines the channels into a probability per level with an 80% interval, and routes uncertain and severe calls to people. | Every assessment | Probabilities are not yet calibrated on ground truth; ranges are wider than shown. |
| **Claude** (optional) | Writes the area brief from area totals only; code traces every figure. | Brief, only if a key is set | Off by default; never sees addresses or single buildings. |

</details>

## Where the data comes from

Everything NC Recon reads is public.

<details>
<summary><b>The main sources</b></summary>

<br>

| Kind | Sources |
|---|---|
| Disasters and events | OpenFEMA declarations and housing assistance, NWS alerts, NHC storm tracks, USGS ShakeMap, NIFC fire perimeters, NC Geological Survey landslides |
| Buildings | FEMA USA Structures (CC BY 4.0), USACE National Structure Inventory, OpenStreetMap gap-fill (ODbL) |
| Imagery | NC OneMap orthoimagery (2020 to 2023 and post-Helene 2025), NOAA NGS Emergency Response Imagery, USDA NAIP, Maxar Open Data (CC BY-NC 4.0), Civil Air Patrol photos (FEMA) |
| Elevation and water | USGS 3DEP, NC 2025 QL1 lidar, USGS Water Data and peak flows, USGS high-water marks, NOAA NWPS forecasts, NC FIMAN gauges, NCEM published crests |
| Response | OpenStreetMap lifeline facilities, FEMA hospitals, USACE dams, EPA facilities and water systems, FAA heliports, ESA WorldCover, DOE ODIN and Duke Energy outages, FEMA open shelters, Census and CDC SVI |
| Live conditions | NASA GIBS (GOES-East, VIIRS, IMERG, SMAP, OPERA), NWS NEXRAD radar, NCDOT closures and cameras, NASA FIRMS (optional key) |
| Field records for comparison | CAL FIRE damage inspections, FEMA damage assessments, Buncombe County search-team categories, UNCA NEMAC damage points |

</details>

Every source with its endpoint, licence and caveats: [DATA_SOURCES.md](docs/ops/DATA_SOURCES.md).
**Costs:** none to run it yourself. The only optional keys are NASA FIRMS (fire
detections, free) and Anthropic (the written brief, paid).

## Help make it better

The most useful thing you can do is **run a drill with people who do damage
assessment and tell us where it got in the way.** County emergency managers,
CERT teams and fire departments: open a
[drill report](https://github.com/print-EddyMa/nc-recon/issues/new/choose) or
write to **ma.eddy.work@gmail.com**. It is free, and we will help you set it up.

Code, data sources and better flood ideas are welcome too: [CONTRIBUTING.md](CONTRIBUTING.md).

## Find your way around

| | |
|---|---|
| [docs/count/METHOD.md](docs/count/METHOD.md) | How the number is made, tested, and where it is weak |
| [docs/ops/OPERATIONS.md](docs/ops/OPERATIONS.md) | What to do on the day |
| [docs/ops/DEPLOYMENT.md](docs/ops/DEPLOYMENT.md) | Servers, keys, backups |
| [docs/architecture/ARCHITECTURE.md](docs/architecture/ARCHITECTURE.md) | How the parts fit together |
| [MODEL_CARD.md](MODEL_CARD.md), [BIAS_AUDIT.md](BIAS_AUDIT.md) | The models and who they could fail |
| `pipeline/` | Python: the server, the count, imagery, models and tests |
| `web/` | React: the app, and the home page in `web/home` |
| `deploy/` | The Cloudflare Worker and the live server |

## Licence

Code: [Apache 2.0](LICENSE). Public data keeps its own terms, some of them
non-commercial: [LICENSES.md](LICENSES.md). Found a security problem? Please
[report it privately](SECURITY.md).
