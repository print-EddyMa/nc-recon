/**
 * Phase E. North Carolina risk backbone.
 *
 * Phase C/D gave every location a lean global hazard layer (USGS / GDACS /
 * FIRMS). This module makes North Carolina a deeply-instrumented flagship view:
 * current sensor conditions, river-flood *forecasts*, active-storm tracking,
 * official watches/warnings, and DOT ground-truth (cameras / closures).
 *
 * It is still the "risk" half of the app, what could happen or is happening,
 * as opposed to the damage-assessment pipeline (what already happened).
 *
 * Access model, mirroring `hazards.ts`:
 *   - NWPS (E2) and NWS alerts (E5) are open, keyless, CORS-enabled → fetched
 *     live, with a committed offline snapshot fallback.
 *   - NHC active storms (E3), nhc.noaa.gov sends no CORS header, so the browser
 *     reads a committed snapshot that `refresh_nc_snapshots.mjs` keeps current.
 *     The layer only appears when a storm is actually active.
 *   - DriveNC cameras + closures (E4), same CORS story; served from the
 *     committed snapshot, refreshed by the same script.
 *   - CLOUDS API (E1) needs a free user "hash"; paste it in-app (Layers → key)
 *     and ECONet/RAWS current conditions come in live.
 */
import { getSetting } from "./settings";
import { API_URL } from "./catalog";

/**
 * Fetch a keyless NC feed through the pipeline server's cached pass-through when
 * one is configured (`/feed/<name>` - keeps the console clean past NOAA's flaky
 * CORS + rate limits and adds a polite User-Agent), else hit the upstream
 * directly. Callers still fall back to the committed snapshot on any failure.
 */
async function feedFetch(
  name: string,
  directUrl: string,
  init?: RequestInit,
): Promise<Response> {
  if (API_URL) {
    try {
      // the proxy caps its own upstream at 20s (USGS NWIS can genuinely take
      // ~18s cold, then it's cached 5 min) - give it headroom past that so a
      // slow first load still lands live instead of dropping to the snapshot
      const r = await fetch(`${API_URL}/feed/${name}`, {
        signal: AbortSignal.timeout(26000),
      });
      if (r.ok) return r;
    } catch {
      /* server down or slow - fall through to the upstream */
    }
  }
  return fetch(directUrl, { signal: AbortSignal.timeout(15000), ...init });
}

// NC bounding box [w, s, e, n] and a sensible default map centre.
export const NC_BBOX: [number, number, number, number] = [
  -84.55, 33.75, -75.4, 36.7,
];
export const NC_CENTER: [number, number] = [-79.2, 35.55];

export interface NCPointProps {
  id: string;
  layer:
    | "climate"
    | "gauge"
    | "alert"
    | "storm"
    | "camera"
    | "closure"
    | "fire"
    | "flow"
    | "ero"
    | "tfr"
    | "aircraft";
  title: string;
  detail?: string;
  /** -1 = offline/no-data, 0 = normal, 1 = watch, 2 = elevated, 3 = severe */
  severity: number;
  value?: string; // formatted headline reading
  category?: string; // flood category / alert event / storm classification
  url?: string;
  time?: number | null;
  /** aircraft only: heading in degrees, helicopter flag, emergency kind */
  track?: number | null;
  heli?: boolean;
  emergency?: string | null;
  /** excessive rainfall outlook only: 1, 2 or 3 days out */
  day?: number;
  /** road closures only: every lane shut (not a shoulder or one lane) */
  full_closure?: boolean;
}

export type NCPointFC = GeoJSON.FeatureCollection<GeoJSON.Point, NCPointProps>;
export type NCGeomFC = GeoJSON.FeatureCollection<
  | GeoJSON.Polygon
  | GeoJSON.MultiPolygon
  | GeoJSON.LineString
  | GeoJSON.MultiLineString
  | GeoJSON.Point,
  NCPointProps
>;

export interface NCResult<T = NCPointFC> {
  data: T;
  stale: boolean; // served from the committed snapshot, not a live fetch
  disabled?: boolean;
  reason?: string;
  source: string;
  fetchedAt: number;
  /** short headline for the dashboard panel, e.g. "3 at moderate+" */
  headline?: string;
}

const HOUR = 3_600_000;
const BASE = import.meta.env.BASE_URL;
const emptyPts = (): NCPointFC => ({ type: "FeatureCollection", features: [] });
const emptyGeom = (): NCGeomFC => ({ type: "FeatureCollection", features: [] });

/** Live server feed first (the pipeline service fetches the CORS-blocked
 * sources itself), else the committed snapshot. `live` says which; `asOf` is
 * when the data was produced, for "data as of" labels. */
async function liveOrSnapshot<T extends { features: unknown[]; generated?: number }>(
  feed: string,
  snap: string,
  fallback: () => T,
): Promise<{ data: T; live: boolean; asOf: number | null }> {
  if (API_URL) {
    try {
      const r = await fetch(`${API_URL}/feed/${feed}`, { signal: AbortSignal.timeout(30000) });
      if (r.ok && !r.headers.get("X-Stale")) {
        const d = (await r.json()) as T;
        if (Array.isArray(d.features)) return { data: d, live: true, asOf: d.generated ?? Date.now() };
      }
    } catch {
      /* fall through to the snapshot */
    }
  }
  const d = await snapshot<T>(snap, fallback);
  return { data: d, live: false, asOf: d.generated ?? null };
}

const snapLabel = (asOf: number | null) =>
  asOf ? `snapshot from ${new Date(asOf).toLocaleDateString()}` : "offline snapshot";

async function snapshot<T>(name: string, fallback: () => T): Promise<T> {
  try {
    const r = await fetch(`${BASE}data/nc/${name}`);
    if (r.ok) return (await r.json()) as T;
  } catch {
    /* offline, no committed snapshot */
  }
  return fallback();
}

/**
 * A small TTL cache shared by the feed loaders. The Home screen and the Live-map
 * dashboard both pull the same NOAA / USGS / FEMA feeds on mount; without this,
 * every navigation between them re-hits ~6 endpoints and re-flashes skeletons.
 * The TTL is well under the dashboard's 5-minute live-refresh interval, so a
 * genuine periodic refresh still gets fresh data.
 */
