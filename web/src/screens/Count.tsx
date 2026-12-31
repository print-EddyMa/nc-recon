/* A damage count: how many homes are badly damaged, from the homes crews
 * visited, with its range. Same frame as an assessed place: map and panel. */
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { CountMap } from "../components/count/CountMap";
import { LoadFile } from "../components/count/LoadFile";
import { TypeIn } from "../components/count/TypeIn";
import { PlaceSearch, type Place } from "../components/ui/PlaceSearch";
import { Button, Disclosure, Icon, Segmented, Spinner, Swatch } from "../components/ui/kit";
import { areaTitle } from "../lib/areas";
import {
  closeWave,
  downloadCount,
  drawCount,
  finishCount,
  loadCount,
  loadCountHomes,
  loadCounts,
  openPage,
  openWave,
  previewCount,
  type CountRow,
  type CountSource,
  type CountState,
  type Look,
  type Preview,
} from "../lib/count";
import { FEMA_LABEL, loadOpsAreas, type FemaClass, type OpsAreaSummary } from "../lib/ops";

const n0 = (n: number) => n.toLocaleString();
const homes = (n: number) => `${n0(n)} ${n === 1 ? "home" : "homes"}`;

export default function Count({ id, area }: { id?: string; area?: string }) {
  return id ? <One key={id} id={id} /> : <Start area={area} />;
}

