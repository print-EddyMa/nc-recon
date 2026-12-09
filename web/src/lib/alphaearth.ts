/**
 * AlphaEarth change overlay for the Assess map: where the ground changed more
 * between two annual AlphaEarth embeddings (Google DeepMind, 10 m) than it
 * normally changes in two years. Area-level triage only: never a building's
 * damage evidence. Served by /ops/areas/{area}/alphaearth (+ .png).
 */
import type { Map as MlMap } from "maplibre-gl";
import { useEffect, useState } from "react";
import { API_URL } from "./catalog";
import { authHeaders } from "./ops";

export interface AlphaEarthSummary {
  area: string;
  available: boolean;
  running?: boolean;
  refused?: boolean;
  detail?: string;
  error?: string | null;
  years?: { before: number; after: number; control: [number, number] };
  corners?: [number, number][];
  display_floor?: number;
  pixels?: { valid: number; above_floor: number; above_floor_share: number | null };
  measured?: number;
  above_normal?: number;
  attribution?: string;
  caveats?: string[];
  product_role?: string;
}

export interface AlphaEarthLayerData {
  summary: AlphaEarthSummary;
  /** object URL of the overlay PNG, when computed */
  png: string | null;
}

const base = (area: string) => `${API_URL}/ops/areas/${encodeURIComponent(area)}/alphaearth`;

/** Summary and overlay for an area, fetched only while the layer is on. */
export function useAlphaEarth(areaId: string | null, on: boolean): AlphaEarthLayerData | null {
  const [data, setData] = useState<{ area: string; d: AlphaEarthLayerData } | null>(null);
  useEffect(() => {
    if (!on || !areaId) return;
    let url: string | null = null;
    let dead = false;
    (async () => {
      try {
        const r = await fetch(base(areaId), { headers: authHeaders(), signal: AbortSignal.timeout(30_000) });
        if (!r.ok) throw new Error(String(r.status));
        const summary = (await r.json()) as AlphaEarthSummary;
        let png: string | null = null;
        if (summary.available) {
          const p = await fetch(`${base(areaId)}.png`, { headers: authHeaders(), signal: AbortSignal.timeout(30_000) });
          if (p.ok) png = url = URL.createObjectURL(await p.blob());
        }
        if (!dead) setData({ area: areaId, d: { summary, png } });
      } catch (e) {
        if (!dead)
          setData({
            area: areaId,
            d: { summary: { area: areaId, available: false, detail: `could not load (${(e as Error).message})` }, png: null },
          });
      }
    })();
    return () => {
      dead = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [areaId, on]);
  return on && areaId && data?.area === areaId ? data.d : null;
}

/** Draws the overlay as a MapLibre image source under the structures. */
export function useAlphaEarthMapLayer(
  mapRef: { readonly current: MlMap | null },
  ready: boolean,
  styleEpoch: number,
  data: AlphaEarthLayerData | null,
) {
  const png = data?.png ?? null;
  const corners = data?.summary.corners;
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !png || !corners || corners.length !== 4) return;
    const id = "ops-alphaearth";
    try {
      map.addSource(id, {
        type: "image",
        url: png,
        coordinates: corners as [[number, number], [number, number], [number, number], [number, number]],
      });
      const layers = map.getStyle().layers;
      let lastDrawn = -1;
      layers.forEach((l, i) => {
        if (l.type !== "symbol") lastDrawn = i;
      });
      map.addLayer(
        { id, type: "raster", source: id, paint: { "raster-opacity": 0.85, "raster-fade-duration": 0, "raster-resampling": "nearest" } },
        layers[lastDrawn + 1]?.id,
      );
    } catch {
      /* style mid-swap: the styleEpoch bump re-runs this */
    }
    return () => {
      try {
        if (map.getLayer(id)) map.removeLayer(id);
        if (map.getSource(id)) map.removeSource(id);
      } catch {
        /* map torn down */
      }
    };
  }, [mapRef, ready, styleEpoch, png, corners]);
}