const FEED_TTL = 90_000;
const _feedCache = new Map<string, { at: number; p: Promise<unknown> }>();
function memoFeed<T>(key: string, fn: () => Promise<T>): Promise<T> {
  const hit = _feedCache.get(key);
  if (hit && Date.now() - hit.at < FEED_TTL) return hit.p as Promise<T>;
  const p = fn();
  _feedCache.set(key, { at: Date.now(), p });
  // a rejected fetch shouldn't be cached - let the next caller retry
  p.catch(() => {
    if (_feedCache.get(key)?.p === p) _feedCache.delete(key);
  });
  return p;
}

const inNC = (lon: number, lat: number) =>
  lon >= NC_BBOX[0] &&
  lon <= NC_BBOX[2] &&
  lat >= NC_BBOX[1] &&
  lat <= NC_BBOX[3];

// --------------------------------------------------------------------------- //
// E2. NOAA National Water Prediction Service: river stage + flood *forecast*
// --------------------------------------------------------------------------- //
const NWPS_URL =
  `https://api.water.noaa.gov/nwps/v1/gauges?bbox.xmin=${NC_BBOX[0]}&bbox.ymin=${NC_BBOX[1]}` +
  `&bbox.xmax=${NC_BBOX[2]}&bbox.ymax=${NC_BBOX[3]}&srid=EPSG_4326`;

const FLOOD_SEVERITY: Record<string, number> = {
  major: 3,
  moderate: 2,
  minor: 1,
  action: 1,
  no_flooding: 0,
};
const FLOOD_LABEL: Record<string, string> = {
  major: "Major flood",
  moderate: "Moderate flood",
  minor: "Minor flood",
  action: "Action stage",
  no_flooding: "Below flood stage",
};

/** 4 major, 3 moderate, 2 minor, 1 action stage, 0 below: NOAA's and the
 * state's words for the same steps */
export const floodRank = (category = "") => {
  const at = ["action", "minor", "moderate", "major"].findIndex((w) => category.toLowerCase().includes(w));
  return at + 1;
};
const whenET = (utc?: string) =>
  utc && !Number.isNaN(Date.parse(utc))
    ? new Date(utc).toLocaleString("en-US", { weekday: "short", hour: "numeric", timeZone: "America/New_York" })
    : "the next forecast";

interface NWPSStatusPart {
  primary: number;
  primaryUnit: string;
  floodCategory: string;
  validTime: string;
}
interface NWPSGauge {
  lid: string;
  name: string;
  latitude: number;
  longitude: number;
  state?: { abbreviation?: string };
  status?: { observed?: NWPSStatusPart; forecast?: NWPSStatusPart };
}

/** the bbox clips corners of GA/SC/TN/VA, keep only genuinely-NC gauges */
const isNCGauge = (g: NWPSGauge) =>
  g.state?.abbreviation === "NC" || /N7$/.test(g.lid ?? "");

function nwpsToFC(gauges: NWPSGauge[]): NCPointFC {
  const feats: NCPointFC["features"] = [];
  for (const g of gauges) {
    if (typeof g.longitude !== "number" || typeof g.latitude !== "number")
      continue;
    if (!inNC(g.longitude, g.latitude) || !isNCGauge(g)) continue;
    const obs = g.status?.observed;
    const fcst = g.status?.forecast;
    const obsCat = obs?.floodCategory ?? "";
    const fcstCat = fcst?.floodCategory ?? "";
    const obsSev = obsCat in FLOOD_SEVERITY ? FLOOD_SEVERITY[obsCat] : -1;
    const fcstSev = fcstCat in FLOOD_SEVERITY ? FLOOD_SEVERITY[fcstCat] : -1;
    const severity = Math.max(obsSev, fcstSev);
    const rising = fcstSev > obsSev && fcstSev >= 1;
    // headline category: the worse of observed / forecast
    const worstCat = fcstSev > obsSev ? fcstCat : obsCat;
    const stage =
      obs && obs.primary > -900
        ? `${obs.primary.toFixed(1)} ${obs.primaryUnit}`
        : "no reading";
    const forecastStage =
      fcst && fcst.primary > -900
        ? `${fcst.primary.toFixed(1)} ${fcst.primaryUnit}`
        : null;
    feats.push({
      type: "Feature",
      geometry: { type: "Point", coordinates: [g.longitude, g.latitude] },
      properties: {
        id: `nwps-${g.lid}`,
        layer: "gauge",
        title: g.name || g.lid,
        detail: rising
          ? `Forecast to rise into ${FLOOD_LABEL[fcstCat] ?? fcstCat} (${forecastStage ?? "-"} by ${whenET(fcst?.validTime)})`
          : forecastStage
            ? `Forecast ${forecastStage}, ${FLOOD_LABEL[fcstCat] ?? "steady"}`
            : "Observation only, no NWM forecast at this gauge",
        severity,
        value: stage,
        category:
          FLOOD_LABEL[worstCat] ??
          (severity < 0 ? "Gauge offline" : "Below flood stage"),
        url: `https://water.noaa.gov/gauges/${g.lid}`,
        time: obs?.validTime ? Date.parse(obs.validTime) : null,
      },
    });
  }
  return { type: "FeatureCollection", features: feats };
}

async function _ncFloodForecasts(): Promise<NCResult<NCPointFC>> {
  const now = Date.now();
  try {
    const r = await feedFetch("nwps", NWPS_URL);
    if (!r.ok) throw new Error(String(r.status));
    const raw = (await r.json()) as { gauges?: NWPSGauge[] };
    const data = nwpsToFC(raw.gauges ?? []);
    // NC always has ~579 NWPS gauges; an empty result means the fetch was
    // rate-limited / proxied-empty - use the committed snapshot instead
    if (!data.features.length) throw new Error("empty NWPS response");
    return {
      data,
      stale: false,
      source: "NOAA NWPS · National Water Model",
      fetchedAt: now,
      headline: headlineFor(data.features),
    };
  } catch {
    const data = await snapshot("nwps_snapshot.geojson", emptyPts);
    return {
      data,
      stale: true,
      source: "NOAA NWPS · cached snapshot",
      fetchedAt: now,
      headline: headlineFor(data.features),
    };
  }
}

