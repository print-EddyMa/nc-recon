/* Damage counts: a drawn list of homes, crews in waves, a number with its
 * range. Server side: pipeline/src/terratriage/ops/survey.py. What crews find
 * waits on the phone until the server has it. */
import { useEffect, useState } from "react";
import { API_URL } from "./catalog";
import type { Level } from "./county";
import { authHeaders, FEMA_HEX, type FemaClass } from "./ops";

export type Outcome = Level | "unreached";
export const OUTCOME_LABEL: Record<Outcome, string> = {
  no_damage: "No damage",
  affected: "Affected",
  minor: "Minor",
  major: "Major",
  destroyed: "Destroyed",
  unreached: "Could not reach",
  cannot_tell: "Can't tell",
};
export const outcomeHex = (o: Outcome | null) => (o && o in FEMA_HEX ? FEMA_HEX[o as FemaClass] : null);

export interface Look {
  wave: number;
  stops: number;
  found: number;
  visited: number;
  unreached: number;
  estimate: number;
  low: number;
  high: number;
  complete: boolean;
}
export interface VisitHome {
  id: string;
  /** short code on the paper list, typed into the crews' own form: "R17B" */
  code: string;
  lon: number;
  lat: number;
  what: string;
  outcome: Outcome | null;
  at: string | null;
  photo: boolean;
}
export interface VisitStop {
  wave: number;
  stop: number;
  crew: number;
  homes: VisitHome[];
}
export type Advice =
  | { do: "finish"; limit?: boolean }
  | { do: "wave"; stops: number }
  | { do: "reach"; homes: number; low: number; high: number };
export interface CountState {
  id: string;
  name: string;
  official: boolean;
  example: boolean;
  /** made-up damage; the answer stays sealed until the drill is finished */
  drill: "flood" | "wind" | null;
  result: { rated: number; right: number; side: number; minutes: { visit: number | null; close: number | null; finish: number | null } } | null;
  /** badly damaged homes crews recorded that the list does not have */
  off_list: number;
  /** a replay, or a finished drill: the true number */
  truth: number | null;
  created_utc: string;
  source: { kind: string; area?: string; label?: string; miles?: number; note: string };
  homes: number;
  stops: number;
  fingerprint: string;
  seed: number;
  finished: boolean;
  open: boolean;
  rare: boolean;
  /** a list under 300 homes: tested less, and most of it gets visited */
  short: boolean;
  asof: (Look & { results: number; last_result_utc: string }) | null;
  waves: { n: number; stops: number[]; crews: number; opened_utc: string; closed_utc: string | null }[];
  looks: Look[];
  advice: Advice | null;
  levels: Record<Exclude<FemaClass, "no_damage">, Pick<Look, "found" | "estimate" | "low" | "high">> | null;
  strata?: { name: string; homes: number; visited: number; found: number }[];
  /** left out for someone who may not see single homes */
  visits?: VisitStop[];
}
export interface CountRow {
  id: string;
  name: string;
  created_utc: string;
  homes: number;
  area: string | null;
  example: boolean;
  finished: boolean;
  open: boolean;
  look: Look | null;
}
export type CountSource =
  | { kind: "area"; area: string }
  | { kind: "place"; lon: number; lat: number; miles: number; label: string }
  | { kind: "list"; csv: string };
export interface Preview {
  homes: number;
  note: string;
  first_wave_stops: number;
  first_wave_homes: number;
  later_wave_stops: number;
  /** so few homes that most of them end up visited */
  short: boolean;
}

