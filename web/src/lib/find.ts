/**
 * The one search: what is happening now, past disasters back to 1954, assessed
 * places, counties, towns, coordinates. All of it is matched in the browser as
 * someone types. A street address or a disaster in another state is looked up
 * on the server only when they press Enter.
 */
import { API_URL } from "./catalog";
import { areaTitle, isNC, plainEvent, sevOf } from "./areas";
import { ncAlerts } from "./nc";
import { authHeaders, loadOpsAreas, type OpsAreaSummary } from "./ops";
import { loadSuggestions, prefillFrom, type AssessPrefill, type Suggestions } from "./suggest";
import { centroidOf } from "./geo";

export interface Disaster {
  id: number;
  title: string;
  state: string;
  type: string;
  hazard: string;
  began: string;
  ended: string | null;
  declarations: string[];
  fips: string[];
}
export interface DisasterDetail extends Disaster {
  homes: { inspected: number; affected: number; minor: number; major: number; destroyed: number } | null;
}
export interface CountyRow {
  fips: string;
  name: string;
  lon: number;
  lat: number;
  bbox: [number, number, number, number];
}
export interface TownRow {
  name: string;
  lon: number;
  lat: number;
  fips: string;
}
export type CountyShapes = GeoJSON.FeatureCollection<GeoJSON.Polygon | GeoJSON.MultiPolygon, { fips: string; name: string }>;

/** One shared promise per source; a failure is not remembered. */
function once<T>(fn: () => Promise<T>, ttl = Infinity): (fresh?: boolean) => Promise<T> {
  let hit: { at: number; p: Promise<T> } | null = null;
  return (fresh) => {
    if (!fresh && hit && Date.now() - hit.at < ttl) return hit.p;
    const h = { at: Date.now(), p: fn() };
    hit = h;
    h.p.catch(() => {
      if (hit === h) hit = null;
    });
    return h.p;
  };
}
async function getJSON<T>(url: string, ms = 30_000): Promise<T> {
  const r = await fetch(url, { signal: AbortSignal.timeout(ms), headers: url.startsWith(API_URL || "-") ? authHeaders() : undefined });
  if (!r.ok) throw new Error(String(r.status));
  return (await r.json()) as T;
}
const BASE = import.meta.env.BASE_URL;

export const loadPlaces = once(async () => {
  const d = await getJSON<{
    counties: [string, string, number, number, [number, number, number, number]][];
    places: [string, number, number, string, number][];
  }>(`${BASE}data/nc/places.json`);
  return {
    counties: d.counties.map(([fips, name, lon, lat, bbox]): CountyRow => ({ fips, name, lon, lat, bbox })),
    towns: d.places.map(([name, lon, lat, fips]): TownRow => ({ name, lon, lat, fips })),
  };
});
export const loadCounties = once(() => getJSON<CountyShapes>(`${BASE}data/nc/counties.geojson`));
export const loadDisasters = once(
  () => getJSON<{ disasters: Disaster[] }>(`${API_URL}/ops/disasters`).then((d) => d.disasters),
  10 * 60_000,
);
export const loadDisaster = (id: number) => getJSON<DisasterDetail>(`${API_URL}/ops/disasters/${id}`);
export type StormReports = GeoJSON.FeatureCollection<
  GeoJSON.Point,
  { hazard: string; place: string; county: string; date: string; remark: string }
> & { note?: string };
export const loadStormReports = (id: number) => getJSON<StormReports>(`${API_URL}/ops/disasters/${id}/reports`, 45_000);
export const loadAreasShared = once(loadOpsAreas, 60_000);
export const loadNews = once(loadSuggestions, 5 * 60_000);