// --------------------------------------------------------------------------- //
// E5. NWS official watches / warnings / advisories, filtered to NC
// --------------------------------------------------------------------------- //
const NWS_URL = "https://api.weather.gov/alerts/active?area=NC";

const NWS_SEVERITY: Record<string, number> = {
  Extreme: 3,
  Severe: 3,
  Moderate: 2,
  Minor: 1,
  Unknown: 1,
};

export const ncFloodForecasts = () => memoFeed("flood", _ncFloodForecasts);

async function _ncAlerts(): Promise<NCResult<NCGeomFC>> {
  const now = Date.now();
  // the server's composed feed fills in zone geometry for the alerts NWS sends
  // without a polygon (most winter, wind and heat products)
  if (API_URL) {
    try {
      const r = await fetch(`${API_URL}/feed/alerts`, { signal: AbortSignal.timeout(30000) });
      if (r.ok && !r.headers.get("X-Stale")) {
        const data = (await r.json()) as NCGeomFC;
        if (Array.isArray(data.features))
          return {
            data,
            stale: false,
            source: "NWS · active alerts",
            fetchedAt: now,
            headline: alertHeadline(data.features),
          };
      }
    } catch {
      /* fall through to the pass-through feed */
    }
  }
  try {
    const r = await feedFetch("nws", NWS_URL, {
      headers: { Accept: "application/geo+json" },
    });
    if (!r.ok) throw new Error(String(r.status));
    const raw = (await r.json()) as GeoJSON.FeatureCollection;
    const data = nwsToFC(raw);
    return {
      data,
      stale: false,
      source: "NWS · active alerts",
      fetchedAt: now,
      headline: alertHeadline(data.features),
    };
  } catch {
    const data = await snapshot("nws_snapshot.geojson", emptyGeom);
    return {
      data,
      stale: true,
      source: "NWS · cached snapshot",
      fetchedAt: now,
      headline: alertHeadline(data.features),
    };
  }
}

/** Counties and end time, the same words the server writes. */
function whereUntil(p: Record<string, unknown>): string {
  let parts = String(p.areaDesc ?? "").split(";").map((a) => a.trim()).filter(Boolean);
  // a watch can cover several states; zone codes run in the same order as the names
  const codes = (p.geocode as { UGC?: string[] } | undefined)?.UGC ?? [];
  if (codes.length === parts.length) {
    const here = parts.filter((_, i) => codes[i].startsWith("NC"));
    if (here.length) parts = here;
  }
  const nc = parts.filter((a) => a.endsWith(", NC")).map((a) => a.slice(0, -4));
  const all = nc.length ? nc : parts;
  const where = all.slice(0, 5).join(", ") + (all.length > 5 ? ` and ${all.length - 5} more` : "");
  const t = Date.parse(String(p.ends ?? p.expires ?? ""));
  if (!Number.isFinite(t)) return where;
  const d = new Date(t);
  const day = d.toDateString() === new Date().toDateString() ? "" : `${d.toLocaleDateString("en-US", { month: "short", day: "numeric" })}, `;
  return `${where} · until ${day}${d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }).replace(":00", "")}`;
}

function nwsToFC(raw: GeoJSON.FeatureCollection): NCGeomFC {
  const feats: NCGeomFC["features"] = [];
  (raw.features ?? []).forEach((f, i) => {
    const p = (f.properties ?? {}) as Record<string, unknown>;
    const event = String(p.event ?? "Alert");
    const sev = NWS_SEVERITY[String(p.severity ?? "Unknown")] ?? 1;
    // fire-weather / flood events get bumped, they're the ones this app cares about
    const isPriority = /flood|red flag|fire|hurricane|tropical|tornado/i.test(
      event,
    );
    const geom = f.geometry as NCGeomFC["features"][number]["geometry"] | null;
    if (!geom) return; // zone-only alerts have null geometry; skip the polygon
    feats.push({
      type: "Feature",
      geometry: geom,
      properties: {
        // f.id (the alert URL) is normally present; fall back to a stable
        // index so the id never changes between renders of the same fetch
        id: `nws-${String(f.id ?? p.id ?? `idx${i}`)}`,
        layer: "alert",
        title: event,
        detail: whereUntil(p),
        severity: isPriority ? Math.max(sev, 2) : sev,
        category: String(p.severity ?? "Unknown"),
        url: String(p.id ?? ""),
        time: p.effective ? Date.parse(String(p.effective)) : null,
      },
    });
  });
  return { type: "FeatureCollection", features: feats };
}

// --------------------------------------------------------------------------- //
// E3. NHC active-storm tracking (cone + track). CORS-blocked in the browser,
// so this is served from the committed snapshot the refresh script maintains.
// The layer only shows up when a storm is actually active.
// --------------------------------------------------------------------------- //
export const ncAlerts = () => memoFeed("alerts", _ncAlerts);

async function _ncStormTracks(): Promise<NCResult<NCGeomFC>> {
  const now = Date.now();
  const { data, live, asOf } = await liveOrSnapshot<NCGeomFC>("nhc", "nhc_snapshot.geojson", emptyGeom);
  const active = data.features.length > 0;
  return {
    data,
    stale: !live,
    disabled: !active,
    reason: active
      ? undefined
      : "No active Atlantic storms. NHC forecast cone, track line and watch/warning zones appear here during a storm.",
    source: active ? `NHC · ${live ? "live" : snapLabel(asOf)}` : "NHC · no active storms",
    fetchedAt: now,
    headline: active ? `${data.features.length} active` : undefined,
  };
}

// --------------------------------------------------------------------------- //
// E4. NCDOT DriveNC cameras + road closures. CORS-blocked; committed snapshot.
// --------------------------------------------------------------------------- //
export const ncStormTracks = () => memoFeed("storm", _ncStormTracks);

