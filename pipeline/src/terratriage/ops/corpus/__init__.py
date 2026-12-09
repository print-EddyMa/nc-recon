"""History-and-benchmark corpus: official damage records NC Recon learns from and is scored against.

Sources (all US Government or state open data, pulled in bulk, never committed):

* OpenFEMA NFIP redacted claims v3 (flood insurance claims since 1978)
* OpenFEMA Individuals and Households Program valid registrations v2 (FEMA
  inspected damage per household; includes Helene DR-4827)
* OpenFEMA IA housing registrants, large disasters v1
* OpenFEMA disaster declarations summaries v2
* FEMA Historical Geospatial Damage Assessment database (observed records only)
* CAL FIRE DINS damage inspections

Every count quoted anywhere comes from ``store.stats()``, which reads the files
on disk. Row-level IHP data (income, age, needs) never leaves this package:
only suppressed aggregates are written to ``derived/`` and served.
"""

import os
from pathlib import Path

_HERE = Path(__file__).resolve()
_PIPELINE = _HERE.parents[4]


def corpus_dir() -> Path:
    return Path(os.environ.get("NCR_CORPUS_DIR") or (_PIPELINE / "data" / "corpus"))


def raw_dir() -> Path:
    return corpus_dir() / "raw"


def derived_dir() -> Path:
    return corpus_dir() / "derived"


# A cell (block group, county, level) with fewer households than this is
# suppressed: the count is withheld and the dollar figures with it.
MIN_CELL = 10
