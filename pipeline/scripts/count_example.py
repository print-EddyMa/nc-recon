"""Replay a count on Swannanoa after Hurricane Helene, for people to look at.

    NCR_OPS_OUT=... NCR_COUNT_DIR=... python scripts/count_example.py

It goes through the same code as a real count. The homes are those rescue teams
rated in the first days (SARCOP); each "visit" answers with the team's call. The
seed is the disaster number, chosen before the result was known."""
import json
import os
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from terratriage.ops import OPS_OUT, survey  # noqa: E402

HOMES = {"single_family", "multi_family", "manufactured_home"}


def run(seed: int = 4827, waves: int = 5) -> str:
    with open(os.path.join(OPS_OUT, "swannanoa.geojson"), encoding="utf-8") as fh:
        by = {f["properties"]["ncr_id"]: f["properties"] for f in json.load(fh)["features"]}
    with open(os.path.join(OPS_OUT, "swannanoa.sarcop_reference.json"), encoding="utf-8") as fh:
        pairs = [p for p in json.load(fh)["pairs"] if p["program_type"] in HOMES and p["ncr_id"] in by]
    homes = [[p["ncr_id"], *by[p["ncr_id"]]["centroid"], by[p["ncr_id"]].get("occupancy") or "",
              round(sum(by[p["ncr_id"]]["damage_probs"][k] for k in ("major", "destroyed")), 3)] for p in pairs]
    call = {p["ncr_id"]: p["sar"] for p in pairs}
    truth = sum(v in survey.SEVERE for v in call.values())
    doc = survey.create("Swannanoa after Helene, replayed", {"kind": "area", "area": "swannanoa"}, "NC Recon", False, seed=seed,
                        example=(homes, "The homes rescue teams rated in the first days after the storm (SARCOP)", truth))
    cid = doc["id"]
    for _ in range(waves):
        survey.open_wave(cid, "NC Recon")
        todo = [h["id"] for s in survey.state(cid, homes=True)["visits"] for h in s["homes"] if h["outcome"] is None]
        survey.add_visits(cid, [{"id": str(uuid.uuid4()), "home": h, "level": call[h], "at": survey.utc_now()} for h in todo], "rescue teams")
        survey.close_wave(cid, "NC Recon")
        if survey.state(cid)["advice"]["do"] == "finish":
            break
    survey.finish(cid, "NC Recon")
    st = survey.state(cid)
    print(f"{cid}: {len(homes)} homes, truth {truth}")
    for k in st["looks"]:
        print("  ", {x: k[x] for x in ("visited", "found", "estimate", "low", "high")})
    return cid


if __name__ == "__main__":
    run()
