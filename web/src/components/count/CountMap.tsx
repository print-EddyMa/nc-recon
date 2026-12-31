/* The homes of a count on a map: the whole list faintly, the homes on the
 * visit list as rings, and each visited one filled with what crews found. */
import { useEffect, useMemo } from "react";
import type { GeoJSONSource, MapMouseEvent } from "maplibre-gl";
import { outcomeHex, type VisitHome } from "../../lib/count";
import { GROUND_TILES } from "../../lib/ground";
import { useMapLibre } from "../../lib/useMapLibre";
import { useTheme } from "../../lib/theme";

const pt = (lon: number, lat: number, properties: Record<string, unknown> = {}): GeoJSON.Feature => ({
  type: "Feature",
  geometry: { type: "Point", coordinates: [lon, lat] },
  properties,
});

export function CountMap({
  homes,
  visits,
  selected,
  onPick,
  me,
  close,
}: {
  homes?: [number, number][];
  visits: VisitHome[];
  selected?: string | null;
  onPick?: (id: string) => void;
  me?: { lon: number; lat: number } | null;
  /** zoomed to a few homes (a crew's stop), numbered */
  close?: boolean;
}) {
  const { effective } = useTheme();
  const { containerRef, mapRef, ready, styleEpoch, drawn, failed } = useMapLibre({ center: [-79.4, 35.4], zoom: 6 });
  const box = useMemo(() => {
    const p = homes?.length ? homes : visits.map((v): [number, number] => [v.lon, v.lat]);
    if (!p.length) return null;
    const b = [180, 90, -180, -90];
    for (const [x, y] of p) {
      b[0] = Math.min(b[0], x);
      b[1] = Math.min(b[1], y);
      b[2] = Math.max(b[2], x);
      b[3] = Math.max(b[3], y);
    }
    return b.map((v) => Number(v.toFixed(5))).join(",");
  }, [homes, visits]);

  useEffect(() => {
    if (!ready || !box) return;
    const [w, s, e, n] = box.split(",").map(Number);
    // the right side stays clear of the zoom buttons
    mapRef.current?.fitBounds([[w, s], [e, n]], { padding: { top: 40, bottom: 40, left: 40, right: 72 }, maxZoom: close ? 17.5 : 18, duration: 0 });
  }, [ready, mapRef, box, close]);

  useEffect(() => {
    const m = mapRef.current;
    if (!ready || !m) return;
    const data: Record<string, GeoJSON.Feature[]> = {
      "count-list": (homes ?? []).map(([x, y]) => pt(x, y)),
      "count-visits": visits.map((v, i) =>
        pt(v.lon, v.lat, { id: v.id, n: String(i + 1), fill: outcomeHex(v.outcome) ?? "", done: !!v.outcome, sel: v.id === selected }),
      ),
      "count-me": me ? [pt(me.lon, me.lat)] : [],
    };
    const ink = effective === "dark" ? "#f5f3ee" : "#0f0f0e";
    const paper = effective === "dark" ? "#0a0a0a" : "#ffffff";
    const draw = () => {
      // up close, the roofs from above help a crew find the right door
      if (close && !m.getSource("count-aerial")) {
        m.addSource("count-aerial", { type: "raster", tiles: [GROUND_TILES], tileSize: 256, maxzoom: 16, attribution: "USGS" });
        m.addLayer({ id: "count-aerial", type: "raster", source: "count-aerial" }, m.getStyle().layers.find((l) => l.type === "symbol")?.id);
      }
      for (const [id, features] of Object.entries(data)) {
        const fc: GeoJSON.FeatureCollection = { type: "FeatureCollection", features };
        const src = m.getSource(id) as GeoJSONSource | undefined;
        if (src) src.setData(fc);
        else m.addSource(id, { type: "geojson", data: fc });
      }
      if (!m.getLayer("count-list"))
        m.addLayer({
          id: "count-list",
          type: "circle",
          source: "count-list",
          paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, 1.2, 16, 3], "circle-color": ink, "circle-opacity": 0.28 },
        });
      if (!m.getLayer("count-visits"))
        m.addLayer({
          id: "count-visits",
          type: "circle",
          source: "count-visits",
          paint: {
            "circle-radius": close ? 13 : ["interpolate", ["linear"], ["zoom"], 11, 3.2, 16, 7],
            // a visited home nobody could rate is a filled grey ring
            "circle-color": ["case", ["!=", ["get", "fill"], ""], ["to-color", ["get", "fill"], "#777777"], ["get", "done"], "#777777", paper],
            "circle-stroke-color": ink,
            "circle-stroke-width": ["case", ["get", "sel"], 3.5, 1.5],
          },
        });
      if (close && !m.getLayer("count-n"))
        m.addLayer({
          id: "count-n",
          type: "symbol",
          source: "count-visits",
          layout: {
            "text-field": ["get", "n"],
            "text-size": 13,
            "text-font": ["Montserrat Medium", "Open Sans Bold", "Noto Sans Regular"],
            "text-allow-overlap": true,
          },
          paint: { "text-color": ["case", ["get", "done"], "#000000", ink] },
        });
      if (!m.getLayer("count-me"))
        m.addLayer({
          id: "count-me",
          type: "circle",
          source: "count-me",
          paint: { "circle-radius": 7, "circle-color": "#2563eb", "circle-stroke-color": "#ffffff", "circle-stroke-width": 2.5 },
        });
    };
    try {
      draw();
    } catch {
      m.once("idle", draw); // the base map is being swapped
    }
  }, [ready, mapRef, styleEpoch, homes, visits, selected, me, close, effective]);

  useEffect(() => {
    const m = mapRef.current;
    if (!ready || !m || !onPick) return;
    const hit = (e: MapMouseEvent) => {
      const d = 8;
      const f = m.queryRenderedFeatures([[e.point.x - d, e.point.y - d], [e.point.x + d, e.point.y + d]], { layers: ["count-visits"] })[0];
      if (f) onPick(String(f.properties.id));
    };
    m.on("click", hit);
    return () => {
      m.off("click", hit);
    };
  }, [ready, mapRef, onPick]);

  return (
    <div className="absolute inset-0">
      <div ref={containerRef} className="h-full w-full" />
      {(failed || !drawn) && (
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-sm text-ink-dim">
          {failed ? "This browser cannot draw the map." : "Loading map…"}
        </div>
      )}
    </div>
  );
}