// --------------------------------------------------------------------------- //
// start one
// --------------------------------------------------------------------------- //
function Start({ area }: { area?: string }) {
  const [rows, setRows] = useState<CountRow[]>([]);
  const [areas, setAreas] = useState<OpsAreaSummary[] | null>(null);
  const [kind, setKind] = useState<"area" | "place" | "list">("area");
  const [pick, setPick] = useState(area ?? "");
  const [place, setPlace] = useState<Place | null>(null);
  const [miles, setMiles] = useState("1");
  const [file, setFile] = useState<{ name: string; csv: string } | null>(null);
  const [name, setName] = useState("");
  const [drill, setDrill] = useState<"flood" | "wind" | null>(null);
  const [pre, setPre] = useState<Preview | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    loadCounts().then(setRows, () => setRows([]));
    loadOpsAreas().then(
      // places kept aside to test the imagery cannot be counted here
      (all) => {
        const a = all.filter((x) => x.aoi.role !== "TEST");
        setAreas(a);
        if (!a.length && !area) setKind((k) => (k === "area" ? "place" : k)); // a new copy has no assessed place yet
      },
      () => setAreas([]),
    );
  }, [area]);
  const source = useMemo((): CountSource | null => {
    if (kind === "area") return pick ? { kind, area: pick } : null;
    if (kind === "place") return place ? { kind, lon: place.lon, lat: place.lat, miles: Number(miles), label: place.label.slice(0, 120) } : null;
    return file ? { kind, csv: file.csv } : null;
  }, [kind, pick, place, miles, file]);
  const auto =
    kind === "area" ? (pick ? areaTitle(pick, areas?.find((a) => a.aoi.id === pick)?.aoi.name) : "") : kind === "place" ? (place?.label.split(",")[0] ?? "") : (file?.name.replace(/\.csv$/i, "") ?? "");
  useEffect(() => {
    setPre(null);
    setErr(null);
    if (!source) return;
    let live = true;
    previewCount(source).then(
      (p) => live && setPre(p),
      (e: Error) => live && setErr(e.message),
    );
    return () => {
      live = false;
    };
  }, [source]);
  const draw = async () => {
    if (!source) return;
    setBusy(true);
    try {
      const st = await drawCount((name.trim() || auto).slice(0, 80), source, drill);
      window.location.hash = `#/count/${st.id}`;
    } catch (e) {
      toast.error((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-xl px-4 pb-12 pt-5">
        <h1 className="title-display text-[24px] text-ink">Count damaged homes</h1>
        <p className="mt-2 text-[15px] leading-relaxed text-ink-dim">
          Visit some of the homes and get a number for all of them: at least how many are destroyed or have major damage, and how sure that
          is. NC Recon picks which homes to visit.
        </p>

        <h2 className="mt-6 text-sm font-semibold text-ink">Which homes?</h2>
        <div className="mt-2">
          <Segmented
            label="Which homes"
            value={kind}
            onChange={setKind}
            items={[
              { id: "area", label: "Assessed place" },
              { id: "place", label: "Around a place" },
              { id: "list", label: "Reported homes" },
            ]}
          />
        </div>
        <div className="mt-3">
          {kind === "area" && (
            <select className="field w-full" aria-label="Assessed place" value={pick} onChange={(e) => setPick(e.target.value)}>
              <option value="" disabled>
                {areas === null ? "Loading…" : "Choose a place"}
              </option>
              {areas?.map((a) => (
                <option key={a.aoi.id} value={a.aoi.id}>
                  {areaTitle(a.aoi.id, a.aoi.name)}
                </option>
              ))}
            </select>
          )}
          {kind === "place" && (
            <>
              {place ? (
                <p className="text-sm text-ink">
                  {place.label}{" "}
                  <button className="text-ink-dim underline hover:text-ink" onClick={() => setPlace(null)}>
                    Change
                  </button>
                </p>
              ) : (
                <PlaceSearch onPick={setPlace} />
              )}
              <label className="mt-3 block text-xs font-medium text-ink-dim">
                Homes within
                <select className="field mt-1 w-full max-w-[12rem]" value={miles} onChange={(e) => setMiles(e.target.value)}>
                  {["0.25", "0.5", "1", "2", "3", "5"].map((m) => (
                    <option key={m} value={m}>
                      {m} {m === "1" ? "mile" : "miles"}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
          {kind === "list" && (
            <label className="block text-sm text-ink-dim">
              A CSV of homes reported damaged, with latitude and longitude (or x and y) columns.
              <input
                type="file"
                accept=".csv,text/csv"
                className="mt-2 block w-full text-sm text-ink file:mr-3 file:h-9 file:rounded file:border file:border-line-strong file:bg-surface file:px-3 file:text-ink"
                onChange={async (e) => {
                  const f = e.target.files?.[0];
                  if (f) setFile({ name: f.name, csv: await f.text() });
                }}
              />
            </label>
          )}
        </div>
        {source && !pre && !err && <Spinner className="mt-4" />}
        {err && <p className="mt-4 text-sm text-st-bad">{err}</p>}
        {pre && (
          <>
            <p className="mt-4 text-[15px] text-ink">
              <b>{homes(pre.homes)}.</b> The first wave visits about {n0(pre.first_wave_homes)}, at {pre.first_wave_stops} stops.
              {pre.short
                ? " On a list this short, expect to visit most of the homes."
                : pre.homes < 1000
                  ? " Expect to visit a quarter to two thirds of the homes in all."
                  : " Expect 160 to 560 visits in all, or 800 and more if fewer than 3 in 100 homes are badly damaged."}
            </p>
            <p className="mt-1 text-[13px] text-ink-dim">{pre.note}. The count covers only these homes.</p>
            <label className="mt-4 block text-xs font-medium text-ink-dim">
              Name
              <input className="field mt-1 w-full" maxLength={80} value={name} placeholder={auto} onChange={(e) => setName(e.target.value)} />
            </label>
            <label className="mt-4 flex items-center gap-2 text-sm text-ink">
              <input type="checkbox" className="h-4 w-4" checked={!!drill} onChange={(e) => setDrill(e.target.checked ? "flood" : null)} />
              This is a drill, with made-up damage
            </label>
            {drill && (
              <div className="mt-2 pl-6 text-[13px] text-ink-dim">
                <Segmented label="Kind of damage" value={drill} onChange={setDrill} items={[{ id: "flood", label: "Flood" }, { id: "wind", label: "Wind" }]} />
                <p className="mt-2">
                  You print a card for every home on the visit list. The true number is sealed until you finish.{" "}
                  {pre.homes > 320 && "For a 90-minute drill, choose about 200 homes: the first wave is then about 50 cards."}
                </p>
              </div>
            )}
            <Button variant="primary" className="mt-4 !h-10" busy={busy} disabled={busy || (name.trim() || auto).length < 2} onClick={() => void draw()}>
              {drill ? "Draw the drill" : "Draw the visit list"}
            </Button>
          </>
        )}

        {rows.length > 0 && (
          <section className="mt-10">
            <h2 className="text-sm font-semibold text-ink">Counts</h2>
            <ul className="mt-2 divide-y divide-line border-y border-line">
              {rows.map((r) => (
                <li key={r.id}>
                  <a href={`#/count/${r.id}`} className="flex min-h-12 items-center gap-3 px-1 py-2 hover:bg-surface-2">
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-semibold text-ink">{r.name}</span>
                      <span className="block text-xs text-ink-dim">
                        {r.example ? "A finished count to look at" : r.finished ? "Finished" : r.open ? "Crews are out" : r.look ? "Between waves" : "Not started"}
                      </span>
                    </span>
                    {r.look && (
                      <span className="tnum shrink-0 text-right text-[13px] text-ink">
                        {n0(r.look.low)} to {n0(r.look.high)}
                      </span>
                    )}
                    <Icon name="chevron" className="h-3.5 w-3.5 text-ink-faint" />
                  </a>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------- //
// one count
// --------------------------------------------------------------------------- //
function One({ id }: { id: string }) {
  const [st, setSt] = useState<CountState | null>(null);
  const [list, setList] = useState<[number, number][]>();
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(
    () => loadCount(id).then((s) => (setSt(s), setErr(null)), (e: Error) => setErr(e.message)),
    [id],
  );
  useEffect(() => void load(), [load]);
  const live = !!st?.open;
  useEffect(() => {
    if (!live) return;
    const t = window.setInterval(() => void load(), 20_000);
    return () => window.clearInterval(t);
  }, [live, load]);
  const sees = !!st?.visits;
  useEffect(() => {
    if (sees) loadCountHomes(id).then(setList, () => setList([]));
  }, [sees, id]);
  const flat = useMemo(() => (st?.visits ?? []).flatMap((s) => s.homes), [st]);
  if (!st)
    return (
      <div className="grid h-full place-items-center p-6 text-sm text-ink-dim">
        {err ? (
          <p>
            {err}.{" "}
            <a href="#/count" className="underline">
              All counts
            </a>
          </p>
        ) : (
          <Spinner />
        )}
      </div>
    );
  return (
    <div className="flex h-full min-h-0 flex-col overflow-y-auto md:flex-row md:overflow-hidden">
      {sees && (
        <section className="relative order-2 h-[60svh] shrink-0 md:order-1 md:h-auto md:min-w-0 md:flex-1" aria-label="Map of the homes">
          <CountMap homes={list} visits={flat} />
        </section>
      )}
      <aside
        className={`order-1 bg-surface md:order-2 md:min-h-0 md:overflow-y-auto ${sees ? "md:w-[408px] md:shrink-0 md:border-l md:border-line" : "mx-auto w-full max-w-xl"}`}
        aria-label="The count"
      >
        <Panel st={st} onState={setSt} onReload={() => void load()} stale={err} />
      </aside>
    </div>
  );
}

const mins = (m: number) => (m < 1.5 ? "1 minute" : `${Math.round(m)} minutes`);

function Panel({ st, onState, onReload, stale }: { st: CountState; onState: (s: CountState) => void; onReload: () => void; stale: string | null }) {
  const [busy, setBusy] = useState(false);
  const [crews, setCrews] = useState("1");
  const run = async (f: () => Promise<CountState | void>) => {
    setBusy(true);
    try {
      const s = await f();
      if (s) onState(s);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const k = st.looks[st.looks.length - 1] as Look | undefined;
  const wave = st.waves[st.waves.length - 1];
  const out = st.open ? (st.visits ?? []).filter((v) => v.wave === wave.n).flatMap((v) => v.homes) : [];
  const done = out.filter((h) => h.outcome).length;
  const left = out.length - done;
  const canWork = !!st.visits && !st.example && !st.finished;
  const a = st.advice;
  const send = (label: string, primary = true) => (
    <div className="flex items-end gap-2">
      <Button variant={primary ? "primary" : "secondary"} className="!h-10" busy={busy} disabled={busy} onClick={() => void run(() => openWave(st.id, Number(crews)))}>
        {label}
      </Button>
      <label className="text-xs text-ink-dim">
        Crews
        <select className="field !h-10 mt-1 block w-16" value={crews} onChange={(e) => setCrews(e.target.value)}>
          {Array.from({ length: 12 }, (_, i) => (
            <option key={i}>{i + 1}</option>
          ))}
        </select>
      </label>
    </div>
  );
  const finish = (
    <Button
      variant={a?.do === "finish" ? "primary" : "ghost"}
      className="!h-10"
      disabled={busy}
      onClick={() => window.confirm("Finish this count? No more visits can be added.") && void run(() => finishCount(st.id))}
    >
      Finish the count
    </Button>
  );
  return (
    <div className="px-4 pb-8 pt-3">
      <a href="#/count" className="-ml-1 inline-flex items-center gap-1 rounded px-1 py-1 text-[13px] text-ink-dim hover:text-ink">
        <Icon name="arrowLeft" className="h-3.5 w-3.5" /> All counts
      </a>
      <h1 className="title-display mt-1 text-[22px] leading-tight text-ink">{st.name}</h1>
      {st.example && <Note>A past disaster, counted again from the calls rescue teams made at the time.</Note>}
      {st.drill && <Note>Drill: the damage is made up. Anyone with this page's link can change it.</Note>}
      {!st.official && !st.example && !st.drill && <Note>Practice: made without a county key. Anyone with this page's link can change it.</Note>}
      {stale && <Note>Not up to date: {stale}</Note>}

      {k ? (
        <>
          <p className="mt-5 text-[15px] text-ink">At least</p>
          <p className="title-display tnum text-[56px] leading-none text-ink">{n0(k.low)}</p>
          <p className="mt-1 text-[15px] text-ink">of {homes(st.homes)} are destroyed or have major damage.</p>
          <p className="mt-2 text-[15px] text-ink-dim">
            Best estimate <b className="tnum text-ink">{n0(k.estimate)}</b>. Range{" "}
            <b className="tnum text-ink">
              {n0(k.low)} to {n0(k.high)}
            </b>
            . Crews found {n0(k.found)} at {homes(k.visited)}.
          </p>
          {st.off_list > 0 && (
            <p className="mt-1 text-[13px] text-ink-dim">
              Not in the number: {n0(st.off_list)} badly damaged {st.off_list === 1 ? "home" : "homes"} that the list does not have.
            </p>
          )}
          {st.asof && !st.example && (
            <p className="mt-1 text-[13px] text-ink-faint">
              Last result {new Date(st.asof.last_result_utc).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}
            </p>
          )}
          {st.result && st.truth != null && (
            <div className="mt-3 border-l-2 border-brand pl-3 text-[15px] text-ink">
              <p>
                The sealed answer: <b className="tnum">{n0(st.truth)}</b> homes.{" "}
                {k.low <= st.truth && st.truth <= k.high ? "It is inside the range." : "It is outside the range. That should happen at most about 1 time in 10."}
              </p>
              <p className="mt-1 text-[13px] text-ink-dim">
                Crews gave {n0(st.result.right)} of {n0(st.result.rated)} cards the right level, and put {n0(st.result.side)} on the right side of the line between minor and major.
                {st.result.minutes.close != null && ` First number after ${mins(st.result.minutes.close)}.`}
              </p>
            </div>
          )}
          {st.truth != null && st.example && (
            <p className="mt-2 text-[15px] text-ink">
              Rescue teams rated all {n0(st.homes)}. The true number was <b className="tnum">{n0(st.truth)}</b>.
            </p>
          )}
          <Narrowing looks={st.looks} truth={st.truth} />
        </>
      ) : (
        <p className="mt-4 text-[15px] text-ink-dim">
          {homes(st.homes)} on the list. {st.source.note}.
        </p>
      )}

      {canWork && (
        <div className="mt-5 border-t border-line pt-4">
          {st.open ? (
            <>
              <p className="tnum text-[15px] text-ink">
                <b>{done}</b> of {homes(out.length)} visited in wave {wave.n}
              </p>
              <div className="bar-track mt-2 h-1.5" role="presentation">
                <div className="bar-fill bg-ink" style={{ width: `${(100 * done) / Math.max(1, out.length)}%` }} />
              </div>
              <CrewLinks id={st.id} crews={wave.crews} drill={!!st.drill} />
              <Results st={st} onState={onState} onReload={onReload} />
              <Button
                className="mt-3 !h-10"
                variant={left ? "secondary" : "primary"}
                busy={busy}
                disabled={busy || !done}
                onClick={() =>
                  (!left || window.confirm(`${homes(left)} not visited yet will count as not reached. Results that arrive later are still added. Close the wave?`)) &&
                  void run(() => closeWave(st.id))
                }
              >
                Close the wave
              </Button>
              <p className="mt-2 text-[13px] text-ink-dim">Results from this wave count once it is closed.</p>
            </>
          ) : !k ? (
            send("Send the first wave")
          ) : a?.do === "finish" ? (
            <>
              <p className="mb-3 text-[15px] text-ink">
                {a.limit ? "More visits would barely narrow this range." : "The range is narrow enough to state."}
              </p>
              {finish}
            </>
          ) : a?.do === "reach" ? (
            <>
              <p className="mb-3 text-[15px] text-ink">
                <b>Next, get to the {homes(a.homes)} nobody could rate.</b> If they are like the others, the range becomes {n0(a.low)} to{" "}
                {n0(a.high)}. The list has only those stops.
              </p>
              <CrewLinks id={st.id} crews={1} redo />
              <Results st={st} onState={onState} onReload={onReload} />
              <div className="mt-3 flex flex-wrap items-end gap-2">
                {send("Send another wave instead", false)}
                {finish}
              </div>
            </>
          ) : (
            <>
              <p className="mb-3 text-[15px] text-ink">
                <b>Next, {a?.do === "wave" ? n0(a.stops) : ""} more stops</b> to narrow the range.
              </p>
              <div className="flex flex-wrap items-end gap-2">
                {send("Send the next wave")}
                {finish}
              </div>
            </>
          )}
          {!st.open && k && a?.do !== "reach" && <Results st={st} onState={onState} onReload={onReload} />}
          {st.rare && !st.open && (
            <p className="mt-3 text-[13px] text-ink-dim">
              Bad damage is rare on this list, so the range stays wide. A smaller place, or a list of reported homes, gives a tighter count.
            </p>
          )}
        </div>
      )}

      {k && (
        <>
          <div className="mt-5 flex flex-wrap gap-2 border-t border-line pt-4">
            <Button className="!h-10" onClick={() => void openPage(st.id, "sheet.html").catch((e: Error) => toast.error(e.message))}>
              Statement to print
            </Button>
            {sees(st) && (
              <Button className="!h-10" onClick={() => void downloadCount(st.id).catch((e: Error) => toast.error(e.message))}>
                Download with visit log
              </Button>
            )}
          </div>
          <div className="mt-4 border-t border-line">
            {st.levels && (
              <Disclosure title="By FEMA level">
                <table className="tnum w-full text-[13px]">
                  <thead>
                    <tr className="text-xs text-ink-faint">
                      <th className="pb-1 text-left font-medium">Level</th>
                      <th className="pb-1 text-right font-medium">Found</th>
                      <th className="pb-1 text-right font-medium">Estimate</th>
                      <th className="pb-1 text-right font-medium">Range</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(Object.entries(st.levels) as [FemaClass, Look][]).reverse().map(([c, v]) => (
                      <tr key={c} className="border-t border-line text-ink">
                        <td className="py-1.5">
                          <span className="flex items-center gap-2">
                            <Swatch c={c} />
                            {FEMA_LABEL[c]}
                          </span>
                        </td>
                        <td className="py-1.5 text-right">{n0(v.found)}</td>
                        <td className="py-1.5 text-right">{n0(v.estimate)}</td>
                        <td className="py-1.5 text-right">
                          {n0(v.low)} to {n0(v.high)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="mt-2 text-xs text-ink-dim">Each level is estimated on its own. These ranges have not been tested on their own.</p>
              </Disclosure>
            )}
            <Disclosure title="How this number is made">
              <div className="space-y-2 text-[13px] leading-relaxed text-ink-dim">
                <p>
                  The homes to visit were drawn at random before anyone went out, more often where damage was likely. Visits decide the
                  number. Imagery and maps only decide where to look.
                </p>
                <p>
                  {st.short
                    ? "Lists this short were checked on parts of past disasters used to build the method. The range held the true number at least 9 times in 10."
                    : 'In 153 past disasters the method had not seen, the range held the true number at least 9 times in 10, and the "at least" figure was right at least 19 times in 20.'}
                </p>
                <p>
                  The range assumes crews rated homes correctly. It does not cover rating mistakes.
                </p>
                <p>
                  Homes nobody could rate widen the range: {n0(k.unreached)} so far. The low end treats them as undamaged, the high end as
                  badly damaged.
                </p>
                <p>
                  It covers these homes only: {st.source.note.charAt(0).toLowerCase() + st.source.note.slice(1)}. It supports a request for a joint
                  damage assessment and does not replace the list of homes FEMA asks for.
                </p>
                <p className="break-all">
                  Drawn {st.created_utc.slice(0, 16).replace("T", " ")} UTC, seed {st.seed}. Fingerprint{" "}
                  <span className="font-mono text-xs">{st.fingerprint}</span>
                </p>
              </div>
            </Disclosure>
          </div>
        </>
      )}
    </div>
  );
}
const sees = (st: CountState) => !!st.visits;
const Note = ({ children }: { children: ReactNode }) => <p className="mt-1 text-[13px] text-ink-dim">{children}</p>;

/** Each wave's range on one scale, so a reader sees it close in. */
function Narrowing({ looks, truth }: { looks: Look[]; truth: number | null }) {
  if (looks.length < 2) return null;
  const max = Math.max(...looks.map((l) => l.high)) * 1.02;
  const x = (v: number) => `${(100 * v) / max}%`;
  return (
    <table className="tnum mt-4 w-full text-[13px]">
      <caption className="pb-1 text-left text-xs text-ink-dim">The range after each wave{truth != null && ", with the true number in orange"}</caption>
      <thead className="sr-only">
        <tr>
          <th>Homes visited</th>
          <th>Range</th>
          <th>From and to</th>
        </tr>
      </thead>
      <tbody>
        {looks.map((l, i) => (
          <tr key={l.wave} className={i === looks.length - 1 ? "font-semibold text-ink" : "text-ink-dim"}>
            <td className="w-16 whitespace-nowrap py-1 pr-2">{n0(l.visited)} visits</td>
            <td className="py-1">
              <div className="relative h-3" aria-hidden>
                <div className="absolute inset-x-0 top-1/2 h-px bg-line" />
                <div
                  className={`absolute inset-y-0 rounded-sm ${i === looks.length - 1 ? "bg-ink" : "bg-ink/30"}`}
                  style={{ left: x(l.low), width: x(l.high - l.low), minWidth: 2 }}
                />
                <div className="absolute inset-y-0 w-0.5 bg-surface" style={{ left: x(l.estimate) }} />
                {truth != null && <div className="absolute -inset-y-1 w-0.5 bg-brand" style={{ left: x(truth) }} />}
              </div>
            </td>
            <td className="w-24 whitespace-nowrap py-1 pl-2 text-right">
              {n0(l.low)} to {n0(l.high)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Results that did not come from a crew's phone. */
function Results({ st, onState, onReload }: { st: CountState; onState: (s: CountState) => void; onReload: () => void }) {
  return (
    <div className="mt-3 border-t border-line">
      <Disclosure title="Load results from Survey123 or CrisisTrack">
        <LoadFile st={st} onState={onState} />
      </Disclosure>
      <Disclosure title="Type in results from paper">
        <TypeIn st={st} onSaved={onReload} />
      </Disclosure>
    </div>
  );
}

function CrewLinks({ id, crews, drill, redo }: { id: string; crews: number; drill?: boolean; redo?: boolean }) {
  const page = (p: string) => void openPage(id, p).catch((e: Error) => toast.error(e.message));
  const send = async (n: number) => {
    const url = `${window.location.origin}${window.location.pathname}#/field/${id}/${n}`;
    try {
      if (navigator.share && matchMedia("(pointer:coarse)").matches) await navigator.share({ url });
      else {
        await navigator.clipboard.writeText(url);
        toast(crews > 1 ? `Link for crew ${n} copied` : "Link copied");
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError") toast("Copy this link", { description: url, duration: 20_000 }); // else they closed the share sheet
    }
  };
  return (
    <ul className="mt-3 space-y-1">
      {Array.from({ length: crews }, (_, i) => i + 1).map((n) => (
        <li key={n} className="flex items-center gap-2 text-sm">
          <span className="flex-1 text-ink">{crews > 1 ? `Crew ${n}` : "Visit list"}</span>
          <a className="rounded px-2 py-1.5 text-ink underline hover:bg-surface-2" href={`#/field/${id}/${n}`}>
            Open
          </a>
          <button className="rounded px-2 py-1.5 text-ink underline hover:bg-surface-2" onClick={() => void send(n)}>
            Copy link
          </button>
          {!redo && (
            <button className="rounded px-2 py-1.5 text-ink underline hover:bg-surface-2" onClick={() => page(`list.html?crew=${n}`)}>
              Print
            </button>
          )}
        </li>
      ))}
      {drill && (
        <li>
          <Button className="mt-1 !h-10" onClick={() => page("cards.html")}>
            Damage cards to print
          </Button>
        </li>
      )}
    </ul>
  );
}
