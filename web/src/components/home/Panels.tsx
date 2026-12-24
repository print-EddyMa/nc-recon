/* What sits beside the map. One of three things: what is happening now, one
 * past disaster, or one place. Each has a single main action. */
import { useMemo, useState, type ReactNode } from "react";
import { areaTitle, centerOf, isNC, sevOf } from "../../lib/areas";
import type { CountyShapes, Disaster, DisasterDetail, Spot, StormReports } from "../../lib/find";
import { contains, miles, overlaps } from "../../lib/geo";
import { useJobs } from "../../lib/jobs";
import { floodRank, type NCGeomFC, type NCPointFC, type NCResult } from "../../lib/nc";
import { offlineReason, useOffline } from "../../lib/offline";
import { FEMA_HEX, FEMA_LABEL, HAZARD_LABEL, ago, type FemaClass, type OpsAreaSummary } from "../../lib/ops";
import { HAZARD_DOT, prefillFrom, startAssess, typeOf, type Suggestion, type Suggestions } from "../../lib/suggest";
import { JobsPanel } from "../ops/Jobs";
import { Button, Icon } from "../ui/kit";

export interface Live {
  alert: NCResult<NCGeomFC> | null;
  gauge: NCResult<NCPointFC> | null;
  fiman: NCResult<NCPointFC> | null;
  power: NCResult<NCGeomFC> | null;
  shelter: NCResult<NCPointFC> | null;
  storm: NCResult<NCGeomFC> | null;
  closure: NCResult<NCPointFC> | null;
  camera: NCResult<NCPointFC> | null;
}
export interface PanelActions {
  show: (s: Spot) => void;
  fit: (g: GeoJSON.Geometry[]) => void;
  /** turn a map layer on */
  layer: (id: "power" | "shelter") => void;
}

const go = (hash: string) => {
  window.location.hash = hash;
};
const n0 = (v: number) => Math.round(v).toLocaleString("en-US");
const day = (iso: string, year = false) =>
  iso
    ? new Date(`${iso.slice(0, 10)}T12:00:00Z`).toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        ...(year ? { year: "numeric" as const } : {}),
        timeZone: "UTC",
      })
    : "";