async function _ncCameras(): Promise<NCResult<NCPointFC>> {
  const now = Date.now();
  const { data, live, asOf } = await liveOrSnapshot("drivenc_cameras", "ncdot_cameras_snapshot.geojson", emptyPts);
  return {
    data,
    stale: !live,
    disabled: data.features.length === 0,
    reason:
      data.features.length === 0
        ? "DriveNC is not answering"
        : undefined,
    source: `NCDOT DriveNC · ${live ? "live" : snapLabel(asOf)}`,
    fetchedAt: now,
    headline: data.features.length
      ? `${data.features.length} statewide`
      : undefined,
  };
}

export const ncCameras = () => memoFeed("cameras", _ncCameras);

async function _ncClosures(): Promise<NCResult<NCPointFC>> {
  const now = Date.now();
  const { data: raw, live, asOf } = await liveOrSnapshot(
    "drivenc_closures",
    "drivenc_closures_snapshot.geojson",
    emptyPts,
  );
  // DriveNC lists some events under both "Closures" and "Incidents"
  const seen = new Set<string>();
  const data: NCPointFC = {
    type: "FeatureCollection",
    features: raw.features.filter((f) => {
      const id = String(f.properties.id);
      if (seen.has(id)) return false;
      seen.add(id);
      return true;
    }),
  };
  return {
    data,
    stale: !live,
    disabled: data.features.length === 0,
    reason:
      data.features.length === 0
        ? "DriveNC is not answering"
        : undefined,
    source: `NCDOT DriveNC · ${live ? "live" : snapLabel(asOf)}`,
    fetchedAt: now,
    headline: data.features.length
      ? `${data.features.length} on the network`
      : undefined,
  };
}
export const ncClosures = () => memoFeed("closures", _ncClosures);

// --------------------------------------------------------------------------- //
// Composed by the pipeline server from public ArcGIS services (no browser
// access to NCEM's host; the others are shaped and cached there): NC FIMAN
// gauges, Duke Energy outages by county, FEMA open shelters. No committed
// snapshots: without the server the layer is off and says why.
// --------------------------------------------------------------------------- //
async function _ncFiman(): Promise<NCResult<NCPointFC>> {
  const now = Date.now();
  const { data, live, asOf } = await liveOrSnapshot<NCPointFC & { observed?: number | null }>(
    "fiman", "fiman_snapshot.geojson", emptyPts);
  const n = data.features.length;
  const behind = live && data.observed ? now - data.observed : 0;
  const flooding = data.features.filter((f) => f.properties.severity >= 2).length;
  const near = data.features.filter((f) => f.properties.severity === 1).length;
  return {
    data,
    stale: !live || behind > 2 * HOUR,
    disabled: n === 0,
    reason: n === 0 ? "The state gauge service is not answering." : undefined,
    source: `NCEM FIMAN · ${!live ? snapLabel(asOf) : behind > 2 * HOUR ? `readings ${Math.round(behind / HOUR)} h old` : "live"}`,
    fetchedAt: now,
    headline: !n
      ? undefined
      : flooding
        ? `${flooding} flooding · ${near} near`
        : near
          ? `${near} near flooding`
          : `${n} gauges, all normal`,
  };
}
export const ncFiman = () => memoFeed("fiman", _ncFiman);

type PowerFC = NCGeomFC & {
  observed?: number | null;
  /** null when Duke's service answers but its numbers have stopped changing */
  totals?: { customers_out: number; customers_served: number; counties_out: number } | null;
};
async function _ncPower(): Promise<NCResult<NCGeomFC>> {
  const now = Date.now();
  const { data, live, asOf } = await liveOrSnapshot<PowerFC>("power", "power_snapshot.geojson", emptyGeom);
  const out = data.totals?.customers_out ?? 0;
  const stopped = live && data.totals === null;
  const since = data.observed
    ? new Date(data.observed).toLocaleDateString("en-US", { month: "short", day: "numeric" })
    : null;
  return {
    data,
    stale: !live || stopped,
    disabled: stopped || (!live && data.features.length === 0),
    reason: stopped
      ? since ? `Duke Energy feed stopped ${since}` : "Duke Energy feed stopped"
      : !live ? "Duke Energy's service is not answering" : undefined,
    source: `Duke Energy outage map · ${live ? "live" : snapLabel(asOf)}`,
    fetchedAt: now,
    headline: live && !stopped
      ? out
        ? `${out.toLocaleString()} customers out in ${data.totals?.counties_out ?? 0} counties`
        : "no Duke Energy outages"
      : undefined,
  };
}
export const ncPower = () => memoFeed("power", _ncPower);

async function _ncShelters(): Promise<NCResult<NCPointFC>> {
  const now = Date.now();
  const { data, live, asOf } = await liveOrSnapshot("shelters", "shelters_snapshot.geojson", emptyPts);
  const n = data.features.length;
  const pop = data.features.reduce(
    (s, f) => s + (Number((f.properties as { population?: number | null }).population) || 0),
    0,
  );
  return {
    data,
    stale: !live,
    disabled: !live && n === 0,
    reason: !live ? "Needs the NC Recon server for FEMA's shelter list." : undefined,
    source: `FEMA ESF6 shelters · ${live ? "live" : snapLabel(asOf)}`,
    fetchedAt: now,
    headline: live ? (n ? `${n} open · ${pop.toLocaleString()} sheltered` : "no open shelters") : undefined,
  };
}
export const ncShelters = () => memoFeed("shelters", _ncShelters);

// --------------------------------------------------------------------------- //
// E1. NC State Climate Office CLOUDS API: ECONet + RAWS current conditions.
// Needs a free user hash; without one the layer is disabled with a prompt.
// --------------------------------------------------------------------------- //
const CLOUDS_BASE = "https://api.climate.ncsu.edu/data";

interface CloudsFeatureProps {
  [k: string]: unknown;
}

/** CLOUDS `output=geojson` for one network, most recent minute observation. */
async function cloudsNetwork(
  hash: string,
  net: "ECONET" | "RAWS",
  vars: string,
): Promise<GeoJSON.Feature<GeoJSON.Point, CloudsFeatureProps>[]> {
  const qs = new URLSearchParams({
    hash,
    loc: `state=NC;type=${net}`,
    var: vars,
    start: "-90 minutes",
    end: "now",
    obtype: "H,O",
    output: "geojson",
  });
  const r = await fetch(`${CLOUDS_BASE}?${qs}`, {
    signal: AbortSignal.timeout(15000),
  });
  if (!r.ok) throw new Error(`${net} ${r.status}`);
  const fc = (await r.json()) as GeoJSON.FeatureCollection<
    GeoJSON.Point,
    CloudsFeatureProps
  >;
  if (fc?.type !== "FeatureCollection") throw new Error(`${net}: not GeoJSON`);
  return fc.features.filter((f) => f.geometry?.type === "Point");
}

