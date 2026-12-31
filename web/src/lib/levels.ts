/* What each FEMA damage level looks like. From the FEMA Preliminary Damage
 * Assessment Guide, July 2025, Tables 29 and 30 (public domain). The same text
 * is printed on crew lists: pipeline/src/terratriage/ops/ratings.py. */
import type { FemaClass } from "./ops";

export const LEVEL_GUIDE: [FemaClass, string, string][] = [
  ["no_damage", "No damage from this event.", "No damage from this event."],
  ["affected", "Cosmetic only. Water no higher than a crawl space or unfinished basement.", "Cosmetic only, like the skirting. Water below the floor system."],
  [
    "minor",
    "Water in a living space, below the electrical outlets. Damage that is not structural: roof covering, drywall, furnace.",
    "Water reached the floor system but not the living space. Still on its foundation.",
  ],
  [
    "major",
    "Water at or above the electrical outlets. Part of the roof, a wall or the foundation has failed.",
    "Water inside the living space. Moved off its foundation, or the roof is badly damaged.",
  ],
  [
    "destroyed",
    "Water at or above the ceiling. Only the foundation is left, two or more main parts have failed, or it is about to collapse or slide.",
    "Water at or above the ceiling. The frame is bent or twisted, or most of the roof or wall framing is gone.",
  ],
];
