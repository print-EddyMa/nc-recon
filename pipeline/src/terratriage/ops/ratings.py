"""What each FEMA damage level looks like, for crews and for drill cards.

From the FEMA Preliminary Damage Assessment Guide, July 2025, Chapter 3 and
Appendix H (Tables 29 and 30), a public domain US government document. The line
between minor and major flood damage is the electrical outlets (older guides
said 18 inches), and manufactured homes have their own rule."""
from __future__ import annotations

import hashlib

SOURCE = "FEMA Preliminary Damage Assessment Guide, July 2025, Tables 29 and 30"
# level -> (house, manufactured home)
GUIDE = {
    "no_damage": ("No damage from this event.", "No damage from this event."),
    "affected": ("Cosmetic only. Water no higher than a crawl space or unfinished basement.",
                 "Cosmetic only, like the skirting. Water below the floor system."),
    "minor": ("Water in a living space, below the electrical outlets. Damage that is not structural: roof covering, drywall, furnace.",
              "Water reached the floor system but not the living space. Still on its foundation."),
    "major": ("Water at or above the electrical outlets. Part of the roof, a wall or the foundation has failed.",
              "Water inside the living space. Moved off its foundation, or the roof is badly damaged."),
    "destroyed": ("Water at or above the ceiling. Only the foundation is left, two or more main parts have failed, or it is about to collapse or slide.",
                  "Water at or above the ceiling. The frame is bent or twisted, or most of the roof or wall framing is gone."),
}

# What a crew would see, never the level. (house, manufactured home) per hazard.
CARDS = {
    "flood": {
        "no_damage": (["Dry inside and out. The yard is wet. No water line on the walls.",
                       "Flood debris at the end of the driveway. The house, crawl space and garage are dry.",
                       "The street flooded but the water stopped at the mailbox."],
                      ["The yard flooded but there is no water line on the skirting. Dry underneath.",
                       "No sign of water near the home. Steps and skirting are clean."]),
        "affected": (["Water line in the crawl space only. Floors above are dry. The furnace is upstairs and works.",
                      "Six inches of water in an unfinished basement. No furnace or water heater down there. Living areas are dry.",
                      "The carport and fence are down. No water got into the house."],
                     ["Skirting is bent and missing on one side. The water line is below the floor system.",
                      "The porch washed loose. The water line on the piers is under the floor insulation."]),
        "minor": (["Water line 4 inches up the living room wall, well below the outlets. The carpet is soaked.",
                   "Water in the kitchen and hall, 6 inches deep. Outlets are dry. The water was clear and gone in hours.",
                   "The basement flooded and the furnace and water heater were under water. The first floor is dry."],
                  ["The floor insulation and ducts underneath are soaked. No water came inside. The home has not moved.",
                   "Water reached the floor joists. The floors inside are dry. The outdoor air conditioner was under water."]),
        "major": (["Water line above the electrical outlets in the living room and two bedrooms.",
                   "Water line 3 feet up the kitchen wall. The drywall is falling away.",
                   "One foundation wall has caved in along the creek side. The house is standing and the roof is whole."],
                  ["Water line one foot up the inside walls. The home is still on its piers.",
                   "The home has slid partly off its piers, and the floor frame is damaged on one side. The roof and walls are whole."]),
        "destroyed": (["Only the foundation and front steps are left.",
                       "The water line is at the ceiling in every room of the first floor.",
                       "Two walls and the roof have collapsed into the creek."],
                      ["The home is wrapped around a tree and its steel frame is bent.",
                       "The water line inside is at the ceiling."]),
    },
    "wind": {
        "no_damage": (["Leaves and small branches in the yard. The roof, walls and windows are whole.",
                       "The neighbor's tree fell away from the house. Nothing hit it."],
                      ["Branches in the yard. The roof, skirting and windows are whole."]),
        "affected": (["Six shingles are missing and a gutter hangs loose. Dry inside.",
                      "A tree fell on the detached garage. The house was not touched.",
                      "Some siding is loose on one side. No leaks."],
                     ["A few skirting panels blew off. Nothing else.",
                      "A gutter is down and the skirting is dented."]),
        "minor": (["A third of the shingles are gone and one ceiling is stained. The rafters are sound.",
                   "Three windows are broken and rain soaked the drywall in one room. The frame is sound.",
                   "The chimney is cracked and leans away from the house."],
                  ["Two windows and a door are broken. The home has not moved.",
                   "The power hookup and some wall panels are torn off. The home sits square on its piers."]),
        "major": (["A tree went through the roof over a bedroom and broke the rafters. The other rooms are whole.",
                   "Part of the roof frame has failed over the living room. The walls are standing.",
                   "The house has shifted on its foundation. The walls and roof are up."],
                  ["The home has been pushed off its piers and one end wall is broken. The frame is straight.",
                   "Half the roof covering is gone and most windows are out. Rain got into every room."]),
        "destroyed": (["Two outside walls and the roof are down.",
                       "Nothing is left above the foundation."],
                      ["The home rolled over and its frame is twisted.",
                       "Most of the roof and wall framing is gone and the rooms are open to the sky."]),
    },
}
BLOCKED = {"flood": "The bridge on the way in is out. You cannot see the home from here.",
           "wind": "Trees and live wires block the road. You cannot see the home from here."}


def card(hazard: str, level: str, manufactured: bool, key: str) -> str:
    opts = CARDS[hazard][level][int(manufactured)]
    return opts[int(hashlib.sha256(key.encode()).hexdigest(), 16) % len(opts)]
