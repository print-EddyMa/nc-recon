/* County system client: who am I, field reports (with an offline outbox),
 * the county baseline, recovery tracking and team keys. Server side:
 * pipeline/src/terratriage/ops/county_api.py. */
import { API_URL } from "./catalog";
import { authHeaders, FEMA, type FemaClass } from "./ops";

export type Level = FemaClass | "cannot_tell";
export const LEVELS: Level[] = [...FEMA, "cannot_tell"];
export const LEVEL_LABEL: Record<Level, string> = {
  no_damage: "No damage",
  affected: "Affected",
  minor: "Minor",
  major: "Major",
  destroyed: "Destroyed",
  cannot_tell: "Can't tell",
};

export type Role = "admin" | "inspector" | "viewer";
export interface Me {
  name: string;
  role: Role;
  key_id: string | null;
  /** the server needs no key (NCR_OPEN_ACCESS) */
  open?: boolean;
  /** a real key is in use (not an anonymous visitor on an open server) */
  keyed?: boolean;
}

async function detail(r: Response, fallback: string): Promise<string> {
  if (r.status === 401) return "Sign in with your NC Recon key (Access key, in the menu)";
  try {
    const j = (await r.json()) as { detail?: unknown };
    if (typeof j.detail === "string") return j.detail;
  } catch {
    /* not JSON */
  }
  return fallback;
}

async function get<T>(path: string): Promise<T> {
  const r = await fetch(`${API_URL}${path}`, { headers: authHeaders(), signal: AbortSignal.timeout(60_000) });
  if (!r.ok) throw new Error(await detail(r, `${path}: ${r.status}`));
  return (await r.json()) as T;
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(`${API_URL}${path}`, {
    method: "POST",
    headers: { ...authHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(300_000),
  });
  if (!r.ok) throw new Error(await detail(r, `request failed (${r.status})`));
  return (await r.json()) as T;
}

export const loadMe = () => get<Me>("/ops/me");

const ME = "ncr:me";
/** Who this phone was signed in as when it last had an answer. */
export function savedMe(): Me | null {
  try {
    return JSON.parse(localStorage.getItem(ME) ?? "null") as Me | null;
  } catch {
    return null;
  }
}
/** Who is signed in, for the field page. Without signal, or with the server
 * down, a crew keeps working as before: only the server's own "no" (401 or
 * 403) signs a phone out. What it may send is still decided by the server. */
export async function loadMeInField(): Promise<Me | "none"> {
  let r: Response | null = null;
  try {
    r = await fetch(`${API_URL}/ops/me`, { headers: authHeaders(), signal: AbortSignal.timeout(10_000) });
  } catch {
    /* no signal */
  }
  if (r?.status === 401 || r?.status === 403) {
    localStorage.removeItem(ME);
    return "none";
  }
  if (!r?.ok) return savedMe() ?? { name: "", role: "inspector", key_id: null };
  const me = (await r.json().catch(() => null)) as Me | null;
  if (!me?.role) return savedMe() ?? { name: "", role: "inspector", key_id: null }; // a wifi sign-in page, not our server
  try {
    localStorage.setItem(ME, JSON.stringify(me));
  } catch {
    /* a full phone: ask again next time */
  }
  return me;
}

// --------------------------------------------------------------------------- //
// field
// --------------------------------------------------------------------------- //
export interface NearBuilding {
  kind: "assessed" | "baseline";
  area: string | null;
  ncr_id: string | null;
  fd_id: number | null;
  county_fips: string | null;
  lon: number;
  lat: number;
  level: FemaClass | null;
  occupancy: string | null;
  distance_m: number;
}

export interface FieldReport {
  id: string;
  received_utc: string;
  taken_utc: string | null;
  lon: number;
  lat: number;
  accuracy_m: number | null;
  level: Level;
  status: "confirmed" | "unconfirmed" | "unrated";
  source: "inspector" | "resident";
  reporter: string;
  notes: string;
  area: string | null;
  ncr_id: string | null;
  fd_id: number | null;
  county_fips: string | null;
  link_m: number | null;
  remote_level: FemaClass | null;
  reviewed_by?: string;
  ai?: { level: Level; model: string | null } | null;
}

export interface FieldSummary {
  reports: number;
  unconfirmed: number;
  unrated: number;
  buildings: number;
  counts: Record<FemaClass, number>;
  major_or_destroyed: number;
  loss_usd: { low: number; high: number; buildings_valued: number; method: string };
}

export const loadNearby = (lon: number, lat: number) =>
  get<{ buildings: NearBuilding[]; ai: boolean }>(`/ops/field/nearby?lon=${lon}&lat=${lat}&limit=6`);

export function loadReports(q: { area?: string; county?: string; status?: string } = {}) {
  const p = new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][]);
  return get<FieldReport[]>(`/ops/field/reports?${p}`);
}

export function loadFieldSummary(q: { area?: string; county?: string } = {}) {
  const p = new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][]);
  return get<FieldSummary>(`/ops/field/summary?${p}`);
}