function numField(p: CloudsFeatureProps, ...names: string[]): number | null {
  for (const n of names) {
    const v = p[n];
    if (typeof v === "number" && Number.isFinite(v)) return v;
    if (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v)))
      return Number(v);
  }
  return null;
}
function strField(p: CloudsFeatureProps, ...names: string[]): string | null {
  for (const n of names) {
    const v = p[n];
    if (typeof v === "string" && v.trim() !== "") return v;
  }
  return null;
}

async function _ncClimate(): Promise<NCResult<NCPointFC>> {
  const now = Date.now();
  const hash = getSetting("cloudsKey");
  if (!hash) {
    return {
      data: emptyPts(),
      stale: false,
      disabled: true,
      reason:
        "Add a free NC State Climate Office CLOUDS API key (Layers → key icon) to stream ECONet + RAWS current conditions, temperature, wind, rainfall, and RAWS fuel readings for the mountain fire-weather stations.",
      source: "CLOUDS API · not configured",
      fetchedAt: now,
    };
  }
  try {
    // allSettled so a RAWS failure doesn't throw away good ECONet data
    const settled = await Promise.allSettled([
      cloudsNetwork(hash, "ECONET", "temp2m,rh2m,windspeed10m,precip1m").catch(
        () => cloudsNetwork(hash, "ECONET", "temp2m,precip1m"),
      ),
      cloudsNetwork(
        hash,
        "RAWS",
        "temp2m,windspeed10m,fuelmoisture,precip1m",
      ).catch(() => cloudsNetwork(hash, "RAWS", "temp2m,precip1m")),
    ]);
    const val = (i: number) =>
      settled[i].status === "fulfilled"
        ? (
            settled[i] as PromiseFulfilledResult<
              GeoJSON.Feature<GeoJSON.Point, CloudsFeatureProps>[]
            >
          ).value
        : [];
    const econet = val(0);
    const raws = val(1);
    if (settled.every((s) => s.status === "rejected")) {
      const why = (settled[0] as PromiseRejectedResult).reason;
      throw new Error(String(why));
    }
    const feats: NCPointFC["features"] = [];
    for (const [net, list] of [
      ["ECONet", econet],
      ["RAWS", raws],
    ] as const) {
      for (const f of list) {
        const [lon, lat] = f.geometry.coordinates;
        if (!Number.isFinite(lon) || !Number.isFinite(lat) || !inNC(lon, lat))
          continue;
        const p = f.properties ?? {};
        const name =
          strField(p, "name", "location_name", "location", "station", "loc") ??
          "Station";
        const temp = numField(
          p,
          "temp2m",
          "temperature",
          "airtemp1m",
          "airtemp",
        );
        const wind = numField(
          p,
          "windspeed10m",
          "windspeed2m",
          "windspeed",
          "wind",
        );
        const rain = numField(p, "precip1m", "precip", "rain");
        const fuel = numField(p, "fuelmoisture", "fuel_moisture", "fm10");
        const bits: string[] = [];
        if (temp != null) bits.push(`${temp.toFixed(0)}°F`);
        if (wind != null) bits.push(`wind ${wind.toFixed(0)} mph`);
        if (rain != null && rain > 0) bits.push(`rain ${rain.toFixed(2)}"`);
        if (fuel != null) bits.push(`fuel ${fuel.toFixed(0)}%`);
        // fire-weather flag: RAWS with low fuel moisture + wind
        const fireRisk =
          fuel != null && fuel <= 8 && (wind == null || wind >= 10);
        feats.push({
          type: "Feature",
          geometry: { type: "Point", coordinates: [lon, lat] },
          properties: {
            id: `clouds-${net}-${name}`.replace(/\s+/g, "_"),
            layer: "climate",
            title: `${name}`,
            detail: `${net}${bits.length ? " · " + bits.join(" · ") : " · reporting"}`,
            severity: fireRisk ? 2 : 0,
            value: bits[0] ?? "reporting",
            category:
              net === "RAWS" ? "Fire-weather station" : "Research station",
          },
        });
      }
    }
    return {
      data: { type: "FeatureCollection", features: feats },
      stale: false,
      source: `CLOUDS API · ${feats.length} stations`,
      fetchedAt: now,
      headline: `${feats.length} reporting`,
    };
  } catch (e) {
    return {
      data: emptyPts(),
      stale: false,
      disabled: true,
      reason: `CLOUDS request failed (${String(e).slice(0, 80)}). Check the key at api.climate.ncsu.edu.`,
      source: "CLOUDS API · error",
      fetchedAt: now,
    };
  }
}

// keyed by the CLOUDS hash so pasting a new key re-fetches instead of serving
// the cached "not configured" result; keyless callers share one cache entry
export const ncClimate = () =>
  memoFeed(`climate:${getSetting("cloudsKey") ?? ""}`, _ncClimate);

// --------------------------------------------------------------------------- //
// E7. USGS streamflow, NC statewide, from the USGS Water Data OGC API
// (api.waterdata.usgs.gov). Legacy NWIS WaterServices was answering 503 by
// Sept 2026 and is decommissioned in Q1 2027. Discharge (00060) + gage height
// (00065). Gage height is stage above the gauge's own datum, not NAVD88.
// The pipeline server composes the NC join (`/feed/usgs_water`); the direct
// path does the same three keyless, CORS-enabled calls in the browser.
// --------------------------------------------------------------------------- //
const USGS_OGC = "https://api.waterdata.usgs.gov/ogcapi/v1/collections";
const USGS_FRESH_MS = 48 * 3600 * 1000;

interface UsgsGaugeProps {
  id: string;
  site_no: string;
  name: string;
  discharge_cfs: number | null;
  gage_height_ft: number | null;
  observed_utc: string;
  url: string;
}