async function ask<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(`${API_URL}/ops/count${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? authHeaders() : { ...authHeaders(), "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(60_000),
  });
  if (!r.ok) throw await problem(r);
  return (await r.json()) as T;
}
export class Refused extends Error {
  status: number;
  constructor(status: number, msg: string) {
    super(msg);
    this.status = status;
  }
}
async function problem(r: Response): Promise<Refused> {
  if (r.status === 401) return new Refused(401, "This needs your county's NC Recon key (Access key, in the menu)");
  const d = await r.json().then((j: { detail?: unknown }) => j.detail, () => null);
  return new Refused(r.status, typeof d === "string" ? d.charAt(0).toUpperCase() + d.slice(1) : `The server ${r.status >= 500 ? "had a problem" : "did not accept this"} (${r.status})`);
}

export const loadCounts = () => ask<CountRow[]>("");
export const previewCount = (s: CountSource) => ask<Preview>("/preview", s);
export const drawCount = (name: string, source: CountSource, drill: "flood" | "wind" | null) => ask<CountState>("", { name, source, drill });
export const loadCount = (id: string) => ask<CountState>(`/${id}`);
export const loadCountHomes = (id: string) => ask<[number, number][]>(`/${id}/homes`);
export const openWave = (id: string, crews: number) => ask<CountState>(`/${id}/wave`, { crews });
export const closeWave = (id: string) => ask<CountState>(`/${id}/close`, {});
export const finishCount = (id: string) => ask<CountState>(`/${id}/finish`, {});

/** A results file from the crews' own form, and what the server made of it. */
export interface FileAsk {
  csv: string;
  columns?: Record<string, string>;
  levels?: Record<string, string>;
  event?: string;
  older?: boolean;
  picks?: Record<string, string>;
}
export interface FileResult {
  headers: string[];
  columns: Record<string, string | null>;
  records: number;
  levels: { value: string; records: number; as: Outcome | null }[];
  events: { name: string; records: number }[];
  event: string | null;
  ask: { src: string; row: number; what: string; level: Outcome; homes: { id: string; code: string | null; what: string; feet: number | null }[] }[];
  new: number;
  changed: number;
  same: number;
  homes: number;
  of: number;
  coded: number;
  off: number;
  undrawn: number;
  outside: number;
  nowhere: number;
  unrated: number;
  older: number;
  other_event: number;
  disagree: string[];
  state?: CountState;
}
export const loadFile = (id: string, f: FileAsk & { save: boolean }) => ask<FileResult>(`/${id}/import`, f);
export const uuid = () =>
  crypto.randomUUID ? crypto.randomUUID() : `${Date.now().toString(16)}-${Math.random().toString(16).slice(2)}`;
/** One result typed in from paper. */
export const sendTyped = (id: string, home: string, level: Outcome) =>
  ask<{ taken: number }>(`/${id}/visits`, {
    visits: [{ id: uuid(), home, level, at: new Date().toISOString() }],
  });

/** A page to print (the statement, crew lists, drill cards) in a new tab.
 * Fetched, because a link cannot carry the key. */
export async function openPage(id: string, page: string): Promise<void> {
  const tab = window.open("", "_blank");
  const r = await fetch(`${API_URL}/ops/count/${id}/${page}`, { headers: authHeaders() });
  if (!r.ok) {
    tab?.close();
    throw await problem(r);
  }
  const url = URL.createObjectURL(await r.blob());
  if (tab) tab.location.href = url;
  else window.location.href = url;
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
export async function downloadCount(id: string): Promise<void> {
  const r = await fetch(`${API_URL}/ops/count/${id}/export.zip`, { headers: authHeaders() });
  if (!r.ok) throw await problem(r);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await r.blob());
  a.download = `ncrecon-count-${id.slice(0, 8)}.zip`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

// ------------------------------------------------------ on a crew's phone --
interface Visit {
  id: string;
  home: string;
  level: Outcome;
  at: string;
  photo?: string;
}
interface Waiting extends Visit {
  count: string;
  error?: string;
}
const LIST = "ncr:visits";
const OUT = "ncr:visits:out";
const read = <T>(k: string, none: T): T => {
  try {
    return JSON.parse(localStorage.getItem(k) ?? "") as T;
  } catch {
    return none;
  }
};
/** False when the phone would not keep it (full, or a private window). */
const write = (k: string, v: unknown): boolean => {
  try {
    if (v === null) localStorage.removeItem(k);
    else localStorage.setItem(k, JSON.stringify(v));
    return true;
  } catch {
    return false;
  }
};

export interface CrewList {
  state: CountState;
  crew: number;
}
/** The visit list this phone is working through, kept for when there is no signal. */
export const savedList = () => read<CrewList | null>(LIST, null);
export const saveList = (l: CrewList | null) => write(LIST, l);

const waiting = () => read<Waiting[]>(OUT, []);
const subs = new Set<() => void>();
const changed = () => subs.forEach((f) => f());

/** Keep an outcome on the phone and send it when possible. */
export function recordVisit(count: string, v: Visit): boolean {
  if (!write(OUT, [...waiting(), { ...v, count }])) return false;
  changed();
  void sendVisits();
  return true;
}
let sending = false;
let why: string | null = null;
/** Why results are not going through although there is signal. */
export const sendProblem = () => why;
export async function sendVisits(): Promise<void> {
  if (sending || !navigator.onLine) return;
  sending = true;
  let size = 100;
  try {
    for (;;) {
      const all = waiting().filter((w) => !w.error);
      if (!all.length) return;
      const batch = all.filter((w) => w.count === all[0].count).slice(0, size);
      const ids = new Set(batch.map((b) => b.id));
      try {
        await ask(`/${batch[0].count}/visits`, {
          visits: batch.map(({ id, home, level, at, photo }) => ({ id, home, level, at, photo })),
        });
        write(OUT, waiting().filter((w) => !ids.has(w.id)));
        why = null;
      } catch (e) {
        // refused for good (the count is finished, the home is not on it): keep it and say why.
        // No signal, no key or a busy server: say so, and try again later.
        why = e instanceof Refused && e.status < 500 ? e.message : null; // a server that is down is only a wait
        if (e instanceof Refused && [400, 404, 409, 422].includes(e.status))
          if (batch.length > 1) size = 1; // one bad result must not hold back the good ones sent with it
          else write(OUT, waiting().map((w) => (ids.has(w.id) ? { ...w, error: e.message } : w)));
        else return;
      }
    }
  } finally {
    sending = false;
    changed();
  }
}
export function discardRefused(): void {
  write(OUT, waiting().filter((w) => !w.error));
  changed();
}
/** What is still on the phone; sends it every 30 s and when signal returns. */
export function useWaiting(): Waiting[] {
  const [items, setItems] = useState(waiting);
  useEffect(() => {
    const load = () => setItems(waiting());
    const send = () => void sendVisits();
    subs.add(load);
    const t = window.setInterval(send, 30_000);
    window.addEventListener("online", send);
    send();
    return () => {
      subs.delete(load);
      window.clearInterval(t);
      window.removeEventListener("online", send);
    };
  }, []);
  return items;
}