export function Group({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) {
  return (
    <section className="mt-6 first:mt-4">
      <div className="flex items-baseline justify-between gap-3 border-b border-line pb-1.5">
        <h2 className="text-[13px] font-semibold text-ink">{title}</h2>
        {note != null && <span className="tnum text-xs text-ink-faint">{note}</span>}
      </div>
      {children}
    </section>
  );
}
function Row({ title, sub, end, onClick }: { title: ReactNode; sub?: ReactNode; end?: ReactNode; onClick?: () => void }) {
  const inner = (
    <>
      <span className="min-w-0 flex-1">
        <span className="block text-[14px] leading-snug text-ink">{title}</span>
        {sub && <span className="block text-xs leading-snug text-ink-faint">{sub}</span>}
      </span>
      {end != null && <span className="tnum shrink-0 text-xs leading-5 text-ink-dim">{end}</span>}
    </>
  );
  const cls = "flex items-start gap-3 py-2 text-left";
  return (
    <li className="border-b border-line last:border-b-0">
      {onClick ? (
        <button className={`${cls} -mx-2 w-[calc(100%+1rem)] rounded px-2 hover:bg-surface-2`} onClick={onClick}>
          {inner}
        </button>
      ) : (
        <div className={cls}>{inner}</div>
      )}
    </li>
  );
}
/** A list that starts short. */
function Some<T>({ items, first, noun, children }: { items: T[]; first: number; noun: string; children: (x: T) => ReactNode }) {
  const [all, setAll] = useState(false);
  return (
    <>
      <ul>{(all ? items : items.slice(0, first)).map(children)}</ul>
      {items.length > first && (
        <button className="py-1.5 text-[13px] font-medium text-ink-dim hover:text-ink hover:underline" onClick={() => setAll((v) => !v)}>
          {all ? "Show fewer" : `All ${items.length} ${noun}`}
        </button>
      )}
    </>
  );
}

function AreaRows({ areas }: { areas: OpsAreaSummary[] }) {
  return (
    <Some items={areas} first={5} noun="places">
      {(a) => (
        <Row
          key={a.id}
          title={areaTitle(a.id, a.aoi.name)}
          end={<span title="Expected Major or Destroyed: verify on the ground">~{n0(sevOf(a))}</span>}
          onClick={() => go(`#/ops/${a.id}`)}
        />
      )}
    </Some>
  );
}

function Back() {
  return (
    <a href="#/" className="-ml-1 inline-flex items-center gap-1 rounded px-1 py-1 text-[13px] text-ink-dim hover:text-ink">
      <Icon name="arrowLeft" className="h-3.5 w-3.5" /> North Carolina now
    </a>
  );
}
function Head({ title, sub, action }: { title: string; sub?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex items-start gap-3">
      <div className="min-w-0 flex-1">
        <h1 className="title-display text-[20px] leading-tight text-ink sm:text-[22px] [overflow-wrap:anywhere]">{title}</h1>
        {sub && <p className="mt-1 text-[13px] text-ink-dim">{sub}</p>}
      </div>
      {action}
    </div>
  );
}
export function AssessButton({ onClick, children = "Assess" }: { onClick: () => void; children?: ReactNode }) {
  const off = useOffline();
  const no = off?.offline ? offlineReason(off, /assess/i) : null;
  return (
    <Button variant="primary" onClick={onClick} disabled={!!no} title={no ?? undefined}>
      {children}
    </Button>
  );
}

type Gauge = NCPointFC["features"][number];
/** NOAA's gauges and the state's, one row each: where both watch the same spot
 * the state's is kept, because it says how much road is under water. */
function rivers(live: Live | null): Gauge[] {
  const state = live?.fiman?.disabled ? [] : (live?.fiman?.data.features ?? []);
  const at = (f: Gauge) => f.geometry.coordinates as [number, number];
  const noaa = (live?.gauge?.data.features ?? []).filter((g) => !state.some((s) => Math.abs(at(s)[0] - at(g)[0]) < 0.004 && miles(at(s), at(g)) < 0.2));
  return [...state, ...noaa].sort((a, b) => floodRank(b.properties.category) - floodRank(a.properties.category));
}
const roadMiles = (f: Gauge) => Number(f.properties.detail?.match(/([\d.]+) road miles/)?.[1] ?? 0);
function riverSub(f: Gauge) {
  const d = f.properties.detail ?? "";
  if (d.startsWith("Forecast to rise")) return d;
  const way = d.match(/, (rising|falling)\b/)?.[1];
  const hit = d.split(" · ").filter((x) => /road miles flooded|bridges affected/.test(x)).map((x) => x.replace(/^1 bridges/, "1 bridge"));
  return [`${f.properties.category ?? ""}${way ? `, ${way}` : ""}`, ...hit].filter(Boolean).join(" · ");
}
const riverSpot = (f: Gauge, zoom: number): Spot => ({
  title: f.properties.title,
  detail: f.properties.detail ?? [f.properties.value, f.properties.category].filter(Boolean).join(" · "),
  source: f.properties.id.startsWith("fiman") ? "NC FIMAN gauge" : "NOAA river forecast",
  coord: f.geometry.coordinates as [number, number],
  zoom,
  url: f.properties.url,
});

const sourceRow = (x: Suggestion, sug: Suggestions, act: PanelActions) => (
  <Row
    key={`${x.kind}${x.title}${x.date}`}
    title={
      x.kind === "reports" && x.county ? (
        <>
          {x.county} County <span className="text-ink-faint">· {(HAZARD_LABEL[x.hazard] ?? "Damage").toLowerCase()}</span>
        </>
      ) : (
        x.title
      )
    }
    sub={x.kind === "reports" && x.remark ? <span className="line-clamp-2">{x.remark}</span> : x.detail}
    end={day(x.date)}
    onClick={() =>
      x.lon != null && x.lat != null
        ? act.show({
            title: x.title,
            detail: [x.remark, x.detail].filter(Boolean).join(" · "),
            source: x.source,
            coord: [x.lon, x.lat],
            zoom: 9.5,
            url: x.kind === "reports" ? undefined : x.url,
            assess: prefillFrom(x, sug.imagery),
          })
        : x.disaster_number
          ? go(`#/disaster/${x.disaster_number}`)
          : undefined
    }
  />
);

/** Alerts of one kind read as one line, with the counties under it. */
function groupAlerts(fc: NCGeomFC | undefined) {
  const m = new Map<string, { title: string; sev: number; where: Set<string>; until: Set<string>; geoms: GeoJSON.Geometry[]; seen: Set<string> }>();
  for (const f of fc?.features ?? []) {
    const { title, detail = "", severity } = f.properties;
    const g = m.get(title) ?? { title, sev: severity, where: new Set(), until: new Set(), geoms: [], seen: new Set() };
    m.set(title, g);
    g.sev = Math.max(g.sev, severity);
    g.geoms.push(f.geometry);
    g.seen.add(detail);
    const [where, until] = detail.split(" · until ");
    where.split(/, | and (?=\d+ more$)/).forEach((w) => w && !/^\d+ more$/.test(w) && g.where.add(w));
    if (until) g.until.add(until);
  }
  const rank = (t: string) => (/warning/i.test(t) ? 0 : /watch/i.test(t) ? 1 : 2);
  return [...m.values()].sort((a, b) => b.sev - a.sev || rank(a.title) - rank(b.title));
}

export function NowPanel({
  live,
  areas,
  areasErr,
  sug,
  act,
}: {
  live: Live | null;
  areas: OpsAreaSummary[] | null;
  areasErr: string | null;
  sug: Suggestions | null;
  act: PanelActions;
}) {
  const { jobs, cancel } = useJobs();
  const alerts = useMemo(() => groupAlerts(live?.alert?.data), [live?.alert]);
  const nAlerts = alerts.reduce((t, a) => t + a.seen.size, 0);
  const high = useMemo(
    () =>
      rivers(live)
        .filter((f) => floodRank(f.properties.category) >= 2)
        .sort((a, b) => floodRank(b.properties.category) - floodRank(a.properties.category) || roadMiles(b) - roadMiles(a)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [live?.gauge, live?.fiman],
  );
  const [now] = useState(() => Date.now());
  const recent = useMemo(() => {
    const within = (x: Suggestion, d: number) => now - Date.parse(x.declared ?? x.date) < d * 86400e3;
    return [
      ...(sug?.reports ?? []).filter((x) => within(x, 21)),
      ...(sug?.declarations ?? []).filter((x) => within(x, 120)),
      ...(sug?.imagery ?? []).filter((x) => within(x, 60)),
    ].sort((a, b) => b.date.localeCompare(a.date) || (b.count ?? 0) - (a.count ?? 0));
  }, [sug, now]);
  const placed = useMemo(
    () => [...(areas ?? [])].sort((a, b) => Number(isNC(b)) - Number(isNC(a)) || sevOf(b) - sevOf(a)),
    [areas],
  );
  const power = live?.power && !live.power.disabled ? live.power : null;
  const shelters = live?.shelter && !live.shelter.disabled ? live.shelter.data.features.length : 0;
  const stale = live?.alert?.stale || live?.gauge?.stale;
  const storms = live?.storm && !live.storm.disabled ? live.storm.data.features : [];
  return (
    <>
      <Head
        title="North Carolina now"
        sub={!live ? "Offline: no live conditions" : stale ? "Some readings are behind" : undefined}
        action={<AssessButton onClick={() => startAssess()}>New assessment</AssessButton>}
      />
      <JobsPanel jobs={jobs} onOpen={(a) => go(`#/ops/${a}`)} onCancel={(j) => void cancel(j)} />

      {storms.length > 0 && (
        <Group title="Active storm">
          <ul>
            {storms.slice(0, 3).map((f) => (
              <Row key={f.properties.id} title={f.properties.title} sub={f.properties.detail} onClick={() => act.fit([f.geometry])} />
            ))}
          </ul>
        </Group>
      )}
      {live && (
        <Group title="Weather alerts" note={live.alert ? nAlerts : undefined}>
          {!live.alert ? (
            <div className="skel mt-2 h-24" />
          ) : alerts.length ? (
            <Some items={alerts} first={5} noun="kinds of alert">
              {(a) => (
                <Row
                  key={a.title}
                  title={a.title}
                  sub={[...a.where].slice(0, 6).join(", ") + (a.where.size > 6 ? ` and ${a.where.size - 6} more` : "")}
                  end={a.seen.size > 1 ? a.seen.size : a.until.size ? `to ${[...a.until][0]}` : undefined}
                  onClick={() => act.fit(a.geoms)}
                />
              )}
            </Some>
          ) : (
            <p className="py-2 text-[13px] text-ink-dim">None in effect.</p>
          )}
        </Group>
      )}
      {recent.length > 0 && sug && (
        <Group title="Damage reported" note={sug.generated_utc ? `updated ${ago(sug.generated_utc)}` : undefined}>
          <Some items={recent} first={5} noun="reports">
            {(x) => sourceRow(x, sug, act)}
          </Some>
        </Group>
      )}
      {high.length > 0 && (
        <Group title="Rivers over flood stage" note={high.length}>
          <Some items={high} first={4} noun="gauges">
            {(f) => (
              <Row
                key={f.properties.id}
                title={f.properties.title.replace(/ \(NC\)/, "")}
                sub={riverSub(f)}
                end={f.properties.value}
                onClick={() => act.show(riverSpot(f, 10))}
              />
            )}
          </Some>
        </Group>
      )}
      {(power?.headline && power.data.features.length > 0) || shelters > 0 ? (
        <Group title="Power and shelters">
          <ul>
            {power?.headline && power.data.features.length > 0 && (
              <Row title={power.headline} sub="Duke Energy" onClick={() => act.layer("power")} />
            )}
            {shelters > 0 && <Row title={live!.shelter!.headline ?? `${shelters} open`} sub="FEMA shelter list" onClick={() => act.layer("shelter")} />}
          </ul>
        </Group>
      ) : null}
      {(areas === null || placed.length > 0 || areasErr) && (
        <Group title="Assessed places" note="Major or Destroyed">
          {areasErr && !areas ? (
            <p className="py-2 text-[13px] text-ink-dim">The assessment service is not answering.</p>
          ) : !areas ? (
            <div className="skel mt-2 h-24" />
          ) : (
            <AreaRows areas={placed} />
          )}
        </Group>
      )}
      {sug && sug.news.length > 0 && (
        <Group title="News">
          <ul>
            {sug.news.slice(0, 3).map((x) => (
              <li key={x.url} className="border-b border-line py-2 last:border-b-0">
                <a href={x.url} target="_blank" rel="noreferrer noopener" className="block text-[14px] leading-snug text-ink hover:underline">
                  {x.title}
                </a>
                <span className="text-xs text-ink-faint">
                  {x.outlet} · {day(x.date)}
                </span>
              </li>
            ))}
          </ul>
        </Group>
      )}
    </>
  );
}

// --------------------------------------------------------------------------- //
const LEVELS: FemaClass[] = ["destroyed", "major", "minor", "affected"];
/** NOAA and the state publish open after-event photos back to about here */
const PHOTOS_SINCE = "2016-01-01";
const CAN_ASSESS = new Set(["riverine_flood", "flash_flood", "coastal_surge", "wind", "tornado", "landslide", "wildfire"]);

export function DisasterPanel({
  d,
  err,
  reports,
  shapes,
  areas,
}: {
  d: DisasterDetail | null;
  err: string | null;
  reports: StormReports | "none" | null;
  shapes: CountyShapes | null;
  areas: OpsAreaSummary[] | null;
}) {
  const names = useMemo(() => {
    const m = new Map((shapes?.features ?? []).map((f) => [f.properties.fips, f.properties.name]));
    return (d?.fips ?? []).flatMap((f) => (m.has(f) ? [[f, m.get(f)!] as const] : []));
  }, [d, shapes]);
  if (err || !d)
    return (
      <>
        <Back />
        {err ? <p className="mt-3 text-[14px] text-ink-dim">{err}</p> : <div className="skel mt-3 h-40" />}
      </>
    );
  const here = (areas ?? []).filter((a) => (a.event?.declarations ?? []).some((x) => d.declarations.includes(x))).sort((a, b) => sevOf(b) - sevOf(a));
  const photos = d.began >= PHOTOS_SINCE && CAN_ASSESS.has(d.hazard);
  const kinds = new Map<string, number>();
  if (reports && reports !== "none") for (const f of reports.features) kinds.set(f.properties.hazard, (kinds.get(f.properties.hazard) ?? 0) + 1);
  const max = d.homes ? Math.max(1, ...LEVELS.map((l) => d.homes![l as keyof typeof d.homes] as number)) : 1;
  return (
    <>
      <Back />
      <div className="mt-1" />
      <Head
        title={d.title}
        sub={
          <>
            {day(d.began, true)}
            {d.ended && d.ended !== d.began ? ` to ${day(d.ended, true)}` : ""}
            {d.state !== "NC" ? ` · ${d.state}` : ""}
            <br />
            <span className="text-ink-faint">{d.declarations.join(", ")}</span>
          </>
        }
        action={
          photos ? (
            <AssessButton
              onClick={() => startAssess({ type: typeOf(d), name: d.title, place: "", date: d.began, disaster_number: d.id })}
            >
              Assess a place
            </AssessButton>
          ) : undefined
        }
      />
      {d.homes && (
        <Group title="Homes FEMA inspected" note={n0(d.homes.inspected)}>
          <ul className="pt-1">
            {LEVELS.map((l) => {
              const v = d.homes![l as "major"];
              return (
                <li key={l} className="grid grid-cols-[5.5rem_1fr_4rem] items-center gap-3 py-1 text-[13px]">
                  <span className="text-ink-dim">{FEMA_LABEL[l]}</span>
                  <span className="h-2 bg-surface-2">
                    <span className="block h-full" style={{ width: `${(v / max) * 100}%`, background: FEMA_HEX[l] }} />
                  </span>
                  <span className="tnum text-right font-mono text-ink">{n0(v)}</span>
                </li>
              );
            })}
          </ul>
        </Group>
      )}
      {here.length > 0 && (
        <Group title="Assessed places" note="Major or Destroyed">
          <AreaRows areas={here} />
        </Group>
      )}
      {kinds.size > 0 && reports && reports !== "none" && (
        <Group title="Storm reports" note={n0(reports.features.length)}>
          <ul>
            {[...kinds].sort((a, b) => b[1] - a[1]).map(([k, n]) => (
              <Row
                key={k}
                title={
                  <span className="flex items-center gap-2">
                    <span className="h-2 w-2 rounded-full" style={{ background: HAZARD_DOT[k] ?? HAZARD_DOT.other }} aria-hidden />
                    {HAZARD_LABEL[k] ?? k}
                  </span>
                }
                end={n0(n)}
              />
            ))}
          </ul>
        </Group>
      )}
      {names.length > 0 && (
        <Group title="Counties declared" note={names.length}>
          <CountyNames names={names} />
        </Group>
      )}
    </>
  );
}

function CountyNames({ names }: { names: (readonly [string, string])[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? names : names.slice(0, 24);
  return (
    <p className="pt-2 text-[13px] leading-6">
      {shown.map(([f, n], i) => (
        <span key={f}>
          <a href={`#/in/${f}`} className="text-ink-dim hover:text-ink hover:underline">
            {n}
          </a>
          {i < shown.length - 1 ? ", " : ""}
        </span>
      ))}
      {!all && names.length > 24 && (
        <>
          {" "}
          <button className="font-medium text-ink hover:underline" onClick={() => setAll(true)}>
            and {names.length - 24} more
          </button>
        </>
      )}
    </p>
  );
}

// --------------------------------------------------------------------------- //
export interface PlaceView {
  /** the county it is in, once known; null outside North Carolina */
  county: { fips: string; name: string; geom: GeoJSON.Geometry } | null;
  /** a single place inside it, or null for the whole county */
  point: [number, number] | null;
  name: string;
}

export function PlacePanel({
  v,
  live,
  areas,
  disasters,
  act,
}: {
  v: PlaceView;
  live: Live | null;
  areas: OpsAreaSummary[] | null;
  disasters: Disaster[] | null;
  act: PanelActions;
}) {
  const at = v.point;
  const geom = v.county?.geom;
  const inside = (p: [number, number], mi: number) => (at ? miles(at, p) <= mi : !!geom && contains(geom, p));
  const alerts = groupAlerts(
    live?.alert
      ? {
          type: "FeatureCollection",
          features: live.alert.data.features.filter((f) => (at ? contains(f.geometry, at) : !!geom && overlaps(f.geometry, geom))),
        }
      : undefined,
  );
  const near = <T extends NCPointFC["features"][number]>(fs: T[] | undefined, mi: number) =>
    (fs ?? [])
      .filter((f) => inside(f.geometry.coordinates as [number, number], mi))
      .map((f) => ({ f, d: at ? miles(at, f.geometry.coordinates as [number, number]) : null }))
      .sort((a, b) => (a.d ?? 0) - (b.d ?? 0));
  const gauges = near(rivers(live), 15).sort((a, b) => floodRank(b.f.properties.category) - floodRank(a.f.properties.category) || (a.d ?? 0) - (b.d ?? 0));
  const roads = near((live?.closure?.data.features ?? []).filter((f) => f.properties.full_closure !== false), 10);
  const cams = near(live?.camera?.data.features, 8);
  const here = (areas ?? []).filter((a) => {
    const c = centerOf(a);
    return c && inside(c, 6);
  });
  const past = (disasters ?? []).filter((d) => v.county && d.fips.includes(v.county.fips));
  const show = (f: NCPointFC["features"][number], source: string, zoom: number) =>
    act.show({
      title: f.properties.title,
      detail: f.properties.detail ?? [f.properties.value, f.properties.category].filter(Boolean).join(" · "),
      source,
      coord: f.geometry.coordinates as [number, number],
      zoom,
      url: f.properties.url,
    });
  const dist = (d: number | null) => (d == null ? undefined : `${d < 10 ? d.toFixed(1) : Math.round(d)} mi`);
  const [first, ...rest] = v.name.split(", ");
  return (
    <>
      <Back />
      <div className="mt-1" />
      <Head
        title={first}
        sub={at ? rest.join(", ") || (v.county ? `${v.county.name} County` : undefined) : undefined}
        action={
          <AssessButton
            onClick={() => startAssess({ name: "", place: first.slice(0, 60), date: "", ...(at ? { lon: at[0], lat: at[1] } : {}) })}
          >
            {at ? "Assess here" : "Assess a place"}
          </AssessButton>
        }
      />
      {here.length > 0 && (
        <Group title="Assessed here" note="Major or Destroyed">
          <AreaRows areas={here} />
        </Group>
      )}
      {live && (
        <Group title="Weather alerts" note={live.alert && alerts.length ? alerts.length : undefined}>
          {!live.alert ? (
            <div className="skel mt-2 h-10" />
          ) : alerts.length ? (
            <ul>
              {alerts.map((a) => (
                <Row key={a.title} title={a.title} end={a.until.size ? `to ${[...a.until][0]}` : undefined} onClick={() => act.fit(a.geoms)} />
              ))}
            </ul>
          ) : (
            <p className="py-2 text-[13px] text-ink-dim">None in effect here.</p>
          )}
        </Group>
      )}
      {gauges.length > 0 && (
        <Group title="Rivers and creeks">
          <Some items={gauges} first={3} noun="gauges">
            {({ f, d }) => (
              <Row
                key={f.properties.id}
                title={f.properties.title.replace(/ \(NC\)/, "")}
                sub={[riverSub(f), dist(d)].filter(Boolean).join(" · ")}
                end={f.properties.value}
                onClick={() => act.show(riverSpot(f, 11))}
              />
            )}
          </Some>
        </Group>
      )}
      {roads.length > 0 && (
        <Group title="Roads closed" note={roads.length}>
          <Some items={roads} first={3} noun="closures">
            {({ f, d }) => (
              <Row key={f.properties.id} title={f.properties.title} sub={f.properties.detail} end={dist(d)} onClick={() => show(f, "NCDOT DriveNC", 12)} />
            )}
          </Some>
        </Group>
      )}
      {past.length > 0 && (
        <Group title={`Past disasters${at && v.county ? `, ${v.county.name} County` : ""}`} note={past.length}>
          <Some items={past} first={6} noun="disasters">
            {(d) => <Row key={d.id} title={d.title} end={d.began.slice(0, 4)} onClick={() => go(`#/disaster/${d.id}`)} />}
          </Some>
        </Group>
      )}
      {cams.length > 0 && (
        <Group title="Traffic cameras">
          <Some items={cams} first={3} noun="cameras">
            {({ f, d }) => (
              <Row
                key={f.properties.id}
                title={f.properties.title}
                end={dist(d)}
                onClick={() => act.show({ title: f.properties.title, source: "NCDOT DriveNC", coord: f.geometry.coordinates as [number, number], zoom: 13, url: f.properties.url, camera: f.properties.id })}
              />
            )}
          </Some>
        </Group>
      )}
      {v.county && (
        <p className="mt-6 text-[13px]">
          <a className="font-medium text-ink underline decoration-line-strong underline-offset-4 hover:decoration-ink" href={`#/county/${v.county.fips}`}>
            {v.county.name} County records
          </a>
          <span className="text-ink-dim">: buildings, debris and reimbursement</span>
        </p>
      )}
    </>
  );
}
