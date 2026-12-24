/* The opening screen: a live map of North Carolina with one panel beside it.
 * The search and the address decide what the panel shows: what is happening
 * now, a past disaster (#/disaster/4827), a county (#/in/37021) or a place
 * (#/at/35.6,-82.3/Name). */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { MapboxOverlay } from "@deck.gl/mapbox";
import { ScatterplotLayer, GeoJsonLayer, IconLayer, TextLayer } from "@deck.gl/layers";
import type { Layer, PickingInfo } from "@deck.gl/core";
import { useMapLibre, type IControl } from "../lib/useMapLibre";
import { API_URL } from "../lib/catalog";
import { prefersReducedMotion } from "../lib/motion";
import { useSettings } from "../lib/settings";
import { liveRadarFrames, RADAR_ATTRIBUTION } from "../lib/radar";
import { useOffline, isOffline, offlineReason } from "../lib/offline";
import {
  GIBS_LAYERS,
  gibsLayer,
  gibsTiles,
  goesFrames,
  latestTime,
  shiftTime,
  timeLabel,
  type GibsKey,
  type GibsLayer,
  type GoesFrame,
} from "../lib/gibs";
import type { Map as MLMap, RasterTileSource } from "maplibre-gl";
import LayerToggles, { type LayerRow } from "../components/map/LayerToggles";
import { MapLoading } from "../components/map/MapLoading";
import RadarControl from "../components/map/RadarControl";
import FeatureCallout from "../components/map/FeatureCallout";
import KeyForm from "../components/ui/KeyForm";
import { DisasterPanel, NowPanel, PlacePanel, type Live, type PanelActions, type PlaceView } from "../components/home/Panels";
import { areaTitle, centerOf } from "../lib/areas";
import { loadAreasShared, loadCounties, loadDisaster, loadDisasters, loadNews, loadStormReports, type CountyShapes, type Disaster, type DisasterDetail, type Spot, type StormReports } from "../lib/find";
import { bboxOf, centroidOf, contains } from "../lib/geo";
import { useJobs } from "../lib/jobs";
import { HAZARD_DOT, startAssess, type Suggestions } from "../lib/suggest";
import { useTheme } from "../lib/theme";
import type { OpsAreaSummary } from "../lib/ops";
import { Button, Icon } from "../components/ui/kit";
import {
  ncClimate,
  ncFloodForecasts,
  ncAlerts,
  ncStormTracks,
  ncCameras,
  ncClosures,
  ncFiman,
  ncPower,
  ncShelters,
  ncStreamflow,
  ncFires,
  ncEro,
  ncTfr,
  ncAircraft,
  cameraStillUrl,
  type AircraftFC,
  NC_CENTER,
  NC_BBOX,
  NC_SEV_COLOR,
  NC_SEV_LABEL,
  type NCResult,
  type NCPointFC,
  type NCGeomFC,
  floodRank,
} from "../lib/nc";

type LayerId =
  | "climate"
  | "gauge"
  | "fiman"
  | "flow"
  | "alert"
  | "storm"
  | "fire"
  | "camera"
  | "closure"
  | "power"
  | "shelter"
  | "ero"
  | "tfr"
  | "aircraft";

const LAYER_META: Record<LayerId, { label: string; note: string }> = {
  climate: { label: "Current conditions", note: "ECONet + RAWS (CLOUDS API)" },
  gauge: {
    label: "River flood forecast",
    note: "NOAA NWPS / National Water Model",
  },
  fiman: {
    label: "NC flood gauges",
    note: "NC Emergency Management FIMAN",
  },
  flow: { label: "Streamflow", note: "USGS NWIS instantaneous values" },
  alert: { label: "Official alerts", note: "NWS watches & warnings" },
  storm: { label: "Active storm", note: "NHC cone & track" },
  fire: { label: "Active fire", note: "NASA FIRMS VIIRS" },
  camera: { label: "DOT cameras", note: "NCDOT DriveNC" },
  closure: { label: "Road closures", note: "NCDOT DriveNC" },
  power: { label: "Power outages", note: "Duke Energy, by county" },
  shelter: { label: "Open shelters", note: "FEMA ESF6 / American Red Cross" },
  ero: { label: "Excessive rain outlook", note: "NOAA Weather Prediction Center" },
  tfr: { label: "Flight restrictions", note: "FAA temporary flight restrictions" },
  aircraft: { label: "Aircraft", note: "adsb.lol (ODbL), near the map centre" },
};
const LAYER_ORDER: LayerId[] = [
  "gauge",
  "fiman",
  "flow",
  "alert",
  "ero",
  "power",
  "shelter",
  "climate",
  "fire",
  "storm",
  "tfr",
  "aircraft",
  "closure",
  "camera",
];

// what a calm day needs: warnings, water that is high, an active storm, open
// shelters. The rest is one tap away under Layers.
const DEFAULT_ON: Record<LayerId, boolean> = {
  alert: true,
  gauge: true,
  fiman: true,
  storm: true,
  shelter: true,
  power: false,
  climate: false,
  flow: false,
  fire: false,
  ero: false,
  tfr: false,
  aircraft: false,
  closure: false,
  camera: false,
};
type Res = NCResult<NCPointFC | NCGeomFC>;
const FETCH: Partial<Record<LayerId, () => Promise<Res>>> = {
  gauge: ncFloodForecasts,
  fiman: ncFiman,
  flow: ncStreamflow,
  alert: ncAlerts,
  ero: ncEro,
  power: ncPower,
  shelter: ncShelters,
  climate: ncClimate,
  fire: ncFires,
  storm: ncStormTracks,
  tfr: ncTfr,
  closure: ncClosures,
  camera: ncCameras,
};
/** what the panel reads, whether or not the layer is drawn */
const NOW_NEEDS: LayerId[] = ["alert", "gauge", "fiman", "power", "shelter", "storm"];
const PLACE_NEEDS: LayerId[] = ["alert", "gauge", "fiman", "closure", "camera"];
/** gauges at normal levels are drawn only from this zoom in */
const DETAIL_ZOOM = 8.6;
const LAYERS_KEY = "ncr:map-layers";

export type HomeView =
  | { kind: "now" }
  | { kind: "disaster"; id: number }
  | { kind: "county"; fips: string }
  | { kind: "at"; lon: number; lat: number; name: string };
type Box = [number, number, number, number];

// cameras + closures sit off the flood-severity ramp, so the
// legend names them individually
const CAMERA_RGB: [number, number, number] = [139, 148, 163];
const CLOSURE_RGB: [number, number, number] = [232, 137, 74];
const SHELTER_RGB: [number, number, number] = [62, 168, 140];
// airspace and aircraft are not hazards either: their own hues
const TFR_RGB: [number, number, number] = [150, 128, 220];
const AIRCRAFT_RGB: [number, number, number] = [196, 206, 220];
const HELI_RGB: [number, number, number] = [92, 190, 230];
const rgb = (c: readonly number[]) => `rgb(${c.slice(0, 3).join(",")})`;
/** layers with one fixed mark carry it on their row; the rest use the flood colours */
const SWATCH: Partial<Record<LayerId, string>> = {
  closure: rgb(CLOSURE_RGB),
  camera: rgb(CAMERA_RGB),
  shelter: rgb(SHELTER_RGB),
  tfr: rgb(TFR_RGB),
  aircraft: rgb(AIRCRAFT_RGB),
};