type UsgsGauge = { props: UsgsGaugeProps; ll: [number, number] };

async function usgsDirect(): Promise<UsgsGauge[]> {
  const [w, s, e, n] = NC_BBOX;
  const get = async (u: string) => {
    const r = await fetch(u, { signal: AbortSignal.timeout(20000) });
    if (!r.ok) throw new Error(String(r.status));
    return (await r.json()) as {
      features?: {
        id?: string;
        geometry?: { coordinates: [number, number] };
        properties: Record<string, string | null>;
      }[];
    };
  };
  const latest = (p: string) =>
    get(
      `${USGS_OGC}/latest-continuous/items?f=json&limit=10000&bbox=${w},${s},${e},${n}&parameter_code=${p}`,
    );
  const [sites, q, h] = await Promise.all([
    get(
      `${USGS_OGC}/monitoring-locations/items?f=json&limit=10000&state_code=37&site_type_code=ST&properties=monitoring_location_name`,
    ),
    latest("00060"),
    latest("00065"),
  ]);
  const meta = new Map<string, { name: string; lon: number; lat: number }>();
  for (const f of sites.features ?? []) {
    if (!f.id || !f.geometry) continue;
    const [lon, lat] = f.geometry.coordinates;
    meta.set(f.id, {
      name: f.properties.monitoring_location_name ?? f.id,
      lon,
      lat,
    });
  }
  const now = Date.now();
  const rec = new Map<string, UsgsGauge>();
  const fold = (fc: Awaited<ReturnType<typeof get>>, key: "q" | "h") => {
    for (const f of fc.features ?? []) {
      const p = f.properties;
      const sid = p.monitoring_location_id ?? "";
      const m = meta.get(sid);
      const t = Date.parse(p.time ?? "");
      const v = Number(p.value);
      if (!m || !Number.isFinite(t) || now - t > USGS_FRESH_MS) continue;
      if (!Number.isFinite(v)) continue;
      let g = rec.get(sid);
      if (!g) {
        g = {
          ll: [m.lon, m.lat],
          props: {
            id: sid,
            site_no: sid.replace(/^USGS-/, ""),
            name: m.name,
            discharge_cfs: null,
            gage_height_ft: null,
            observed_utc: new Date(t).toISOString(),
            url: `https://waterdata.usgs.gov/monitoring-location/${sid}/`,
          },
        };
        rec.set(sid, g);
      }
      if (key === "q") g.props.discharge_cfs = v;
      else g.props.gage_height_ft = v;
      if (t > Date.parse(g.props.observed_utc))
        g.props.observed_utc = new Date(t).toISOString();
    }
  };
  fold(q, "q");
  fold(h, "h");
  return [...rec.values()];
}

async function _ncStreamflow(): Promise<NCResult<NCPointFC>> {
  const now = Date.now();
  try {
    let gauges: UsgsGauge[] = [];
    let viaServer = false;
    if (API_URL) {
      try {
        const r = await fetch(`${API_URL}/feed/usgs_water`, {
          signal: AbortSignal.timeout(26000),
        });
        const fc = (await r.json()) as {
          features?: {
            geometry: { coordinates: [number, number] };
            properties: UsgsGaugeProps;
          }[];
        };
        if (fc.features?.length) {
          gauges = fc.features.map((f) => ({
            props: f.properties,
            ll: f.geometry.coordinates,
          }));
          viaServer = true;
        }
      } catch {
        /* fall through to the direct path */
      }
    }
    if (!viaServer) {
      gauges = await usgsDirect();
    }
    if (!gauges.length) throw new Error("no USGS gauges reporting"); // → committed snapshot
    const feats: NCPointFC["features"] = gauges.map(({ props: s, ll }) => {
      const bits: string[] = [];
      if (s.discharge_cfs != null)
        bits.push(`${s.discharge_cfs.toLocaleString()} ft³/s`);
      if (s.gage_height_ft != null)
        bits.push(`stage ${s.gage_height_ft.toFixed(1)} ft`);
      return {
        type: "Feature",
        geometry: { type: "Point", coordinates: ll },
        properties: {
          id: `nwis-${s.site_no}`,
          layer: "flow",
          title: s.name,
          detail: `USGS ${s.site_no} · ${bits.join(" · ")}`,
          severity: 0, // informational; NWPS carries the flood-category signal
          value: bits[0] ?? "reporting",
          category: "Streamgage",
          url: s.url,
          time: Date.parse(s.observed_utc) || null,
        },
      };
    });
    return {
      data: { type: "FeatureCollection", features: feats },
      stale: false,
      source: `USGS Water Data API · ${feats.length} gages`,
      fetchedAt: now,
      headline: `${feats.length} gages reporting`,
    };
  } catch {
    const data = await snapshot("nwis_snapshot.geojson", emptyPts);
    return {
      data,
      stale: true,
      source: "USGS Water Data · cached snapshot",
      fetchedAt: now,
      headline: data.features.length
        ? `${data.features.length} gages (cached)`
        : undefined,
    };
  }
}

export const ncStreamflow = () => memoFeed("streamflow", _ncStreamflow);