// --------------------------------------------------------------------------- //
/** A thing on the map right now that has no page of its own. */
export interface Spot {
  title: string;
  detail?: string;
  source: string;
  coord: [number, number];
  zoom: number;
  url?: string;
  assess?: AssessPrefill;
  /** a DriveNC camera id: the callout shows its live picture */
  camera?: string;
}
export interface Hit {
  key: string;
  /** the word at the right of the row */
  kind: "Now" | "Assessed" | "Past disaster" | "County" | "Town" | "Place";
  title: string;
  sub?: string;
  hash?: string;
  spot?: Spot;
}
interface Entry {
  hit: Hit;
  words: string[];
  extra: string[];
  hazard?: string;
  type?: string;
  bonus: number;
  /** wins ties when what was typed is the whole name */
  name: string;
}

const split = (s: string) => s.toLowerCase().match(/[a-z0-9]+/g) ?? [];
const FILLER = new Set(["the", "in", "of", "and", "a", "at", "near", "nc", "north", "carolina", "disaster", "disasters", "past", "current", "dr", "em", "fm"]);
const HAZARDS: Record<string, RegExp> = {
  flood: /flood|hydrologic/i,
  floods: /flood/i,
  flooding: /flood/i,
  tornado: /tornado/i,
  tornadoes: /tornado/i,
  hurricane: /hurricane|tropical/i,
  hurricanes: /hurricane|tropical/i,
  wind: /wind/i,
  fire: /fire/i,
  fires: /fire/i,
  wildfire: /fire/i,
  wildfires: /fire/i,
  snow: /snow|winter/i,
  ice: /ice|winter/i,
  winter: /snow|ice|winter/i,
  landslide: /landslide|mudslide/i,
  landslides: /landslide|mudslide/i,
  storm: /storm|hurricane|tropical/i,
  storms: /storm|hurricane|tropical/i,
};

/** One letter wrong, missing, extra or swapped. */
function near(a: string, b: string): boolean {
  if (Math.abs(a.length - b.length) > 1) return false;
  let i = 0;
  while (i < a.length && a[i] === b[i]) i++;
  if (a.slice(i + 1) === b.slice(i + 1) || a.slice(i + 1) === b.slice(i) || a.slice(i) === b.slice(i + 1)) return true;
  return a[i] === b[i + 1] && a[i + 1] === b[i] && a.slice(i + 2) === b.slice(i + 2);
}

function score(e: Entry, q: string[], loose: boolean): number {
  let t = 0;
  for (const w of q) {
    const hz = HAZARDS[w];
    if (e.words.includes(w)) t += 4;
    else if (w.length > 1 && e.words.some((x) => x.startsWith(w))) t += 3;
    else if (hz && hz.test(`${e.hazard} ${e.type}`)) t += 2.5;
    // a flood search should still find the hurricanes that did the flooding
    else if (hz && w.startsWith("flood") && /hurricane|tropical/i.test(e.type ?? "")) t += 1;
    else if (e.extra.includes(w)) t += 2;
    else if (w.length > 3 && e.extra.some((x) => x.startsWith(w))) t += 1.5;
    else if (loose && w.length > 4 && e.words.some((x) => near(w, x))) t += 1.5;
    else return 0;
  }
  return t / q.length + e.bonus;
}

const year = (iso: string) => iso.slice(0, 4);
const monthYear = (iso: string) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", year: "numeric", timeZone: "UTC" });

export const disasterHit = (d: Disaster): Hit => ({
  key: `d${d.state}${d.id}`,
  kind: "Past disaster",
  title: d.title,
  sub: [monthYear(d.began), d.state === "NC" ? "" : d.state, d.declarations[0]].filter(Boolean).join(" · "),
  hash: `#/disaster/${d.id}`,
});
export const placeHash = (lon: number, lat: number, name = "") =>
  `#/at/${lat.toFixed(5)},${lon.toFixed(5)}${name ? `/${encodeURIComponent(name)}` : ""}`;

const areaHit = (a: OpsAreaSummary): Hit => ({
  key: `a${a.id}`,
  kind: "Assessed",
  title: areaTitle(a.id, a.aoi.name),
  sub: `${plainEvent(a.event?.name ?? "")} · ~${Math.round(sevOf(a)).toLocaleString()} Major or Destroyed`,
  hash: `#/ops/${a.id}`,
});

