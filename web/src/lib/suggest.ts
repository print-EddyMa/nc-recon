/**
 * Recent-event suggestions (GET /ops/suggestions, pipeline/.../collect/incidents.py)
 * and the event types a new assessment starts from.
 */
import { API_URL } from "./catalog";

export interface Suggestion {
  kind: "reports" | "declaration" | "imagery" | "news";
  hazard: string;
  hazards?: string[];
  title: string;
  detail?: string;
  remark?: string;
  /** latest report, incident begin or publication date (YYYY-MM-DD) */
  date: string;
  begin?: string;
  declared?: string;
  lon?: number;
  lat?: number;
  county?: string | null;
  count?: number;
  score?: number;
  source: string;
  url?: string;
  outlet?: string;
  disaster_number?: number;
  declaration_type?: string;
  eri_prefix?: string;
}

export interface Suggestions {
  state: string;
  generated_utc: string | null;
  refreshing?: boolean;
  sources: { name: string; ok: boolean; n?: number; error?: string }[];
  reports: Suggestion[];
  declarations: Suggestion[];
  imagery: Suggestion[];
  news: Suggestion[];
}

export async function loadSuggestions(): Promise<Suggestions> {
  const r = await fetch(`${API_URL}/ops/suggestions?state=NC`, { signal: AbortSignal.timeout(60_000) });
  if (!r.ok) throw new Error(`suggestions: ${r.status}`);
  return (await r.json()) as Suggestions;
}

/** What happened: the choice a new assessment starts from. `hazards` are the
 * ids in config/hazards.yaml that decide which evidence the engine uses. */
export const EVENT_TYPES = [
  { id: "hurricane", label: "Hurricane or tropical storm", hazards: ["wind", "riverine_flood", "coastal_surge"] },
  { id: "river", label: "River flooding", hazards: ["riverine_flood"] },
  { id: "flash", label: "Flash flooding", hazards: ["flash_flood"] },
  { id: "tornado", label: "Tornado", hazards: ["tornado"] },
  { id: "wind", label: "Wind or severe storm", hazards: ["wind"] },
  { id: "coastal", label: "Coastal storm or surge", hazards: ["coastal_surge", "wind"] },
  { id: "landslide", label: "Landslide", hazards: ["landslide"] },
  { id: "wildfire", label: "Wildfire", hazards: ["wildfire"] },
] as const;
export type EventTypeId = (typeof EVENT_TYPES)[number]["id"];

const BY_HAZARD: Record<string, EventTypeId> = {
  riverine_flood: "river",
  flash_flood: "flash",
  tornado: "tornado",
  wind: "wind",
  coastal_surge: "coastal",
  landslide: "landslide",
  wildfire: "wildfire",
};

export function typeOf(s: { hazard?: string; title?: string; eri_prefix?: string }): EventTypeId {
  const t = `${s.title ?? ""} ${s.eri_prefix ?? ""}`.toLowerCase();
  if (/hurricane|tropical/.test(t)) return "hurricane";
  return BY_HAZARD[s.hazard ?? ""] ?? "wind";
}

export const HAZARD_DOT: Record<string, string> = {
  tornado: "#C2410C",
  flash_flood: "#2563EB",
  riverine_flood: "#1D4ED8",
  coastal_surge: "#0E7490",
  wind: "#A16207",
  landslide: "#7C2D12",
  wildfire: "#DC2626",
  winter: "#64748B",
  other: "#6B7280",
};

/** What a suggestion fills in when "Assess" is pressed. */
export interface AssessPrefill {
  /** left out when only the place is known */
  type?: EventTypeId;
  name: string;
  place: string;
  date: string;
  lon?: number;
  lat?: number;
  disaster_number?: number;
  eri_prefix?: string;
}

const MONTH = (d: string) =>
  d ? new Date(`${d}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", year: "numeric", timeZone: "UTC" }) : "";

/** A NOAA flight that started within two weeks of the incident. */
function flightFor(date: string, imagery: Suggestion[]): string | undefined {
  const t = Date.parse(date);
  if (!Number.isFinite(t)) return undefined;
  return imagery.find((f) => {
    const b = Date.parse(f.begin ?? f.date);
    return Number.isFinite(b) && b >= t - 2 * 86400e3 && b <= t + 14 * 86400e3;
  })?.eri_prefix;
}

export function prefillFrom(s: Suggestion, imagery: Suggestion[]): AssessPrefill {
  const type = typeOf(s);
  const label = EVENT_TYPES.find((e) => e.id === type)!.label;
  const date = s.begin ?? s.date;
  if (s.kind === "declaration")
    return { type, name: s.title, place: "", date, disaster_number: s.disaster_number, eri_prefix: flightFor(date, imagery) };
  if (s.kind === "imagery")
    return { type, name: s.title.replace(/^NOAA imagery: /, ""), place: "", date, lon: s.lon, lat: s.lat, eri_prefix: s.eri_prefix };
  const where = s.county ? `${s.county} County` : "North Carolina";
  return {
    type,
    name: `${label}, ${where}, ${MONTH(date)}`,
    place: s.county ?? "",
    date,
    lon: s.lon,
    lat: s.lat,
    eri_prefix: flightFor(date, imagery),
  };
}

// --- opening the form ------------------------------------------------------ //
let pending: AssessPrefill | null = null;
let opened = 0;
/** what the open form starts from, and a number that changes with each request */
export const pendingAssess = () => ({ p: pending, n: opened });
/** Open the new-assessment form, filled in with what is already known. */
export function startAssess(p: AssessPrefill | null = null) {
  pending = p;
  opened += 1;
  window.location.hash = "#/new";
}

/** The home page hands over a storm someone pressed there. */
export function assessFromHomePage(): boolean {
  try {
    const raw = sessionStorage.getItem("ncr:assess");
    if (!raw) return false;
    sessionStorage.removeItem("ncr:assess");
    const x = JSON.parse(raw) as Suggestion;
    if (typeof x?.title !== "string" || typeof x?.hazard !== "string") return false;
    startAssess(prefillFrom(x, []));
    return true;
  } catch {
    return false; // private window, or something else wrote there
  }
}
