/* The data-source board shared by the top-bar Sources button and the
 * Sources screen: the status words and a hook that keeps the board fresh. */
import { useCallback, useEffect, useState } from "react";
import { API_URL } from "./catalog";
import { loadHealth, type HealthBoard, type HealthRow } from "./ops";
import type { Status } from "../components/ui/kit";

export const ROW_STATUS: Record<HealthRow["status"], Status> = {
  ok: "ok",
  stale: "warn",
  down: "bad",
  unconfigured: "unknown",
};
export const STATUS_WORD: Record<HealthRow["status"], string> = {
  ok: "OK",
  stale: "Delayed",
  down: "Not answering",
  unconfigured: "Not set up",
};
/** What people see: sources in use. One that needs an account nobody has set up
 * is the administrator's business (run.py ops-health lists them all). */
export const shownSources = (h: HealthBoard | null) =>
  (h?.sources ?? []).filter((s) => s.status !== "unconfigured" && s.source !== "usgs_waterservices_legacy");
/** What still works while a source is away. */
export const WITHOUT: Record<string, string> = {
  nsi: "New assessments use FEMA's building data instead; no foundation heights.",
  fiman: "River levels still come from USGS and NOAA.",
  duke_outages: "No outage figures. Check Duke Energy's own map.",
  nc_orthos: "New assessments wait for imagery or use NOAA's.",
  usa_structures: "New assessments use OpenStreetMap outlines.",
};

// display names; anything not listed is derived from the connector id
const NAMES: Record<string, string> = {
  damage_model: "Damage model",
  usgs_water: "USGS Water Data",
  nwps: "NOAA NWPS river forecasts",
  fiman: "NC FIMAN gauges",
  nws_alerts: "NWS alerts",
  openfema: "OpenFEMA",
  nsi: "USACE National Structure Inventory",
  usa_structures: "FEMA USA Structures",
  nc_orthos: "NC OneMap orthoimagery",
  noaa_eri: "NOAA emergency response imagery",
  ncem_peak_stage: "NCEM Helene peak stages",
  cap_photos: "Civil Air Patrol photos",
  nc_lidar_2025: "NC lidar 2025 and USGS 3DEP",
  duke_outages: "Duke Energy outages",
  fema_shelters: "FEMA open shelters",
  google_earth_engine: "Google Earth Engine",
  nasa_earthdata: "NASA Earthdata",
  nasa_opera: "NASA OPERA",
  alphaearth: "AlphaEarth embeddings",
  wpc_ero: "WPC excessive rainfall outlook",
  faa_tfr: "FAA flight restrictions",
  adsb_lol: "adsb.lol aircraft",
  nasa_firms: "NASA FIRMS fire detections",
  drivenc_cameras: "NCDOT DriveNC cameras",
};
export const pretty = (s: string) => NAMES[s] ?? s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

export function useHealth() {
  const [h, setH] = useState<HealthBoard | null>(null);
  const [err, setErr] = useState(false);
  const load = useCallback((recheck = false) => {
    if (!API_URL) return;
    loadHealth(recheck)
      .then((d) => {
        setH(d);
        setErr(false);
      })
      .catch(() => setErr(true));
  }, []);
  useEffect(() => {
    load();
    const t = window.setInterval(() => load(), 5 * 60_000);
    return () => window.clearInterval(t);
  }, [load]);
  // a re-check runs in the background on the server: look again until it lands
  const refreshing = h?.refreshing ?? false;
  useEffect(() => {
    if (!refreshing) return;
    const t = window.setInterval(() => load(), 3000);
    return () => window.clearInterval(t);
  }, [refreshing, load]);
  return { h, err, load, refreshing };
}