export interface FindIndex {
  entries: Entry[];
  /** shown before anything is typed */
  start: Hit[];
}

/** Everything that can be searched without asking a server. Sources that are
 * down leave their results out; the rest still work. */
export async function buildIndex(live: boolean): Promise<FindIndex> {
  const none = <T,>(v: T) => () => v;
  const [places, disasters, areas, sug, alerts] = await Promise.all([
    loadPlaces().catch(none({ counties: [], towns: [] } as { counties: CountyRow[]; towns: TownRow[] })),
    loadDisasters().catch(none([] as Disaster[])),
    loadAreasShared().catch(none([] as OpsAreaSummary[])),
    live ? loadNews().catch(none(null as Suggestions | null)) : null,
    live ? ncAlerts().catch(none(null)) : null,
  ]);
  const county = new Map(places.counties.map((c) => [c.fips, c.name]));
  const entries: Entry[] = [];
  const now: Hit[] = [];

  const seen = new Set<string>();
  for (const f of alerts?.data.features ?? []) {
    const { title, detail = "", severity, url } = f.properties;
    const [where, until] = detail.split(" · until ");
    const c = centroidOf(f.geometry);
    if (!c || seen.has(title + detail)) continue;
    seen.add(title + detail);
    const hit: Hit = {
      key: `n${f.properties.id}`,
      kind: "Now",
      title,
      sub: where,
      spot: { title, detail: `${where}${until ? `. Until ${until}.` : ""}`, source: "National Weather Service", coord: c, zoom: 8, url },
    };
    entries.push({ hit, name: title.toLowerCase(), words: split(title), extra: split(where), hazard: title, bonus: 1 + severity / 10 });
    if (now.length < 3) now.push(hit);
  }
  for (const x of sug?.reports ?? []) {
    if (x.lon == null || x.lat == null) continue;
    const hit: Hit = {
      key: `r${x.title}${x.date}`,
      kind: "Now",
      title: x.title,
      sub: x.detail,
      spot: { title: x.title, detail: x.remark || x.detail, source: x.source, coord: [x.lon, x.lat], zoom: 9.5, assess: prefillFrom(x, sug?.imagery ?? []) },
    };
    entries.push({ hit, name: x.title.toLowerCase(), words: split(x.title), extra: split(`${x.detail} ${x.date.slice(0, 4)}`), hazard: x.hazard, bonus: 0.9 });
    if (now.length < 5) now.push(hit);
  }
  for (const a of areas) {
    const hit = areaHit(a);
    const ev = plainEvent(a.event?.name ?? "");
    entries.push({
      hit,
      name: hit.title.toLowerCase(),
      words: split(hit.title),
      extra: split(`${a.aoi.county ?? ""} ${ev} ${(a.event?.declarations ?? []).join(" ")} ${a.event?.incident_begin?.slice(0, 4) ?? ""}`),
      bonus: 1.2,
    });
  }
  for (const d of disasters) {
    entries.push({
      hit: disasterHit(d),
      name: d.title.toLowerCase(),
      words: [...split(d.title), year(d.began), ...split(d.declarations.join(" ")).filter((w) => /^\d+$/.test(w))],
      extra: d.fips.flatMap((f) => split(county.get(f) ?? "")),
      hazard: d.hazard,
      type: d.type,
      bonus: (Number(year(d.began)) - 1950) / 100 + d.fips.length / 1000,
    });
  }
  for (const c of places.counties)
    entries.push({
      hit: { key: `c${c.fips}`, kind: "County", title: `${c.name} County`, hash: `#/in/${c.fips}` },
      name: c.name.toLowerCase(),
      words: [...split(c.name), "county"],
      extra: [],
      bonus: 1,
    });
  for (const t of places.towns)
    entries.push({
      hit: { key: `t${t.name}${t.fips}`, kind: "Town", title: t.name, sub: `${county.get(t.fips) ?? ""} County`, hash: placeHash(t.lon, t.lat, t.name) },
      name: t.name.toLowerCase(),
      words: split(t.name),
      extra: split(county.get(t.fips) ?? ""),
      bonus: 0.3,
    });
  const worst = areas.filter(isNC).sort((a, b) => sevOf(b) - sevOf(a)).slice(0, 3).map(areaHit);
  // one of each kind of thing that can be looked up
  const lately = [...disasters].sort((a, b) => b.began.localeCompare(a.began)).slice(0, 3).map(disasterHit);
  return { entries, start: [...now.slice(0, 2), ...lately, ...worst] };
}

