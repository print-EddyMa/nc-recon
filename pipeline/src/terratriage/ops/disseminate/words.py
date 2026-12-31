"""Plain words for everything that leaves the system.

A run records why a call is uncertain, or what evidence was missing, as short
codes ("LOW_CONFIDENCE_0.48", "NO_WSE_SOURCE_ON_REACH"). They are exact and
stay in the machine-readable columns; a person reading a brief, a spreadsheet
or a map popup gets these sentences instead.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")
CHANNEL = {"E1": "the photo classifier", "E2": "the before and after comparison", "E3": "field photos",
           "E4": "roof tarps", "E5": "flood depth", "E6": "ground change from lidar",
           "H": "the storm footprint", "M1": "the NC Recon model", "M2": "the NC Recon flood model"}
_REVIEW = (
    (r"LOW_CONFIDENCE_", "low confidence"),
    (r"UNCALIBRATED_SEVERE_CALL_", "every Major or Destroyed call is checked by a person"),
    (r"NOT_ASSESSED_NO_FOOTPRINT", "no building outline to read"),
    (r"DAMAGED_LEVEL_NOT_SET", "damaged, and a person needs to set the level"),
    (r"POSSIBLE_DAMAGE_", "called undamaged, with some signs of damage"),
    (r"NONADJACENT_", "the evidence disagrees"),
    (r"PREDICTION_SET_", "more than one level is likely"),
    (r"ROOF_UNDER_CANOPY_", "trees over the roof"),
    (r"POSSIBLE_CLOUD_", "cloud or haze over the roof"),
    (r"IMAGE_NODATA_", "part of the photo is missing"),
    (r"NO_DAMAGE_UNCHECKED", "called undamaged from one source only"),
)
_MISSING = {
    "NO_WSE_SOURCE_ON_REACH": "no flood gauge on this reach",
    "NOT_APPLICABLE_FOR_HAZARD": None,
    "NO_FOOTPRINT": "no building outline, so not assessed",
    "MISREGISTERED": "the two photos do not line up well enough",
    "IMAGE_NODATA": "the photo is missing here",
    "POSSIBLE_CLOUD": "cloud or haze over the roof",
    "NO_POST_EVENT_LIDAR": "no lidar flown after the event",
    "LIDAR_UNAVAILABLE": "lidar was not available",
    "REPLACED_BY_M": None,
    "M2_OFF": None,
    "M2_OTHER_IMAGERY": "not trained on this kind of photo",
}


def review(reasons: list[str] | None) -> str:
    """Why a person should look at a building, each reason once."""
    out: list[str] = []
    for r in reasons or []:
        m = re.match(r"KEY_CHANNEL_(\w+?)_UNAVAILABLE", r)
        words = (f"{CHANNEL.get(m.group(1), m.group(1))} could not be used" if m
                 else next((w for pat, w in _REVIEW if r.startswith(pat)), r.replace("_", " ").lower()))
        if words not in out:
            out.append(words)
    return "; ".join(out)


def missing(channel: str, reason: str) -> str | None:
    """One line for evidence that could not be used, or None when it never applied."""
    for code, words in _MISSING.items():
        if reason.startswith(code):
            return words and (words if channel == "ALL" else f"{CHANNEL.get(channel, channel)}: {words}")
    return f"{CHANNEL.get(channel, channel)}: not available"


def pair(reason: str) -> str | None:
    """What the ages of the two photos mean for a reader; None for bookkeeping codes."""
    m = re.match(r"POST_IMAGE_(\d+)(?:-(\d+))?D_AFTER_INCIDENT", reason)
    if m:
        lo, hi = m.group(1), m.group(2)
        if int(hi or lo) < 21:
            return None
        return (f"The after photo was taken {lo}{f' to {hi}' if hi else ''} days after the event began. "
                "Repairs and demolition since then can look like no damage or like loss.")
    m = re.match(r"PRE_IMAGE_(?:GE_)?(\d+)Y_OLD", reason)
    if m:
        n = int(m.group(1))
        return f"The before photo is {'at least ' if 'GE_' in reason else ''}{n} year{'s' if n > 1 else ''} older."
    if reason.startswith("SEASON_"):
        return "Trees were in leaf in one photo and bare in the other."
    return None


FLOOD = {"riverine_flood", "flash_flood", "landslide"}
FLOOD_NOTE = ("Flood and landslide damage is hard to see from above. In our one independent test (Barnardsville, NC), "
              "1 in 9 damage calls was right. Use these figures to choose where to look, not as a count.")


def rates_homes(hazards: list[str] | None) -> bool:
    """Whether a level read from imagery may be written down as a home's
    damage level. Only wildfire has passed a test on homes the model had not
    seen; after floods the calls were no better than chance, and wind has
    not been tested. Everywhere else imagery only says where to look."""
    return "wildfire" in (hazards or [])


SIGNS = ("minor", "major", "destroyed")          # a call that counts as a damage sign where levels are not given
LOOK_FIRST = ("Imagery has not been shown to rate buildings for this hazard, so no level or total is given. "
              "It says where to look first. For a number, count homes with crew visits.")


def flood_note(hazards: list[str] | None) -> str:
    """The measured accuracy (docs/model/FLOOD_MODEL.md), for every page that leads with a damage figure."""
    return FLOOD_NOTE if FLOOD & set(hazards or []) else ""


def warning(w: str) -> str | None:
    m = re.match(r"(\d+) NSI structure points have no footprint", w)
    if m:
        return f"{int(m.group(1)):,} buildings on record had no outline to read. They are counted as not assessed."
    m = re.match(r"USA Structures footprints digitised from footprint imagery (\d{4})", w)
    if m:
        return f"Building outlines date from {m.group(1)}. Newer buildings may be missing."
    if w.startswith("CNN uncalibrated"):
        return "Probabilities are not yet calibrated on local records, so real uncertainty is wider than the ranges."
    if w.startswith("USACE NSI unavailable"):
        return ("The federal building inventory was not available. People are estimated from building outlines, and "
                "buildings without an outline are not counted.")
    if w.startswith("pre/post images misaligned"):
        return "The two photos do not line up well enough to compare pixel by pixel, so that check was off."
    m = re.match(r"flood model \(M2\): (\d+) of (\d+) buildings scored", w)
    if m:
        return None if m.group(1) == m.group(2) else (
            f"The flood model could read {int(m.group(1)):,} of {int(m.group(2)):,} buildings. The rest got no "
            "second look.")
    if w.startswith("flood model (M2) unavailable"):
        return "The flood model was not available, so no building got a second look from it."
    if re.match(r"hazard footprint|flood depth \(E5\)|NCEM peak stage|lidar ground change \(E6\)", w) or (
            "no NCEM peak-stage layer" in w):
        return None
    return w


def dates(v: Any) -> str:
    """'2025-01-01..2025-05-31' -> 'Jan to May 2025'; '2024-10-06' -> 'Oct 6, 2024'."""
    s = str(v or "")
    try:
        parts = [datetime.strptime(x[:10], "%Y-%m-%d") for x in s.split("..")]
    except ValueError:
        return s or "date unknown"
    if len(parts) == 1 or parts[0] == parts[-1]:
        return f"{parts[0]:%b} {parts[0].day}, {parts[0].year}"
    a, b = parts[0], parts[-1]
    return f"{a:%b} to {b:%b} {b.year}" if a.year == b.year else f"{a:%b} {a.year} to {b:%b} {b.year}"


def when(utc: str | datetime | None) -> str:
    """A UTC stamp as local time in North Carolina: 'Dec 23, 2026, 6:32 PM ET'."""
    if not utc:
        return "unknown"
    t = utc if isinstance(utc, datetime) else datetime.fromisoformat(str(utc).replace("Z", "+00:00"))
    t = t.astimezone(EASTERN)
    return f"{t:%b} {t.day}, {t.year}, {t.hour % 12 or 12}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'} ET"


def source(name: str) -> str:
    """Public name of an imagery service."""
    s = str(name or "")
    if "Orthoimagery" in s:
        return "NC OneMap aerial photos"
    return s.replace("_", " ")