export const reviewReport = (id: string, level: Level) =>
  post<FieldReport>(`/ops/field/reports/${encodeURIComponent(id)}/review`, { level });

/** A report's photo as an object URL (an <img> cannot send the key header). */
export async function reportPhoto(id: string, thumb = true): Promise<string> {
  const r = await fetch(`${API_URL}/ops/field/photo/${encodeURIComponent(id)}.jpg${thumb ? "?thumb=1" : ""}`, {
    headers: authHeaders(),
  });
  if (!r.ok) throw new Error(`photo ${r.status}`);
  return URL.createObjectURL(await r.blob());
}

export async function suggestLevel(photo: Blob): Promise<{ level?: Level; reason?: string; model?: string; error?: string }> {
  const fd = new FormData();
  fd.append("photo", photo, "photo.jpg");
  const r = await fetch(`${API_URL}/ops/field/suggest`, {
    method: "POST",
    headers: authHeaders(),
    body: fd,
    signal: AbortSignal.timeout(60_000),
  });
  if (!r.ok) return { error: await detail(r, `suggestion failed (${r.status})`) };
  return r.json();
}

/** Shrink a camera photo to at most `max` px on the long side (JPEG), so a
 * report sends quickly on a weak signal. Falls back to the original. */
export async function shrinkPhoto(file: Blob, max = 1600): Promise<Blob> {
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
    const k = Math.min(1, max / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k);
    c.height = Math.round(bmp.height * k);
    c.getContext("2d")!.drawImage(bmp, 0, 0, c.width, c.height);
    bmp.close();
    const out = await new Promise<Blob | null>((res) => c.toBlob(res, "image/jpeg", 0.85));
    return out ?? file;
  } catch {
    return file;
  }
}

// ------------------------------------------------------------ the outbox --
/** Reports wait here (IndexedDB) until the server has them, so a phone with
 * no signal loses nothing. The id is made on the phone, so a resend after a
 * dropped connection never files twice. */
export interface Pending {
  id: string;
  photo: Blob;
  fields: Record<string, string>;
  created: number;
  error?: string;
}

const DB = "ncrecon-field";
const STORE = "outbox";

function db(): Promise<IDBDatabase> {
  return new Promise((res, rej) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "id" });
    req.onsuccess = () => res(req.result);
    req.onerror = () => rej(req.error);
  });
}

async function tx<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const d = await db();
  return new Promise((res, rej) => {
    const t = d.transaction(STORE, mode);
    const r = fn(t.objectStore(STORE));
    t.oncomplete = () => res(r.result);
    t.onerror = () => rej(t.error);
  });
}

export const pendingReports = () => tx<Pending[]>("readonly", (s) => s.getAll() as IDBRequest<Pending[]>);
const putPending = (p: Pending) => tx("readwrite", (s) => s.put(p));
const dropPending = (id: string) => tx("readwrite", (s) => s.delete(id));

const listeners = new Set<() => void>();
export function onOutboxChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
const changed = () => listeners.forEach((f) => f());

export async function queueReport(p: Omit<Pending, "created">): Promise<void> {
  await putPending({ ...p, created: Date.now() });
  try {
    localStorage.setItem("ncr:reports:out", "1"); // main.tsx looks here, so any page sends it
  } catch {
    /* the Field page still sends it */
  }
  changed();
  void flushOutbox();
}

let flushing = false;
/** Send what is waiting. Stops at the first sign the network or the key is
 * not ready (it will be tried again); a report the server rejects stays,
 * marked with the reason, for the person to fix or discard. */
export async function flushOutbox(): Promise<{ sent: number; left: number }> {
  if (flushing || !navigator.onLine) return { sent: 0, left: (await pendingReports()).length };
  flushing = true;
  let sent = 0;
  try {
    const items = (await pendingReports()).sort((a, b) => a.created - b.created);
    for (const it of items) {
      if (it.error) continue;
      const fd = new FormData();
      Object.entries(it.fields).forEach(([k, v]) => fd.append(k, v));
      fd.append("id", it.id);
      fd.append("photo", it.photo, "photo.jpg");
      let r: Response;
      try {
        r = await fetch(`${API_URL}/ops/field/reports`, { method: "POST", headers: authHeaders(), body: fd });
      } catch {
        break; // offline or the server is unreachable: try later
      }
      if (r.ok) {
        await dropPending(it.id);
        sent++;
      } else if (r.status === 400 || r.status === 413) {
        await putPending({ ...it, error: await detail(r, "the server would not accept this report") });
      } else {
        break; // 401/403 (sign in), 429 (slow down), 5xx: try later
      }
    }
  } finally {
    flushing = false;
    changed();
  }
  const left = await pendingReports();
  if (!left.some((p) => !p.error)) localStorage.removeItem("ncr:reports:out");
  return { sent, left: left.length };
}

export const discardPending = async (id: string) => {
  await dropPending(id);
  changed();
};