const COORDS = /^\s*(-?\d{1,2}(?:\.\d+)?)\s*°?\s*N?\s*[, ]\s*(-?\d{2,3}(?:\.\d+)?)\s*°?\s*W?\s*$/i;
/** "35.68, -82.01", in either sign convention for a western longitude */
export function readCoords(q: string): Hit | null {
  const m = COORDS.exec(q);
  if (!m) return null;
  const lat = Number(m[1]);
  const lon = -Math.abs(Number(m[2]));
  if (lat < 17 || lat > 72 || lon < -180 || lon > -64) return null;
  return { key: "xy", kind: "Place", title: `${lat.toFixed(4)}, ${lon.toFixed(4)}`, hash: placeHash(lon, lat) };
}

/** It starts with a house number, or it is a US National Grid reference. */
export const looksLikeAddress = (q: string) =>
  /^\s*\d+\s+[a-z]{2,}/i.test(q) || /^\s*\d{1,2}\s*[c-x]\s*[a-z]{2}\s*[\d ]{4,}$/i.test(q);

export function findLocal(ix: FindIndex | null, q: string, limit = 8): Hit[] {
  const xy = readCoords(q);
  if (xy) return [xy];
  if (!ix) return [];
  const all = split(q);
  if (!all.length) return ix.start;
  const words = all.filter((w) => !FILLER.has(w));
  const use = words.length ? words : all;
  const phrase = use.join(" ");
  const run = (loose: boolean) =>
    ix.entries
      .map((e) => {
        const s = score(e, use, loose);
        return { e, s: s && (e.name === phrase || `${e.name} county` === phrase) ? s + 2 : s };
      })
      .filter((x) => x.s > 0)
      .sort((a, b) => b.s - a.s);
  let rows = run(false);
  if (!rows.length) rows = run(true);
  // no one kind fills the list while another has something to say
  const per = new Map<string, number>();
  const out: Hit[] = [];
  const rest: Hit[] = [];
  for (const { e } of rows) {
    const n = (per.get(e.hit.kind) ?? 0) + 1;
    per.set(e.hit.kind, n);
    (n <= 4 ? out : rest).push(e.hit);
  }
  return [...out, ...rest].slice(0, limit);
}

/** On Enter: a street address or place (OpenStreetMap, asked by our server) and
 * disasters anywhere in the country. */
export async function findRemote(q: string): Promise<Hit[]> {
  const enc = encodeURIComponent(q.trim());
  const [geo, dis] = await Promise.allSettled([
    getJSON<{ results: { label: string; lon: number; lat: number }[] }>(`${API_URL}/ops/geocode?q=${enc}`, 20_000),
    looksLikeAddress(q) ? Promise.resolve({ disasters: [] as Disaster[] }) : getJSON<{ disasters: Disaster[] }>(`${API_URL}/ops/disasters?q=${enc}`),
  ]);
  if (geo.status === "rejected" && dis.status === "rejected") throw new Error("The search is not answering. Try again in a minute.");
  const d = dis.status === "fulfilled" ? dis.value.disasters.map(disasterHit) : [];
  const g = (geo.status === "fulfilled" ? geo.value.results : []).map((p): Hit => {
    const [first, ...more] = p.label.split(", ");
    return { key: `g${p.lon},${p.lat}`, kind: "Place", title: first, sub: more.join(", "), hash: placeHash(p.lon, p.lat, p.label) };
  });
  return [...d.slice(0, 4), ...g];
}