// --------------------------------------------------------------------------- //
// E8. NASA FIRMS active-fire hotspots, clipped to NC. Needs a free map key
// (same key as the global layer; paste under Layers → key, or VITE_FIRMS_KEY).
// --------------------------------------------------------------------------- //
async function _ncFires(): Promise<NCResult<NCPointFC>> {
  const now = Date.now();
  // the server reads FIRMS's keyless 24 h files (NOAA-20 and NOAA-21 VIIRS)
  if (API_URL) {
    try {
      const r = await fetch(`${API_URL}/feed/fires`, { signal: AbortSignal.timeout(30000) });
      if (r.ok && !r.headers.get("X-Stale")) {
        const data = (await r.json()) as NCPointFC;
        if (Array.isArray(data.features)) {
          const n = data.features.length;
          return {
            data,
            stale: false,
            disabled: n === 0,
            reason: n === 0 ? "No fire detections in or near NC in the past 24 hours." : undefined,
            source: "NASA FIRMS · VIIRS, past 24 h",
            fetchedAt: now,
            headline: n ? `${n} in past 24 h` : undefined,
          };
        }
      }
    } catch {
      /* fall through to the browser key path */
    }
  }
  const key = getSetting("firmsKey") || import.meta.env.VITE_FIRMS_KEY;
  if (!key) {
    return {
      data: emptyPts(),
      stale: false,
      disabled: true,
      reason:
        "Add a free NASA FIRMS map key (key icon below) for near-real-time active-fire detections over North Carolina, the mountains and the sandhills both carry real wildfire risk.",
      source: "NASA FIRMS · not configured",
      fetchedAt: now,
    };
  }
  const [w, s, e, n] = NC_BBOX;
  const url = `https://firms.modaps.eosdis.nasa.gov/api/area/csv/${key}/VIIRS_SNPP_NRT/${w},${s},${e},${n}/1`;
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(12000) });
    if (!r.ok) throw new Error(String(r.status));
    const text = (await r.text()).trim();
    const lines = text.split("\n").filter(Boolean);
    const head = lines.shift();
    if (!head) throw new Error("empty FIRMS response");
    const cols = head.split(",");
    const li = cols.indexOf("latitude");
    const lo = cols.indexOf("longitude");
    const fr = cols.indexOf("frp");
    const dt = cols.indexOf("acq_date");
    const feats: NCPointFC["features"] = [];
    for (const line of lines) {
      const c = line.split(",");
      const lon = Number(c[lo]);
      const lat = Number(c[li]);
      if (!Number.isFinite(lon) || !Number.isFinite(lat) || !inNC(lon, lat))
        continue;
      const frp = Number(c[fr]) || 0;
      feats.push({
        type: "Feature",
        geometry: { type: "Point", coordinates: [lon, lat] },
        properties: {
          id: `firms-${lat.toFixed(4)}-${lon.toFixed(4)}-${c[dt] ?? ""}`,
          layer: "fire",
          title: `Active fire · FRP ${frp.toFixed(0)} MW`,
          detail: `VIIRS 375 m detection, ${c[dt] ?? "past 24 h"}`,
          severity: frp >= 50 ? 3 : frp >= 15 ? 2 : 1,
          value: `${frp.toFixed(0)} MW`,
          category: "VIIRS hotspot",
        },
      });
    }
    return {
      data: { type: "FeatureCollection", features: feats },
      stale: false,
      disabled: feats.length === 0,
      reason:
        feats.length === 0
          ? "No active-fire detections in NC in the past 24 h."
          : undefined,
      source: `NASA FIRMS · ${feats.length} detections`,
      fetchedAt: now,
      headline: feats.length ? `${feats.length} in past 24 h` : undefined,
    };
  } catch (err) {
    return {
      data: emptyPts(),
      stale: false,
      disabled: true,
      reason: `FIRMS request failed (${String(err).slice(0, 60)}). Check the key.`,
      source: "NASA FIRMS · error",
      fetchedAt: now,
    };
  }
}

// keyed by the FIRMS key so pasting one re-fetches; shared entry when keyless
export const ncFires = () =>
  memoFeed(
    `fires:${getSetting("firmsKey") || import.meta.env.VITE_FIRMS_KEY || ""}`,
    _ncFires,
  );

// --------------------------------------------------------------------------- //
// Live watch floor (server-composed, no browser access to the upstreams):
// WPC excessive rainfall outlook, FAA flight restrictions, aircraft, cameras.
// --------------------------------------------------------------------------- //
async function serverFeed<T extends { features: unknown[] }>(name: string): Promise<T | null> {
  if (!API_URL) return null;
  try {
    const r = await fetch(`${API_URL}/feed/${name}`, { signal: AbortSignal.timeout(30000) });
    if (!r.ok || r.headers.get("X-Stale")) return null;
    const d = (await r.json()) as T;
    return Array.isArray(d.features) ? d : null;
  } catch {
    return null;
  }
}

async function _ncEro(): Promise<NCResult<NCGeomFC>> {
  const now = Date.now();
  const d = await serverFeed<NCGeomFC>("ero");
  if (!d)
    return {
      data: emptyGeom(),
      stale: false,
      disabled: true,
      reason: "Needs the NC Recon server for the Weather Prediction Center outlook.",
      source: "NOAA WPC · unavailable",
      fetchedAt: now,
    };
  const days = new Set(d.features.map((f) => f.properties.day));
  const top = d.features.reduce<NCGeomFC["features"][number] | null>(
    (m, f) => (!m || f.properties.severity > m.properties.severity ? f : m),
    null,
  );
  return {
    data: d,
    stale: false,
    disabled: d.features.length === 0,
    reason: d.features.length === 0 ? "No excessive rainfall risk over NC in days 1 to 3." : undefined,
    source: "NOAA WPC · excessive rainfall outlook",
    fetchedAt: now,
    headline: d.features.length
      ? `${top?.properties.category ?? "Some"} risk, ${days.size} day${days.size > 1 ? "s" : ""}`
      : undefined,
  };
}
export const ncEro = () => memoFeed("ero", _ncEro);

async function _ncTfr(): Promise<NCResult<NCGeomFC>> {
  const now = Date.now();
  const d = await serverFeed<NCGeomFC>("tfr");
  if (!d)
    return {
      data: emptyGeom(),
      stale: false,
      disabled: true,
      reason: "Needs the NC Recon server for the FAA flight restriction list.",
      source: "FAA TFR · unavailable",
      fetchedAt: now,
    };
  return {
    data: d,
    stale: false,
    disabled: d.features.length === 0,
    reason: d.features.length === 0 ? "No temporary flight restrictions over NC now." : undefined,
    source: "FAA · temporary flight restrictions",
    fetchedAt: now,
    headline: d.features.length ? `${d.features.length} active` : undefined,
  };
}
export const ncTfr = () => memoFeed("tfr", _ncTfr);

export type AircraftFC = NCPointFC & { helicopters?: number; emergencies?: number; radius_nm?: number };