// aircraft glyphs, nose up, drawn white and tinted by deck.gl (mask)
const svgIcon = (body: string) =>
  `data:image/svg+xml;charset=utf-8,${encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">${body}</svg>`,
  )}`;
const PLANE_ICON = {
  url: svgIcon(
    '<path fill="#fff" d="M24 3c1.7 0 2.6 1.6 2.6 3.6v11.2l15.4 9.1v4.2l-15.4-4.6v9.3l4.6 3.4V43L24 41l-7.2 2v-3.8l4.6-3.4v-9.3L6 31.1v-4.2l15.4-9.1V6.6C21.4 4.6 22.3 3 24 3z"/>',
  ),
  width: 48,
  height: 48,
  mask: true,
};
const HELI_ICON = {
  url: svgIcon(
    '<g fill="#fff"><rect x="21" y="2" width="6" height="44" rx="3" transform="rotate(45 24 24)"/><rect x="21" y="2" width="6" height="44" rx="3" transform="rotate(-45 24 24)"/><circle cx="24" cy="24" r="8"/></g>',
  ),
  width: 48,
  height: 48,
  mask: true,
};
/** search radius for the aircraft layer, from the map zoom */
const aircraftNm = (zoom: number) => (zoom >= 10 ? 15 : zoom >= 9 ? 25 : zoom >= 8 ? 40 : 60);

const sevRGB = (s: number): [number, number, number] =>
  NC_SEV_COLOR[Math.max(-1, Math.min(3, s))];
const sevCSS = (s: number) => `rgb(${sevRGB(s).join(",")})`;

// --- NASA GIBS imagery ----------------------------------------------------- //
// bottom to top: imagery that covers the basemap first, data overlays above,
// all under the radar loop and the basemap labels
const GIBS_STACK: GibsKey[] = ["viirs", "rtc_s1", "goes", "smap", "imerg", "dswx_hls", "dswx_s1"];
const GIBS_OFF: Record<GibsKey, boolean> = {
  goes: false,
  viirs: false,
  imerg: false,
  smap: false,
  dswx_hls: false,
  dswx_s1: false,
  rtc_s1: false,
};
const gibsSourceId = (k: GibsKey) => `nc-gibs-${k}`;
const goesId = (i: number) => `nc-gibs-goes-${i}`;
// a hidden loop frame keeps a sliver of opacity: a fully transparent raster
// layer lets MapLibre drop its tiles, and the loop would refetch every pass
const GOES_HIDDEN = 0.003;

/** where a GIBS layer goes in the layer stack: under the next GIBS layer up,
 * else under the radar loop, else under the first basemap label */
function gibsBeforeId(map: MLMap, key: GibsKey): string | undefined {
  const layers = map.getStyle()?.layers ?? [];
  for (const k of GIBS_STACK.slice(GIBS_STACK.indexOf(key) + 1)) {
    const hit = layers.find((l) => l.id === gibsSourceId(k) || l.id.startsWith(`${gibsSourceId(k)}-`));
    if (hit) return hit.id;
  }
  if (map.getLayer("nc-radar-0")) return "nc-radar-0";
  return layers.find((l) => l.type === "symbol")?.id;
}

const utcHHMM = (ms: number) => new Date(ms).toISOString().slice(11, 16);
const agoLabel = (ms: number) => {
  const m = Math.max(0, Math.round((Date.now() - ms) / 60_000));
  if (m < 60) return `${m} min ago`;
  const h = Math.floor(m / 60);
  return `${h} h ${m % 60} min ago`;
};

export default function Home({
  view,
  spot,
  onSpotUsed,
  offline,
}: {
  view: HomeView;
  /** something the search found that is on the map but has no page */
  spot: Spot | null;
  onSpotUsed: () => void;
  offline: boolean;
}) {
  // start already framed on NC (shifted east to clear the left panel); the
  // fitBounds effect refines it once the container is measured
  const { containerRef, mapRef, ready, styleEpoch, drawn, failed } = useMapLibre({
    center: [-78.7, 35.4],
    zoom: 6.7,
  });
  const overlayRef = useRef<MapboxOverlay | null>(null);
  const reduced = prefersReducedMotion();
  const { settings, set } = useSettings();

  const [res, setRes] = useState<Partial<Record<LayerId, Res>>>({});
  const [planes, setPlanes] = useState<AircraftFC | null>(null);
  const [planesAt, setPlanesAt] = useState<{ lon: number; lat: number; nm: number } | null>(null);
  const [selected, setSelected] = useState<Spot | null>(null);
  const [camBust, setCamBust] = useState(0);
  const [layersOpen, setLayersOpen] = useState(false);
  const { effective } = useTheme();
  const dark = effective === "dark";

  // --- what the panel is about -------------------------------------------- //
  const [areas, setAreas] = useState<OpsAreaSummary[] | null>(null);
  const [areasErr, setAreasErr] = useState<string | null>(null);
  const [sug, setSug] = useState<Suggestions | null>(null);
  const [disasters, setDisasters] = useState<Disaster[] | null>(null);
  const [shapes, setShapes] = useState<CountyShapes | null>(null);
  const [dis, setDis] = useState<{ id: number; d?: DisasterDetail; err?: string; reports?: StormReports | "none" } | null>(null);
  const { done } = useJobs();
  useEffect(() => {
    let live = true;
    loadAreasShared(!!done)
      .then((a) => live && (setAreas(a), setAreasErr(null)))
      .catch((e: Error) => live && setAreasErr(e.message));
    return () => {
      live = false;
    };
  }, [done]);
  useEffect(() => {
    void loadCounties().then(setShapes, () => {});
  }, []);
  useEffect(() => {
    if (offline) return;
    let live = true;
    let soon = 0;
    const pull = () =>
      loadNews().then(
        (x) => {
          if (!live) return;
          setSug(x);
          // the first fetch on a cold server is still running: ask again soon
          if (!x.generated_utc) soon = window.setTimeout(() => void loadNews(true).then((y) => live && setSug(y), () => {}), 9000);
        },
        () => {},
      );
    void pull();
    const t = window.setInterval(pull, 10 * 60_000);
    return () => {
      live = false;
      window.clearTimeout(soon);
      window.clearInterval(t);
    };
  }, [offline]);
  const isPlace = view.kind === "county" || view.kind === "at";
  useEffect(() => {
    if (isPlace) void loadDisasters().then(setDisasters, () => {});
  }, [isPlace]);
  const disId = view.kind === "disaster" ? view.id : null;
  useEffect(() => {
    if (disId == null) return;
    let live = true;
    const put = (x: Partial<NonNullable<typeof dis>>) => live && setDis((c) => ({ ...(c?.id === disId ? c : { id: disId }), ...x }));
    loadDisaster(disId).then(
      (d) => put({ d }),
      (e: Error) => put({ err: e.message === "404" ? "There is no federal disaster with that number." : "The disaster records are not answering." }),
    );
    if (!offline) loadStormReports(disId).then((r) => put({ reports: r }), () => put({ reports: "none" }));
    return () => {
      live = false;
    };
  }, [disId, offline]);
  const disaster = dis?.id === disId ? dis : null;
  const place = useMemo<PlaceView | null>(() => {
    if (view.kind !== "county" && view.kind !== "at") return null;
    const point: [number, number] | null = view.kind === "at" ? [view.lon, view.lat] : null;
    const f = shapes?.features.find((x) => (point ? contains(x.geometry, point) : x.properties.fips === (view as { fips: string }).fips));
    const county = f ? { fips: f.properties.fips, name: f.properties.name, geom: f.geometry } : null;
    const name = view.kind === "at" ? view.name || `${view.lat.toFixed(4)}, ${view.lon.toFixed(4)}` : county ? `${county.name} County` : "";
    return { county, point, name };
  }, [view, shapes]);

  const [on, setOn] = useState<Record<LayerId, boolean>>(() => {
    try {
      const s = JSON.parse(localStorage.getItem(LAYERS_KEY) || "");
      return { ...DEFAULT_ON, ...s };
    } catch {
      return DEFAULT_ON;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(LAYERS_KEY, JSON.stringify(on));
    } catch {
      /* private window */
    }
  }, [on]);

  // --- live NEXRAD radar loop (F1a) --------------------------------------- //
  // 12 five-minute frames covering the last hour; computed once per mount so
  // the frame timestamps stay stable while you watch the loop.
  const radarFrames = useMemo(() => liveRadarFrames(), []);
  const [radarOn, setRadarOn] = useState<boolean>(() => {
    try {
      return localStorage.getItem("terratriage:nc-radar") === "1";
    } catch {
      return false;
    }
  });
  const [radarIdx, setRadarIdx] = useState(radarFrames.length - 1); // start on "now"
  const [radarPlaying, setRadarPlaying] = useState(!reduced);
  useEffect(() => {
    try {
      localStorage.setItem("terratriage:nc-radar", radarOn ? "1" : "0");
    } catch {
      /* private window */
    }
  }, [radarOn]);
  // advance the loop while playing and the tab is visible
  useEffect(() => {
    if (!radarOn || !radarPlaying || reduced) return;
    const t = window.setInterval(
      () => setRadarIdx((i) => (i + 1) % radarFrames.length),
      600,
    );
    return () => window.clearInterval(t);
  }, [radarOn, radarPlaying, reduced, radarFrames.length]);
  useEffect(() => {
    const onVis = () => {
      if (document.hidden) setRadarPlaying(false);
    };
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  }, []);
  // add / remove the raster layers (one per frame, so a warm loop never refetches).
  // every map touch is wrapped: the style can be mid-swap or the map torn down
  // between a nav and this effect's cleanup.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    const ids = radarFrames.map((_, i) => `nc-radar-${i}`);
    const safe = (fn: () => void) => {
      try {
        if (mapRef.current && map.getStyle()) fn();
      } catch {
        /* map style not ready / torn down */
      }
    };
    const teardown = () =>
      safe(() => {
        for (const id of ids) {
          if (map.getLayer(id)) map.removeLayer(id);
          if (map.getSource(id)) map.removeSource(id);
        }
      });
    if (!radarOn) {
      teardown();
      return;
    }
    safe(() => {
      // sit the radar under the basemap's labels so names stay legible
      const firstSymbol = map
        .getStyle()
        ?.layers?.find((l) => l.type === "symbol")?.id;
      radarFrames.forEach((fr, i) => {
        const id = `nc-radar-${i}`;
        if (map.getSource(id)) return;
        map.addSource(id, {
          type: "raster",
          tiles: [fr.tileUrl],
          tileSize: 256,
          attribution: RADAR_ATTRIBUTION,
        });
        map.addLayer(
          {
            id,
            type: "raster",
            source: id,
            paint: {
              "raster-opacity": i === radarIdx ? 0.5 : 0,
              "raster-fade-duration": 120,
            },
          },
          firstSymbol,
        );
      });
    });
    return teardown;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, mapRef, radarOn, radarFrames, styleEpoch]);
  // cross-fade to the active frame
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !radarOn) return;
    try {
      if (!map.getStyle()) return;
      radarFrames.forEach((_, i) => {
        const id = `nc-radar-${i}`;
        if (map.getLayer(id))
          map.setPaintProperty(id, "raster-opacity", i === radarIdx ? 0.5 : 0);
      });
    } catch {
      /* style mid-swap */
    }
  }, [radarIdx, radarOn, ready, mapRef, radarFrames]);

  // --- NASA GIBS imagery ------------------------------------------------- //
  // remote tiles only once the server says it is online (undefined = not
  // known yet, so nothing is requested until then)
  const off = useOffline();
  const gibsOnline = off !== undefined && !isOffline(off);
  const [gibsOn, setGibsOn] = useState<Record<GibsKey, boolean>>(() => {
    try {
      const s = JSON.parse(localStorage.getItem("terratriage:nc-gibs") || "");
      return { ...GIBS_OFF, ...s };
    } catch {
      return GIBS_OFF;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem("terratriage:nc-gibs", JSON.stringify(gibsOn));
    } catch {
      /* private window */
    }
  }, [gibsOn]);
  // newest time per layer from GIBS (null = could not ask; tiles then use
  // GIBS's own default), and the time the user stepped to, if any
  const [gibsLatest, setGibsLatest] = useState<Partial<Record<GibsKey, string | null>>>({});
  const [gibsPick, setGibsPick] = useState<Partial<Record<GibsKey, string>>>({});
  const gibsWhen = (k: GibsKey) => gibsPick[k] ?? gibsLatest[k] ?? null;
  useEffect(() => {
    if (!gibsOnline) return;
    let live = true;
    for (const l of GIBS_LAYERS) {
      if (l.key === "goes" || !gibsOn[l.key] || l.key in gibsLatest) continue;
      void latestTime(l).then((t) => live && setGibsLatest((s) => ({ ...s, [l.key]: t })));
    }
    return () => {
      live = false;
    };
  }, [gibsOn, gibsOnline, gibsLatest]);

  // the still layers: one raster source each, retargeted when the date changes
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    try {
      if (!map.getStyle()) return;
      for (const l of GIBS_LAYERS) {
        if (l.key === "goes") continue;
        const id = gibsSourceId(l.key);
        const want = gibsOnline && gibsOn[l.key] && l.key in gibsLatest;
        if (!want) {
          if (map.getLayer(id)) map.removeLayer(id);
          if (map.getSource(id)) map.removeSource(id);
          continue;
        }
        const tiles = gibsTiles(l, gibsPick[l.key] ?? gibsLatest[l.key] ?? null);
        const src = map.getSource(id) as RasterTileSource | undefined;
        if (src) {
          if (src.tiles?.[0] !== tiles) src.setTiles([tiles]);
          continue;
        }
        map.addSource(id, {
          type: "raster",
          tiles: [tiles],
          tileSize: 256,
          maxzoom: l.maxzoom,
          attribution: l.credit,
        });
        map.addLayer(
          {
            id,
            type: "raster",
            source: id,
            ...(l.minzoom ? { minzoom: l.minzoom } : {}),
            paint: { "raster-opacity": l.opacity, "raster-fade-duration": 150 },
          },
          gibsBeforeId(map, l.key),
        );
      }
    } catch {
      /* style mid-swap / torn down */
    }
  }, [ready, mapRef, styleEpoch, gibsOn, gibsOnline, gibsLatest, gibsPick]);

  // GOES-East GeoColor loop: frames from GIBS's own time list, newest last
  const goesOn = gibsOn.goes && gibsOnline;
  const [goes, setGoes] = useState<{ frames: GoesFrame[]; error?: string } | null>(null);
  const [goesIdx, setGoesIdx] = useState(0);
  const [goesReady, setGoesReady] = useState<number[]>([]); // frame indexes with tiles in
  const [goesShown, setGoesShown] = useState(-1);
  const [goesPlaying, setGoesPlaying] = useState(!reduced);
  useEffect(() => {
    if (!goesOn) {
      setGoes(null);
      return;
    }
    const ctl = new AbortController();
    goesFrames(Date.now(), ctl.signal)
      .then((frames) => {
        setGoes(frames.length ? { frames } : { frames, error: "GIBS lists no recent GOES-East images." });
        setGoesIdx(Math.max(0, frames.length - 1));
      })
      .catch((e: unknown) => {
        if (!ctl.signal.aborted)
          setGoes({ frames: [], error: `GOES-East images are unavailable: ${e instanceof Error ? e.message : e}` });
      });
    return () => ctl.abort();
  }, [goesOn]);
  // add one layer per frame, then load them newest first so the loop is usable
  // while it fills (the Canary approach)
  useEffect(() => {
    const map = mapRef.current;
    const frames = goes?.frames ?? [];
    if (!ready || !map || !goesOn || !frames.length) return;
    let live = true;
    const ids = frames.map((_, i) => goesId(i));
    const safe = (fn: () => void) => {
      try {
        if (mapRef.current && map.getStyle()) fn();
      } catch {
        /* style mid-swap / torn down */
      }
    };
    const l = gibsLayer("goes");
    safe(() => {
      const before = gibsBeforeId(map, "goes");
      frames.forEach((f, i) => {
        if (map.getSource(ids[i])) return;
        map.addSource(ids[i], {
          type: "raster",
          tiles: [gibsTiles(l, f.time)],
          tileSize: 256,
          maxzoom: l.maxzoom,
          // identical on every frame so MapLibre shows the credit once
          attribution: l.credit,
        });
        map.addLayer(
          {
            id: ids[i],
            type: "raster",
            source: ids[i],
            layout: { visibility: "none" },
            paint: {
              "raster-opacity": GOES_HIDDEN,
              "raster-opacity-transition": { duration: 0 },
              "raster-fade-duration": 0,
            },
          },
          before,
        );
      });
    });
    setGoesReady([]);
    setGoesShown(-1);
    void (async () => {
      for (let i = frames.length - 1; i >= 0; i--) {
        if (!live) return;
        safe(() => map.setLayoutProperty(ids[i], "visibility", "visible"));
        const started = performance.now();
        const loaded = () => {
          try {
            return !map.getSource(ids[i]) || map.isSourceLoaded(ids[i]);
          } catch {
            return true; // torn down: stop waiting
          }
        };
        while (live && performance.now() - started < 20_000 && !loaded()) {
          await new Promise((r) => setTimeout(r, 250));
        }
        if (!live) return;
        setGoesReady((s) => [...s, i]);
      }
    })();
    return () => {
      live = false;
      safe(() => {
        for (const id of ids) {
          if (map.getLayer(id)) map.removeLayer(id);
          if (map.getSource(id)) map.removeSource(id);
        }
      });
    };
  }, [ready, mapRef, styleEpoch, goesOn, goes]);
  // show the loaded frame nearest the one asked for
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !goesReady.length) return;
    const pick = goesReady.reduce((a, b) => (Math.abs(b - goesIdx) < Math.abs(a - goesIdx) ? b : a));
    try {
      if (!map.getStyle()) return;
      for (const i of goesReady) {
        if (map.getLayer(goesId(i)))
          map.setPaintProperty(goesId(i), "raster-opacity", i === pick ? gibsLayer("goes").opacity : GOES_HIDDEN);
      }
    } catch {
      /* style mid-swap */
    }
    setGoesShown(pick);
  }, [ready, mapRef, goesIdx, goesReady]);
  // play: step through the loaded frames; never starts by itself under
  // reduced motion, and pauses when the tab is hidden
  useEffect(() => {
    if (!goesOn || !goesPlaying || goesReady.length < 2) return;
    const order = [...goesReady].sort((a, b) => a - b);
    const t = window.setInterval(() => {
      setGoesIdx((i) => order.find((k) => k > i) ?? order[0]);
    }, 700);
    return () => window.clearInterval(t);
  }, [goesOn, goesPlaying, goesReady]);
  useEffect(() => {
    const onVis = () => {
      if (document.hidden) setGoesPlaying(false);
    };
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  }, []);

  // --- the camera ---------------------------------------------------------- //
  const fitBox = useCallback(
    (b: Box, animate: boolean, maxZoom = 11) => {
      const map = mapRef.current;
      if (!map) return;
      const w = map.getContainer().clientWidth;
      const pad = w < 640 ? 20 : 56;
      map.fitBounds(b, { padding: { top: pad, bottom: pad, left: pad, right: pad }, maxZoom, duration: animate && !reduced ? 700 : 0 });
    },
    [mapRef, reduced],
  );
  const flyTo = useCallback(
    (coord: [number, number], zoom = 9) => {
      const map = mapRef.current;
      // on a phone the callout covers the lower half: keep the spot above it
      const up = map && map.getContainer().clientWidth < 640 ? -0.32 * map.getContainer().clientHeight : 0;
      map?.flyTo({ center: coord, zoom, offset: [0, up], duration: reduced ? 0 : 1100, essential: true });
    },
    [mapRef, reduced],
  );
  const drawnRef = useRef(false);
  useEffect(() => {
    drawnRef.current = drawn;
  }, [drawn]);
  // the box this view is about; null until its data is here
  const target = useMemo<{ key: string; box: Box; max: number } | null>(() => {
    if (view.kind === "now") return { key: "now", box: NC_BBOX, max: 11 };
    if (view.kind === "at") {
      const r = 0.045;
      return { key: `${view.lon},${view.lat}`, box: [view.lon - r, view.lat - r, view.lon + r, view.lat + r], max: 13 };
    }
    if (view.kind === "county") {
      const b = place?.county && bboxOf([place.county.geom]);
      return b ? { key: view.fips, box: b, max: 11 } : null;
    }
    if (!disaster?.d || !shapes) return null;
    const want = new Set(disaster.d.fips);
    const geoms: GeoJSON.Geometry[] = shapes.features.filter((f) => want.has(f.properties.fips)).map((f) => f.geometry);
    if (!geoms.length && disaster.reports && disaster.reports !== "none") geoms.push(...disaster.reports.features.map((f) => f.geometry));
    const b = bboxOf(geoms);
    return b ? { key: `d${view.id}`, box: b, max: 10 } : null;
  }, [view, place, disaster, shapes]);
  const framed = useRef("");
  // a search result that is a thing on the map, not a page. It goes before the
  // framing below, which would otherwise pull the map back to the whole state.
  const atSpot = useRef(false);
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !spot || view.kind !== "now") return;
    framed.current = "now";
    atSpot.current = true;
    map.resize();
    setSelected(spot);
    if (spot.camera) setCamBust(Date.now());
    flyTo(spot.coord, spot.zoom);
    onSpotUsed();
  }, [ready, mapRef, spot, view.kind, flyTo, onSpotUsed]);
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !target || framed.current === target.key) return;
    const first = !framed.current;
    framed.current = target.key;
    if (first) map.resize();
    fitBox(target.box, !first, target.max);
  }, [ready, mapRef, target, fitBox]);
  // the panel settles its width after the first paint: frame once more
  useEffect(() => {
    if (!ready) return;
    const t = window.setTimeout(() => {
      mapRef.current?.resize();
      if (target && framed.current === target.key && target.key === "now" && !atSpot.current) fitBox(target.box, false, target.max);
    }, 350);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready]);
  const viewKey = view.kind === "now" ? "now" : (target?.key ?? "");
  useEffect(() => {
    if (viewKey !== "now") setSelected(null);
  }, [viewKey]);
  const [close, setClose] = useState(false);
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    const f = () => setClose(map.getZoom() >= DETAIL_ZOOM);
    f();
    map.on("zoomend", f);
    return () => {
      try {
        map.off("zoomend", f);
      } catch {
        /* torn down */
      }
    };
  }, [ready, mapRef]);

  // --- live feeds: only what is drawn, listed in the panel, or offered in the
  // open layer list, and again every 5 minutes ------------------------------ //
  const wanted = offline
    ? ""
    : [
        ...new Set<LayerId>([
          ...LAYER_ORDER.filter((id) => on[id] || layersOpen),
          ...(view.kind === "now" ? NOW_NEEDS : isPlace ? PLACE_NEEDS : []),
        ]),
      ].join(",");
  useEffect(() => {
    let live = true;
    const pull = () => {
      for (const id of wanted.split(",") as LayerId[])
        void FETCH[id]?.().then((r) => live && setRes((c) => (c[id] === r ? c : { ...c, [id]: r })), () => {});
    };
    pull();
    const t = window.setInterval(pull, 5 * 60_000);
    return () => {
      live = false;
      window.clearInterval(t);
    };
  }, [wanted, settings.cloudsKey, settings.firmsKey]);

  // aircraft: only while the layer is on and the tab is visible, every 15 s,
  // around the map centre (radius from the zoom); the server caches ~12 s
  useEffect(() => {
    const map = mapRef.current;
    if (!on.aircraft || !ready || !map || !API_URL) return;
    let alive = true;
    const pull = () => {
      if (document.hidden) return;
      const c = map.getCenter();
      const nm = aircraftNm(map.getZoom());
      ncAircraft(c.lng, c.lat, nm).then((d) => {
        if (!alive) return;
        setPlanes(d);
        setPlanesAt({ lon: c.lng, lat: c.lat, nm });
      });
    };
    pull();
    const t = window.setInterval(pull, 15_000);
    let moveT = 0;
    const onMove = () => {
      window.clearTimeout(moveT);
      moveT = window.setTimeout(pull, 600);
    };
    map.on("moveend", onMove);
    document.addEventListener("visibilitychange", pull);
    return () => {
      alive = false;
      window.clearInterval(t);
      window.clearTimeout(moveT);
      document.removeEventListener("visibilitychange", pull);
      try {
        map.off("moveend", onMove);
      } catch {
        /* torn down */
      }
    };
  }, [on.aircraft, ready, mapRef]);
  const aircraft = useMemo<NCResult<NCPointFC> | null>(() => {
    const now = Date.now();
    if (!API_URL)
      return {
        data: { type: "FeatureCollection", features: [] },
        stale: false,
        disabled: true,
        reason: "Needs the NC Recon server: it relays adsb.lol.",
        source: "adsb.lol · unavailable",
        fetchedAt: now,
      };
    if (!on.aircraft)
      return {
        data: { type: "FeatureCollection", features: [] },
        stale: false,
        source: "adsb.lol · off",
        fetchedAt: now,
      };
    if (!planes) return null;
    const h = planes.helicopters ?? 0;
    return {
      data: planes,
      stale: false,
      source: `adsb.lol · within ${planesAt?.nm ?? planes.radius_nm ?? ""} nm of the map centre`,
      fetchedAt: now,
      headline: `${planes.features.length} aircraft${h ? `, ${h} helicopter${h > 1 ? "s" : ""}` : ""}`,
    };
  }, [planes, planesAt, on.aircraft]);

  const results = useMemo<Partial<Record<LayerId, Res | null>>>(() => ({ ...res, aircraft }), [res, aircraft]);

  const pointLayers = useMemo(() => {
    const out: Layer[] = [];
    // a past disaster is looked at on its own, without today's weather over it
    const showLive = view.kind !== "disaster";
    type GF = NCGeomFC["features"][number];
    type PF = NCPointFC["features"][number];

    // polygon-ish layers first (alerts, storm cone) so points sit on top
    const marked = new Set(
      view.kind === "disaster" ? disaster?.d?.fips : place?.county ? [place.county.fips] : [],
    );
    // every county, faintly: the state's shape under everything else, and the
    // whole map when there is no network for the background
    if (shapes)
      out.push(
        new GeoJsonLayer({
          id: "home-state",
          data: shapes,
          stroked: true,
          filled: false,
          getLineColor: dark ? [235, 233, 228, offline ? 110 : 40] : [40, 38, 34, offline ? 130 : 48],
          lineWidthUnits: "pixels",
          getLineWidth: 0.7,
          pickable: false,
        }),
      );
    if (shapes && marked.size)
      out.push(
        new GeoJsonLayer({
          id: "home-counties",
          data: shapes.features.filter((f) => marked.has(f.properties.fips)),
          stroked: true,
          filled: view.kind === "disaster",
          getFillColor: dark ? [255, 255, 255, 16] : [20, 20, 18, 14],
          getLineColor: dark ? [235, 233, 228, 120] : [40, 38, 34, 130],
          lineWidthUnits: "pixels",
          getLineWidth: view.kind === "disaster" ? 0.8 : 1.6,
          pickable: false,
        }),
      );
    for (const id of ["power", "ero", "tfr", "alert", "storm"] as const) {
      const res = results[id];
      if (!showLive || !on[id] || !res || res.disabled) continue;
      const isStorm = id === "storm";
      const isPower = id === "power";
      const isTfr = id === "tfr";
      // days 2 and 3 of the rain outlook are outlines only, day 1 is filled
      const outlineOnly = (f: GF) => id === "ero" && (f.properties.day ?? 1) > 1;
      out.push(
        new GeoJsonLayer({
          id: `nc-${id}`,
          data: (res.data as NCGeomFC).features as GF[],
          pickable: true,
          stroked: true,
          filled: true,
          getFillColor: (f) => {
            if (isTfr) return [...TFR_RGB, 40];
            if (outlineOnly(f as GF)) return [0, 0, 0, 0];
            const [r, g, b] = sevRGB((f as GF).properties.severity);
            return [r, g, b, isStorm ? 55 : isPower ? 80 : 34];
          },
          getLineColor: (f) => {
            if (isTfr) return [...TFR_RGB, 230];
            const [r, g, b] = sevRGB((f as GF).properties.severity);
            return [r, g, b, outlineOnly(f as GF) ? 150 : 210];
          },
          lineWidthUnits: "pixels",
          getLineWidth: isStorm ? 2 : 1.25,
          pointRadiusUnits: "pixels",
          getPointRadius: isStorm ? 7 : 5,
          onClick: (info: PickingInfo) => {
            const f = info.object as GF | undefined;
            if (!f) return;
            const c = centroidOf(f.geometry);
            if (c) flyTo(c, 8);
            setSelected({
              title: f.properties.title,
              detail: f.properties.detail,
              source: LAYER_META[id].note,
              coord: c ?? NC_CENTER,
              zoom: 8,
              url: f.properties.url,
            });
          },
        }),
      );
    }

    // point layers. cameras + closures aren't on the hazard-severity // ramp, they get their own fixed marks so the ramp still means "flood risk".
    const FLOW_RGB: [number, number, number] = [90, 150, 200];
    for (const id of [
      "gauge",
      "fiman",
      "flow",
      "climate",
      "fire",
      "shelter",
      "closure",
      "camera",
    ] as const) {
      const res = results[id];
      if (!showLive || !on[id] || !res || res.disabled) continue;
      // statewide, only water that is high; every gauge once zoomed in
      const quiet = (id === "gauge" || id === "fiman") && !close;
      const isCam = id === "camera";
      const isClosure = id === "closure";
      const isFlow = id === "flow";
      const isShelter = id === "shelter";
      out.push(
        new ScatterplotLayer({
          id: `nc-${id}`,
          data: ((res.data as NCPointFC).features as PF[]).filter((f) => !quiet || floodRank(f.properties.category) >= 2),
          pickable: true,
          stroked: true,
          filled: !isCam,
          radiusUnits: "pixels",
          getPosition: (f) =>
            (f as PF).geometry.coordinates as [number, number],
          getRadius: (f) => {
            if (isCam) return 2.5;
            if (isClosure) return 3.5;
            if (isFlow) return 2.8;
            if (isShelter) return 5;
            const s = (f as PF).properties.severity;
            if (quiet) return 2.5 + floodRank((f as PF).properties.category);
            return s <= 0 ? 2.6 : 4 + s * 2;
          },
          getFillColor: (f) => {
            if (isCam) return [...CAMERA_RGB, 0];
            if (isClosure) return [...CLOSURE_RGB, 150];
            if (isFlow) return [...FLOW_RGB, 70];
            if (isShelter) return [...SHELTER_RGB, 190];
            const s = (f as PF).properties.severity;
            const [r, g, b] = sevRGB(s);
            return [r, g, b, s <= 0 ? 45 : 70 + s * 55];
          },
          getLineColor: (f) => {
            if (isCam) return [...CAMERA_RGB, 210];
            if (isClosure) return [...CLOSURE_RGB, 230];
            if (isFlow) return [...FLOW_RGB, 190];
            if (isShelter) return [255, 255, 255, 230];
            const s = (f as PF).properties.severity;
            const [r, g, b] = sevRGB(s);
            return [r, g, b, s <= 0 ? 120 : 230];
          },
          lineWidthUnits: "pixels",
          getLineWidth: 1,
          onClick: (info: PickingInfo) => {
            const f = info.object as PF | undefined;
            if (!f) return;
            const c = f.geometry.coordinates as [number, number];
            flyTo(c, id === "camera" || id === "closure" || id === "shelter" ? 11 : 10);
            setSelected({
              title: f.properties.title,
              detail:
                f.properties.detail ??
                [f.properties.value, f.properties.category]
                  .filter(Boolean)
                  .join(" · "),
              source: LAYER_META[id].note,
              coord: c,
              zoom: 10,
              url: f.properties.url,
              camera: id === "camera" ? f.properties.id : undefined,
            });
            if (id === "camera") setCamBust(Date.now());
          },
        }),
      );
    }
    // aircraft on top: heading-rotated glyphs, helicopters and emergencies stand out
    if (on.aircraft && aircraft && !aircraft.disabled && aircraft.data.features.length) {
      out.push(
        new IconLayer<PF>({
          id: "nc-aircraft",
          data: (aircraft.data as NCPointFC).features as PF[],
          pickable: true,
          sizeUnits: "pixels",
          getIcon: (f) => (f.properties.heli ? HELI_ICON : PLANE_ICON),
          getPosition: (f) => f.geometry.coordinates as [number, number],
          getSize: (f) => (f.properties.heli || f.properties.emergency ? 22 : 17),
          getAngle: (f) => (f.properties.heli ? 0 : -(f.properties.track ?? 0)),
          getColor: (f) =>
            f.properties.emergency
              ? [...sevRGB(3), 255]
              : f.properties.heli
                ? [...HELI_RGB, 255]
                : [...AIRCRAFT_RGB, 230],
          onClick: (info: PickingInfo) => {
            const f = info.object as PF | undefined;
            if (!f) return;
            setSelected({
              title: f.properties.title,
              detail: f.properties.detail,
              source: LAYER_META.aircraft.note,
              coord: f.geometry.coordinates as [number, number],
              zoom: 10,
            });
          },
        }),
      );
    }
    // storm reports: this month's, or the ones filed during a past disaster
    type RP = { lon: number; lat: number; hazard: string; name: string; spot: Spot };
    const reports: RP[] =
      view.kind === "disaster"
        ? disaster?.reports && disaster.reports !== "none"
          ? disaster.reports.features.map((f) => {
              const p = f.properties;
              const name = [p.place, p.county && `${p.county} County`].filter(Boolean).join(", ");
              const coord = f.geometry.coordinates as [number, number];
              return { lon: coord[0], lat: coord[1], hazard: p.hazard, name, spot: { title: name, detail: p.remark, source: `NWS storm report, ${p.date}`, coord, zoom: 9.5 } };
            })
          : []
        : [];
    if (reports.length)
      out.push(
        new ScatterplotLayer<RP>({
          id: "home-reports",
          data: reports,
          pickable: true,
          radiusUnits: "pixels",
          getPosition: (d) => [d.lon, d.lat],
          getRadius: 3.5,
          getFillColor: (d) => [...hexRgb(HAZARD_DOT[d.hazard] ?? HAZARD_DOT.other), 215],
          stroked: true,
          lineWidthUnits: "pixels",
          getLineWidth: 0.75,
          getLineColor: dark ? [10, 10, 10, 220] : [255, 255, 255, 230],
          onClick: (i: PickingInfo) => i.object && setSelected((i.object as RP).spot),
        }),
      );
    // assessed places: a ring, named once there is room for the names
    const spots = (areas ?? []).flatMap((a) => {
      const c = centerOf(a);
      if (view.kind === "disaster" && !(a.event?.declarations ?? []).some((x) => disaster?.d?.declarations.includes(x))) return [];
      return c ? [{ id: a.id, name: areaTitle(a.id, a.aoi.name), c }] : [];
    });
    type AP = (typeof spots)[number];
    const INK: [number, number, number] = dark ? [245, 243, 238] : [15, 15, 14];
    const PAPER: [number, number, number] = dark ? [19, 19, 18] : [251, 250, 247];
    out.push(
      new ScatterplotLayer<AP>({
        id: "home-areas",
        data: spots,
        pickable: true,
        radiusUnits: "pixels",
        getPosition: (d) => d.c,
        getRadius: 5,
        stroked: true,
        lineWidthUnits: "pixels",
        getLineWidth: 2,
        getFillColor: [...PAPER, 255],
        getLineColor: [...INK, 255],
        onClick: (i: PickingInfo) => {
          if (i.object) window.location.hash = `#/ops/${(i.object as AP).id}`;
        },
      }),
    );
    if (close)
      out.push(
        new TextLayer<AP>({
          id: "home-area-names",
          data: spots,
          getPosition: (d) => d.c,
          getText: (d) => d.name,
          getSize: 13,
          fontFamily: '"Public Sans Variable", system-ui, sans-serif',
          fontWeight: 600,
          fontSettings: { sdf: true },
          outlineWidth: 4,
          outlineColor: [...PAPER, 235],
          getColor: [...INK, 255],
          getTextAnchor: "start",
          getPixelOffset: [11, 0],
          characterSet: "auto",
        }),
      );
    // where the open callout points
    if (selected)
      out.push(
        new ScatterplotLayer<{ c: [number, number] }>({
          id: "home-selected",
          data: [{ c: selected.coord }],
          getPosition: (d) => d.c,
          radiusUnits: "pixels",
          getRadius: 13,
          filled: false,
          stroked: true,
          lineWidthUnits: "pixels",
          getLineWidth: 2.5,
          getLineColor: [...INK, 255],
        }),
      );
    if (place?.point)
      out.push(
        new ScatterplotLayer<{ c: [number, number] }>({
          id: "home-pin",
          data: [{ c: place.point }],
          getPosition: (d) => d.c,
          radiusUnits: "pixels",
          getRadius: 7,
          getFillColor: [222, 72, 18, 255],
          stroked: true,
          lineWidthUnits: "pixels",
          getLineWidth: 2.5,
          getLineColor: [255, 255, 255, 255],
        }),
      );
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [results, aircraft, on, view, place, disaster, shapes, areas, close, dark, selected, offline]);

  useEffect(() => {
    if (!ready || !mapRef.current) return;
    if (!overlayRef.current) {
      overlayRef.current = new MapboxOverlay({
        interleaved: false,
        layers: [],
        getCursor: ({ isHovering }) => (isHovering ? "pointer" : "grab"),
        getTooltip: (info) => {
          const o = info.object as
            | { name?: string; properties?: { title: string; value?: string } }
            | undefined;
          const p = o?.properties?.title ? o.properties : o?.name ? { title: o.name, value: undefined } : null;
          if (!p) return null;
          const cs = getComputedStyle(document.documentElement);
          return {
            text: p.value ? `${p.title} · ${p.value}` : p.title,
            style: {
              background: `rgb(${cs.getPropertyValue("--surface")})`,
              border: `1px solid rgb(${cs.getPropertyValue("--line")})`,
              color: `rgb(${cs.getPropertyValue("--ink-dim")})`,
              fontSize: "11px",
              borderRadius: "6px",
              padding: "4px 7px",
            },
          };
        },
      });
      mapRef.current.addControl(overlayRef.current as unknown as IControl);
    }
    overlayRef.current.setProps({ layers: pointLayers });
  }, [ready, mapRef, pointLayers, styleEpoch]);

  useEffect(
    () => () => {
      const map = mapRef.current;
      if (map && overlayRef.current) {
        try {
          map.removeControl(overlayRef.current as unknown as IControl);
        } catch {
          /* torn down */
        }
      }
      overlayRef.current = null;
    },
    [mapRef],
  );

  const live: Live | null = offline
    ? null
    : {
        alert: (res.alert as NCResult<NCGeomFC>) ?? null,
        gauge: (res.gauge as NCResult<NCPointFC>) ?? null,
        fiman: (res.fiman as NCResult<NCPointFC>) ?? null,
        power: (res.power as NCResult<NCGeomFC>) ?? null,
        shelter: (res.shelter as NCResult<NCPointFC>) ?? null,
        storm: (res.storm as NCResult<NCGeomFC>) ?? null,
        closure: (res.closure as NCResult<NCPointFC>) ?? null,
        camera: (res.camera as NCResult<NCPointFC>) ?? null,
      };
  const act: PanelActions = {
    show: (s) => {
      setSelected(s);
      if (s.camera) setCamBust(Date.now());
      flyTo(s.coord, s.zoom);
    },
    fit: (g) => {
      const b = bboxOf(g);
      if (b) fitBox(b, true, 10);
    },
    layer: (id) => {
      setOn((c) => ({ ...c, [id]: true }));
      fitBox(NC_BBOX, true);
    },
  };

  const layerRows: LayerRow[] = LAYER_ORDER.map((id) => {
    const res = results[id];
    const meta = LAYER_META[id];
    // still loading is not the same as not available
    const disabled = !!res?.disabled;
    const count = res && !res.disabled ? res.data.features.length : 0;
    // a disabled layer isn't an error, say why in plain words
    let metaLine = "loading…";
    if (res) {
      // `res.source` names the feed and sometimes tacks on its own count
      // ("USGS NWIS · 291 gages"); drop both the source-name prefix and a
      // leading count so the row doesn't read "291 · 291 gages"
      if (id === "aircraft" && !on.aircraft && !res.disabled) metaLine = "turn on to see aircraft near the map centre";
      else if (!res.disabled && count === 0 && id === "power") metaLine = "none out · live";
      else if (!res.disabled && count === 0 && id === "shelter")
        metaLine = "none open · live";
      else if (!res.disabled)
        metaLine = `${count.toLocaleString()} · ${res.source.replace(/^[^·]+·\s*/, "").replace(/^[\d,]+\s+/, "")}`;
      else if (id === "climate" || (id === "fire" && !API_URL))
        metaLine = "optional, add a free key";
      else if (id === "fire" || id === "ero" || id === "tfr") metaLine = "none now";
      else if (id === "storm") metaLine = "none active";
      else metaLine = res.reason ?? "unavailable";
    }
    return {
      id,
      label: meta.label,
      meta: metaLine,
      value: id === "aircraft" && !on.aircraft ? undefined : !res ? "…" : !res.disabled ? count.toLocaleString() : undefined,
      checked: on[id],
      disabled,
      reason: res?.reason,
      dotColor: SWATCH[id],
      onToggle: () => setOn((s) => ({ ...s, [id]: !s[id] })),
    };
  });
  layerRows.push({
    id: "radar",
    label: "Rain & storms",
    meta: "NWS NEXRAD · live 1-hour loop",
    value: "live",
    checked: radarOn,
    disabled: false,
    onToggle: () => setRadarOn((v) => !v),
  });

  const gibsOffline = isOffline(off);
  const gibsRows: LayerRow[] = GIBS_LAYERS.map((l) => {
    let meta = l.source;
    let value: string | undefined;
    if (gibsOffline) meta = "not available offline";
    else if (gibsOn[l.key] && l.key === "goes") {
      const f = goes?.frames[goesShown];
      meta = f ? `${timeLabel(l, f.time)} · ${l.source}` : goes?.error ? "unavailable" : "loading…";
      value = f ? timeLabel(l, f.time) : undefined;
    } else if (gibsOn[l.key]) {
      meta = l.key in gibsLatest ? `${timeLabel(l, gibsWhen(l.key))} · ${l.source}` : "loading…";
      value = l.key in gibsLatest ? timeLabel(l, gibsWhen(l.key)) : undefined;
    }
    return {
      id: `gibs-${l.key}`,
      label: l.label,
      meta,
      value,
      checked: gibsOn[l.key],
      disabled: gibsOffline,
      reason: gibsOffline
        ? offlineReason(off, /imagery|NASA|satellite|tile/i)
        : `${l.product}. ${l.rule[0].toUpperCase()}${l.rule.slice(1)}.`,
      onToggle: () => setGibsOn((s) => ({ ...s, [l.key]: !s[l.key] })),
    };
  });
  // the still layers that are on and can take a date
  const gibsDated = gibsOffline
    ? []
    : GIBS_LAYERS.filter((l) => l.key !== "goes" && gibsOn[l.key] && l.key in gibsLatest);

  const layerCount = LAYER_ORDER.filter((id) => on[id]).length + (radarOn ? 1 : 0) + Object.values(gibsOn).filter(Boolean).length;
  return (
    // phone: the map, then the panel under it, in one scroll. Wider: side by side.
    <div className="flex h-full flex-col overflow-y-auto md:flex-row md:overflow-hidden">
    <section className="relative h-[46svh] shrink-0 bg-canvas md:h-auto md:min-w-0 md:flex-1" aria-label="Map">
      <div
        ref={containerRef}
        className="h-full w-full"
        aria-label="Map of North Carolina"
      />
      <MapLoading drawn={drawn} failed={failed} />

      {!offline && view.kind !== "disaster" && (
        <div className="absolute left-3 top-3 z-20">
          <Button
            onClick={() => setLayersOpen((v) => !v)}
            aria-expanded={layersOpen}
            aria-controls="map-layers"
            icon={<Icon name="layers" className="h-4 w-4" />}
            title={`${layerCount} on`}
          >
            Layers
          </Button>
          {layersOpen && (
            <section
              id="map-layers"
              aria-label="Map layers"
              className="panel absolute left-0 top-[calc(100%+6px)] max-h-[min(66svh,560px)] w-[17rem] overflow-y-auto px-3.5 py-3 max-md:max-h-[36svh]"
            >
              <LayerToggles rows={layerRows} />
              <details className="mt-3 border-t border-line pt-2.5" open={gibsRows.some((r) => r.checked)}>
                <summary className="mb-2 cursor-pointer text-xs font-medium text-ink-dim hover:text-ink">NASA satellite imagery</summary>
                <LayerToggles rows={gibsRows} />
                {gibsDated.map((l) => (
                  <GibsDateControl
                    key={l.key}
                    layer={l}
                    time={gibsWhen(l.key)}
                    latest={gibsLatest[l.key] ?? null}
                    onChange={(t) => setGibsPick((s) => ({ ...s, [l.key]: t }))}
                    onStep={(n) =>
                      setGibsPick((s) => {
                        const from = s[l.key] ?? gibsLatest[l.key];
                        if (!from) return s;
                        const to = shiftTime(l, from, n);
                        const latest = gibsLatest[l.key];
                        if ((latest && to > latest) || (l.since && to < l.since)) return s;
                        return { ...s, [l.key]: to };
                      })
                    }
                  />
                ))}
              </details>
              <details className="mt-2 text-xs text-ink-dim">
                <summary className="cursor-pointer hover:text-ink">Add a weather station key</summary>
                <p className="mt-1.5 leading-relaxed">A free NC State Climate Office key adds temperature, wind and fire-weather stations.</p>
                <KeyForm
                  hasKey={!!settings.cloudsKey}
                  placeholder="CLOUDS API hash"
                  removeLabel="remove CLOUDS key"
                  onAdd={(v) => set("cloudsKey", v)}
                  onRemove={() => set("cloudsKey", undefined)}
                />
              </details>
              {(on.gauge || on.fiman || on.flow || on.climate) && (
                <div className="mt-3 flex flex-wrap gap-x-3 gap-y-1.5 border-t border-line pt-2.5">
                  {[0, 1, 2, 3].map((s) => (
                    <span key={s} className="flex items-center gap-1.5 text-2xs text-ink-faint">
                      <span className="h-2 w-2 rounded-full" style={{ background: sevCSS(s) }} />
                      {NC_SEV_LABEL[s + 1]}
                    </span>
                  ))}
                </div>
              )}
            </section>
          )}
        </div>
      )}

      {/* radar playback strip */}
      {radarOn && (
        <RadarControl
          playing={radarPlaying}
          index={radarIdx}
          frames={radarFrames}
          onToggle={() => setRadarPlaying((p) => !p)}
          onScrub={(i) => {
            setRadarPlaying(false);
            setRadarIdx(i);
          }}
        />
      )}

      {/* GOES-East loop strip, stacked above the radar strip when both are on */}
      {gibsOn.goes && !gibsOffline && (
        <div
          className={`absolute left-1/2 z-20 w-[min(420px,calc(100%-1.5rem))] -translate-x-1/2 ${
            radarOn ? "bottom-[8.5rem] md:bottom-[4.5rem]" : "bottom-20 md:bottom-4"
          }`}
        >
          <div className="panel flex items-center gap-3 px-3 py-2">
            <button
              onClick={() => setGoesPlaying((p) => !p)}
              disabled={goesReady.length < 2}
              className="pressable grid h-7 w-7 shrink-0 place-items-center rounded-md bg-accent text-accent-ink disabled:opacity-45"
              aria-label={goesPlaying ? "Pause GOES-East loop" : "Play GOES-East loop"}
            >
              {goesPlaying ? (
                <svg width="12" height="12" viewBox="0 0 12 12" fill="currentColor" aria-hidden>
                  <rect x="2" y="1.5" width="3" height="9" rx="0.6" />
                  <rect x="7" y="1.5" width="3" height="9" rx="0.6" />
                </svg>
              ) : (
                <svg width="12" height="12" viewBox="0 0 12 12" fill="currentColor" aria-hidden>
                  <path d="M3 1.7v8.6a.6.6 0 0 0 .92.5l6.6-4.3a.6.6 0 0 0 0-1L3.92 1.2A.6.6 0 0 0 3 1.7Z" />
                </svg>
              )}
            </button>
            <input
              type="range"
              min={0}
              max={Math.max(0, (goes?.frames.length ?? 1) - 1)}
              value={goesIdx}
              disabled={!goes?.frames.length}
              onChange={(e) => {
                setGoesPlaying(false);
                setGoesIdx(Number(e.target.value));
              }}
              aria-label="GOES-East image"
              className="ba-range h-1 flex-1 cursor-pointer accent-accent"
            />
            <div className="tnum shrink-0 text-right text-2xs leading-tight text-ink-dim">
              <div className="text-ink">GOES-East GeoColor</div>
              {goes?.error ? (
                <div className="text-ink-faint">{goes.error}</div>
              ) : goes && goes.frames[goesShown] ? (
                <div className="text-ink-faint">
                  {utcHHMM(goes.frames[goesShown].at)} UTC · {agoLabel(goes.frames[goesShown].at)}
                </div>
              ) : (
                <div className="text-ink-faint">Finding the newest images…</div>
              )}
              {goes && !goes.error && goesReady.length < goes.frames.length && (
                <div className="text-ink-faint">
                  Loading images {goesReady.length} of {goes.frames.length}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* selected feature */}
      {selected && (
        <FeatureCallout
          title={selected.title}
          subtitle={selected.source}
          onDismiss={() => setSelected(null)}
        >
          {selected.detail && (
            <p className="mt-1.5 text-[13px] leading-relaxed text-ink-dim">
              {selected.detail}
            </p>
          )}
          {selected.camera && (() => {
            const src = cameraStillUrl(selected.camera, camBust);
            return src ? (
              <figure className="mt-2 border-t border-line pt-2">
                <img
                  src={src}
                  alt={`NCDOT camera: ${selected.title}`}
                  className="aspect-video w-full rounded-sm border border-line bg-surface-2 object-cover"
                  loading="lazy"
                />
                <figcaption className="mt-1 flex items-center justify-between text-2xs text-ink-faint">
                  <span>Still from NCDOT DriveNC, refreshed about every minute</span>
                  <button
                    onClick={() => setCamBust(Date.now())}
                    className="pressable rounded-sm px-1 text-ink-dim hover:text-ink"
                  >
                    Refresh
                  </button>
                </figcaption>
              </figure>
            ) : null;
          })()}
          {(selected.assess || (selected.url && /^https?:/.test(selected.url))) && (
            <div className="mt-2.5 flex items-center gap-4">
              {selected.assess && !offline && (
                <Button size="sm" variant="primary" onClick={() => startAssess(selected.assess)}>
                  Assess
                </Button>
              )}
              {selected.url && /^https?:/.test(selected.url) && (
                <a href={selected.url} target="_blank" rel="noreferrer" className="text-[13px] text-ink-dim underline underline-offset-2 hover:text-ink">
                  {selected.camera ? "Open on DriveNC" : "Open source"}
                </a>
              )}
            </div>
          )}
        </FeatureCallout>
      )}
    </section>
    <aside
      key={viewKey}
      className="border-t border-line bg-surface px-4 pb-8 pt-4 md:w-[380px] md:shrink-0 md:overflow-y-auto md:border-l md:border-t-0 lg:w-[408px]"
      aria-label="Details"
    >
      {view.kind === "disaster" ? (
        <DisasterPanel d={disaster?.d ?? null} err={disaster?.err ?? null} reports={disaster?.reports ?? null} shapes={shapes} areas={areas} />
      ) : view.kind === "county" && shapes && !place?.county ? (
        <p className="text-[14px] text-ink-dim">
          There is no North Carolina county with that number.{" "}
          <a className="font-medium text-ink underline underline-offset-2" href="#/">
            Back to the map
          </a>
        </p>
      ) : place ? (
        <PlacePanel v={place} live={live} areas={areas} disasters={disasters} act={act} />
      ) : (
        <NowPanel live={live} areas={areas} areasErr={areasErr} sug={sug} act={act} />
      )}
    </aside>
    </div>
  );
}

/** Date (or half-hour) control for one NASA layer: its GIBS product name, the
 * time shown, earlier / later steps, the date rule and the GIBS legend. */
function GibsDateControl({
  layer,
  time,
  latest,
  onChange,
  onStep,
}: {
  layer: GibsLayer;
  time: string | null;
  latest: string | null;
  onChange: (t: string) => void;
  onStep: (n: number) => void;
}) {
  const daily = layer.step === "P1D";
  const unit = daily ? "day" : "half hour";
  const atLatest = !time || !latest || time >= latest;
  const atFirst = !time || (!!layer.since && time <= layer.since);
  const step = "pressable grid h-5 w-5 shrink-0 place-items-center rounded-sm border border-line text-ink-dim hover:text-ink disabled:opacity-40";
  return (
    <div className="mt-2 rounded-md border border-line px-2 py-1.5">
      <p className="text-2xs leading-snug text-ink">{layer.product}</p>
      <div className="mt-1 flex items-center gap-1.5">
        <button
          className={step}
          disabled={atFirst}
          onClick={() => onStep(-1)}
          aria-label={`${layer.label}: one ${unit} earlier`}
        >
          ‹
        </button>
        {daily ? (
          <input
            type="date"
            value={time ?? ""}
            min={layer.since}
            max={latest ?? undefined}
            disabled={!time}
            onChange={(e) => e.target.value && onChange(e.target.value)}
            aria-label={`${layer.label} date, UTC`}
            className="tnum min-w-0 flex-1 rounded-sm border border-line bg-transparent px-1 text-2xs text-ink"
          />
        ) : (
          <span className="tnum flex-1 text-center text-2xs text-ink">{timeLabel(layer, time)}</span>
        )}
        <button
          className={step}
          disabled={atLatest}
          onClick={() => onStep(1)}
          aria-label={`${layer.label}: one ${unit} later`}
        >
          ›
        </button>
        {daily && <span className="text-2xs text-ink-faint">UTC</span>}
      </div>
      <p className="mt-1 text-2xs leading-snug text-ink-faint">
        {layer.rule[0].toUpperCase()}
        {layer.rule.slice(1)}. {layer.source}.
      </p>
      {layer.legend && (
        <img
          src={layer.legend}
          alt={`${layer.product} legend`}
          className="mt-1.5 w-3/4 rounded-sm bg-white p-0.5"
        />
      )}
    </div>
  );
}

const hexRgb = (h: string): [number, number, number] => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