if (typeof window !== "undefined") {
  window.addEventListener("online", () => void flushOutbox());
}

// --------------------------------------------------------------------------- //
// baseline
// --------------------------------------------------------------------------- //
export interface BaselineSummary {
  fips: string;
  county: string;
  generated_utc: string;
  buildings: number;
  value_usd: number;
  night_population: number;
  in_flood_zone: number;
  by_use: { use: string; buildings: number; value_usd: number }[];
}
export const loadBaselines = () => get<BaselineSummary[]>("/ops/baseline");
export const buildBaseline = (fips: string) => post<BaselineSummary>("/ops/baseline", { fips });

// --------------------------------------------------------------------------- //
// history (corpus: OpenFEMA declarations, IHP inspections, NFIP claims)
// --------------------------------------------------------------------------- //
export interface CountyHistory {
  fips: string;
  suppression_min_cell: number;
  declarations?: { disasterNumber: number; declaration: string; title: string; incidentType: string; declared: string }[];
  inspections?: {
    disasterNumber: number;
    registrations: number | null;
    inspected: number | null;
    affected: number | null;
    minor: number | null;
    major: number | null;
    destroyed: number | null;
  }[];
  nfip?: { claims: number | null; paid_usd: number | null; events: { event: string; claims: number | null; paid_usd: number | null }[] };
}
export const loadCountyHistory = (fips: string) => get<CountyHistory>(`/ops/corpus/county/${fips}`);

// --------------------------------------------------------------------------- //
// recovery
// --------------------------------------------------------------------------- //
export interface DebrisLoad {
  id: string;
  date: string;
  ticket: string;
  hauler: string;
  truck: string;
  capacity_cy: number;
  load_pct: number;
  cy: number;
  material: string;
  site: string;
  notes: string;
  created_by: string;
}
export interface PaProject {
  id: string;
  title: string;
  category: string;
  status: string;
  applicant: string;
  location: string;
  notes: string;
  estimated_usd: number | null;
  claimed_usd: number | null;
  obligated_usd: number | null;
  paid_usd: number | null;
}
export interface RecoverySummary {
  debris: { loads: number; cy: number; by_material: { material: string; label: string; cy: number }[] };
  projects: {
    count: number;
    by_status: Record<string, number>;
    totals: { estimated_usd: number; claimed_usd: number; obligated_usd: number; paid_usd: number };
  };
  categories: Record<string, string>;
  materials: Record<string, string>;
  statuses: string[];
}
export const loadIncidents = () => get<string[]>("/ops/recovery");
export const loadRecovery = (incident: string) =>
  get<{ summary: RecoverySummary; loads: DebrisLoad[]; projects: PaProject[] }>(
    `/ops/recovery/${encodeURIComponent(incident)}`,
  );
export const addRecord = (incident: string, kind: "load" | "project", body: Record<string, unknown>) =>
  post<DebrisLoad | PaProject>(`/ops/recovery/${encodeURIComponent(incident)}/${kind}`, body);
export const updateRecord = (incident: string, kind: "load" | "project", id: string, body: Record<string, unknown>) =>
  post(`/ops/recovery/${encodeURIComponent(incident)}/${kind}/${encodeURIComponent(id)}`, body);
export const voidRecord = (incident: string, kind: "load" | "project", id: string) =>
  post(`/ops/recovery/${encodeURIComponent(incident)}/${kind}/${encodeURIComponent(id)}/void`, { reason: "" });

export async function downloadRecovery(incident: string): Promise<void> {
  const r = await fetch(`${API_URL}/ops/recovery/${encodeURIComponent(incident)}/export.xlsx`, {
    headers: authHeaders(),
  });
  if (!r.ok) throw new Error(await detail(r, `export failed (${r.status})`));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await r.blob());
  a.download = `ncrecon-${incident}-recovery.xlsx`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

// --------------------------------------------------------------------------- //
// team keys
// --------------------------------------------------------------------------- //
export interface TeamKey {
  id: string;
  name: string;
  role: Role;
  county: string | null;
  created_utc: string;
  created_by: string | null;
  revoked_utc: string | null;
}
export const loadKeys = () => get<TeamKey[]>("/ops/keys");
export const issueKey = (name: string, role: Role, county?: string) =>
  post<TeamKey & { key: string }>("/ops/keys", { name, role, county: county || null });
export const revokeKey = (id: string) => post<TeamKey>(`/ops/keys/${encodeURIComponent(id)}/revoke`, {});

export const usd = (n: number | null | undefined) =>
  n == null ? "-" : n.toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 0 });
/** large totals read at a glance: $76.8B, $104.1M; exact under $10M */
export const usdShort = (n: number | null | undefined) =>
  n == null
    ? "-"
    : Math.abs(n) >= 1e9
      ? `$${(n / 1e9).toFixed(1)}B`
      : Math.abs(n) >= 1e7
        ? `$${(n / 1e6).toFixed(1)}M`
        : usd(n);