/** Aircraft within `nm` of a point (server relay of adsb.lol, cached ~12 s). */
export async function ncAircraft(lon: number, lat: number, nm: number): Promise<AircraftFC | null> {
  if (!API_URL) return null;
  try {
    const q = `lat=${lat.toFixed(3)}&lon=${lon.toFixed(3)}&nm=${Math.round(nm)}`;
    const r = await fetch(`${API_URL}/feed/aircraft?${q}`, { signal: AbortSignal.timeout(15000) });
    if (!r.ok || r.headers.get("X-Stale")) return null;
    const d = (await r.json()) as AircraftFC;
    return Array.isArray(d.features) ? d : null;
  } catch {
    return null;
  }
}

/** A DriveNC camera still for a camera feature id ("camera-4020"), through the
 * server when there is one. `bust` changes the URL so the image refreshes. */
export function cameraStillUrl(featureId: string, bust = 0): string | null {
  const m = /(\d{1,7})$/.exec(featureId);
  if (!m) return null;
  const q = bust ? `?t=${bust}` : "";
  return API_URL ? `${API_URL}/feed/camera/${m[1]}.jpg${q}` : `https://www.drivenc.gov/map/Cctv/${m[1]}${q}`;
}

// --------------------------------------------------------------------------- //
// E9. OpenFEMA federally-declared disasters in NC. Open, keyless, CORS-enabled.
// This is the "history" layer: what has actually happened to North Carolina.
// --------------------------------------------------------------------------- //
export interface FemaDeclaration {
  disasterNumber: number;
  declarationTitle: string;
  incidentType: string;
  declarationDate: string;
  fyDeclared: number;
  incidentBeginDate: string | null;
  /** DR = major disaster, EM = emergency, FM = fire management */
  declarationType?: string;
}

export interface NCHistory {
  total: number;
  sinceYear: number;
  byType: { type: string; count: number }[];
  recent: FemaDeclaration[];
  /** every deduped NC declaration, newest first - feeds the history timeline */
  all: FemaDeclaration[];
  stale: boolean;
  source: string;
  fetchedAt: number;
}

// one row per (disaster, county, program). NC has ~8k rows lifetime, so pull a
// wide page and dedupe by disasterNumber client-side. $top max is 10000.
const FEMA_SINCE_YEAR = 1990;
const FEMA_URL =
  "https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries" +
  `?$filter=state%20eq%20%27NC%27%20and%20fyDeclared%20ge%20${FEMA_SINCE_YEAR}` +
  "&$orderby=declarationDate%20desc&$select=disasterNumber,declarationTitle," +
  "incidentType,declarationDate,fyDeclared,incidentBeginDate,declarationType&$top=10000";

const titleCase = (s: string) =>
  s.toLowerCase().replace(/\b([a-z])/g, (_, c: string) => c.toUpperCase());

/** dedupe raw rows (one per disaster/county/program) to one per disasterNumber */
function dedupeFema(rows: FemaDeclaration[]): FemaDeclaration[] {
  const seen = new Set<number>();
  const uniq: FemaDeclaration[] = [];
  for (const d of rows) {
    if (seen.has(d.disasterNumber)) continue;
    seen.add(d.disasterNumber);
    uniq.push({ ...d, declarationTitle: titleCase(d.declarationTitle || "") });
  }
  return uniq;
}

function femaFromRows(
  rows: FemaDeclaration[],
  stale: boolean,
  source: string,
): NCHistory {
  const uniq = dedupeFema(rows);
  const counts = new Map<string, number>();
  for (const d of uniq)
    counts.set(d.incidentType, (counts.get(d.incidentType) ?? 0) + 1);
  return {
    total: uniq.length,
    sinceYear: FEMA_SINCE_YEAR,
    byType: [...counts.entries()]
      .map(([type, count]) => ({ type, count }))
      .sort((a, b) => b.count - a.count),
    recent: uniq.slice(0, 6),
    all: uniq,
    stale,
    source,
    fetchedAt: Date.now(),
  };
}

async function _ncFemaHistory(): Promise<NCHistory> {
  try {
    const r = await fetch(FEMA_URL, { signal: AbortSignal.timeout(15000) });
    if (!r.ok) throw new Error(String(r.status));
    const raw = (await r.json()) as {
      DisasterDeclarationsSummaries?: FemaDeclaration[];
    };
    return femaFromRows(
      raw.DisasterDeclarationsSummaries ?? [],
      false,
      "OpenFEMA · Disaster Declarations",
    );
  } catch {
    // committed offline copy, same shape as the API rows
    const rows = await snapshot<FemaDeclaration[]>(
      "fema_history_snapshot.json",
      () => [],
    );
    if (rows.length)
      return femaFromRows(rows, true, "OpenFEMA · cached snapshot");
    return {
      total: 0,
      sinceYear: FEMA_SINCE_YEAR,
      byType: [],
      recent: [],
      all: [],
      stale: true,
      source: "OpenFEMA · unavailable",
      fetchedAt: Date.now(),
    };
  }
}
export const ncFemaHistory = () => memoFeed("fema", _ncFemaHistory);



// --------------------------------------------------------------------------- //
// helpers
// --------------------------------------------------------------------------- //
function headlineFor(feats: NCPointFC["features"]): string {
  const elevated = feats.filter((f) => f.properties.severity >= 2).length;
  const watch = feats.filter((f) => f.properties.severity === 1).length;
  if (elevated) return `${elevated} at moderate flood or above`;
  if (watch) return `${watch} near or at minor flood`;
  const live = feats.filter((f) => f.properties.severity >= 0).length;
  return `${live} gauges below flood stage`;
}

function alertHeadline(feats: NCGeomFC["features"]): string {
  if (!feats.length) return "none active";
  const top = feats.filter((f) => f.properties.severity >= 3).length;
  return top
    ? `${feats.length} active · ${top} severe`
    : `${feats.length} active`;
}

/** severity → palette (shared with the dashboard legend) */
export const NC_SEV_COLOR: Record<number, [number, number, number]> = {
  [-1]: [90, 102, 115], // offline
  0: [90, 124, 134], // normal (meter)
  1: [245, 215, 110], // watch (dmg0)
  2: [232, 137, 74], // elevated (dmg1)
  3: [209, 73, 91], // severe (dmg2)
};
export const NC_SEV_LABEL = [
  "offline",
  "normal",
  "watch",
  "elevated",
  "severe",
];
