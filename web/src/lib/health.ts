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
  stale: "Stale",
  down: "Down",
  unconfigured: "Not set up",
};
export const HIDDEN = new Set(["usgs_waterservices_legacy"]);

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
