// Small helpers for an assessed area, shared by the map, the search and the
// assessment screen.
import { ratesHomes, type FemaClass, type OpsAreaSummary } from "./ops";

/** The name an analyst gave the area; older assessments only have their id. */
export const areaTitle = (id: string, name?: string) =>
  name ||
  id
    .replace(/_[0-9a-f]{4}$/, "")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());

/** "Hurricane / Tropical Storm Helene (NC)" -> "Hurricane Helene" */
export const plainEvent = (n: string) =>
  n
    .replace(/\s*\([^)]*\)\s*$/, "")
    .replace(/^Hurricane \/ Tropical Storm /, "Hurricane ")
    .replace(/^Wildfires and Straight-Line Winds$/, "Los Angeles wildfires, 2025");

export const sevOf = (a: { expected_counts: Partial<Record<FemaClass, number>> }) =>
  (a.expected_counts.major ?? 0) + (a.expected_counts.destroyed ?? 0);

/** What a list says about an assessed place: a total only where imagery may give one. */
export const areaSays = (a: OpsAreaSummary) =>
  ratesHomes(a.hazards)
    ? `~${Math.round(sevOf(a)).toLocaleString()} Major or Destroyed`
    : `${(a.n_structures - (a.not_assessed?.total ?? 0)).toLocaleString()} buildings read`;

export const centerOf = (a: OpsAreaSummary): [number, number] | null =>
  a.aoi.center ?? (a.bbox ? [(a.bbox[0] + a.bbox[2]) / 2, (a.bbox[1] + a.bbox[3]) / 2] : null);

export const isNC = (a: OpsAreaSummary) => (a.event?.declarations ?? []).some((d) => d.endsWith("-NC"));
