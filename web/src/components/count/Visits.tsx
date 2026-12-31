/* The crew's side of a count, on a phone: one stop at a time, up to four
 * neighbouring homes, one tap for what was found. Works without signal. */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import {
  discardRefused,
  loadCount,
  OUTCOME_LABEL,
  outcomeHex,
  recordVisit,
  Refused,
  savedList,
  saveList,
  sendProblem,
  useWaiting,
  uuid,
  type CrewList,
  type Outcome,
  type VisitHome,
  type VisitStop,
} from "../../lib/count";
import { queueReport, shrinkPhoto } from "../../lib/county";
import { useKept } from "../../lib/keep";
import { LEVEL_GUIDE } from "../../lib/levels";
import { FEMA_LABEL } from "../../lib/ops";
import { Button, Disclosure, Icon, Spinner } from "../ui/kit";
import { CountMap } from "./CountMap";

const CHOICES: Outcome[] = ["no_damage", "affected", "minor", "major", "destroyed", "unreached", "cannot_tell"];
const KIND: [string, string][] = [
  ["RES1", "House"],
  ["RES2", "Manufactured home"],
  ["RES3", "Apartments"],
];
const describe = (h: VisitHome) => {
  if (/^RES\d/.test(h.what)) return KIND.find(([k]) => h.what.startsWith(k))?.[1] ?? "Home";
  const line = h.what.split(",")[0]; // the crew knows which town it is in
  return (line === line.toUpperCase() ? line.toLowerCase().replace(/(^|\s)[a-z]/g, (c) => c.toUpperCase()) : line) || "Home";
};
const rated = (o: Outcome | null) => !!o && o !== "unreached" && o !== "cannot_tell";
const keyOf = (v: VisitStop) => `${v.wave}/${v.crew}/${v.stop}`;
const feet = (a: { lon: number; lat: number }, b: { lon: number; lat: number }) =>
  Math.hypot((a.lon - b.lon) * 111320 * Math.cos((a.lat * Math.PI) / 180), (a.lat - b.lat) * 110540) * 3.28084;
const far = (ft: number) => (ft < 1000 ? `${Math.round(ft / 10) * 10} ft` : `${(ft / 5280).toFixed(1)} mi`);

export function Visits({ join, canRate, onLeave }: { join?: { id: string; crew: number }; canRate: boolean; onLeave: () => void }) {
  const [list, setList] = useState<CrewList | null>(() => {
    const l = savedList();
    return l && (!join || (l.state.id === join.id && l.crew === join.crew)) ? l : null;
  });
  const [err, setErr] = useState<string | null>(null);
  const waiting = useWaiting();
  const id = join?.id ?? list?.state.id;
  const crew = join?.crew ?? list?.crew ?? 1;

  const refresh = useCallback(async () => {
    if (!id) return;
    try {
      const state = await loadCount(id);
      const next = { state, crew };
      setList(next);
      setErr(null);
      if (!saveList(next)) setErr("This phone will not keep the list. Keep this page open.");
    } catch (e) {
      // no signal, or the server is down: a kept list goes on working, so only
      // a phone without one needs to hear about it
      const said = e instanceof Refused && e.status < 500 ? e.message : null;
      setErr(said ?? (savedList() ? null : "No connection yet. Open this link once with signal, and the list stays on this phone."));
    }
  }, [id, crew]);
  useEffect(() => {
    void refresh();
    const t = window.setInterval(() => void refresh(), 60_000);
    return () => window.clearInterval(t);
  }, [refresh]);

  // between waves the list is the homes nobody could rate, from every wave
  const again = !!list && !list.state.open && list.state.waves.length > 0;
  const redoAt = again ? `${list.state.id}/${list.state.waves.length}` : "";
  const [redo, setRedo] = useState<{ at: string; keys: Set<string> }>({ at: "", keys: new Set() });
  if (redo.at !== redoAt)
    setRedo({
      at: redoAt,
      keys: new Set(again ? (list.state.visits ?? []).filter((v) => v.homes.some((h) => !rated(h.outcome))).map(keyOf) : []),
    });

  const stops = useMemo(() => {
    const st = list?.state;
    if (!st?.visits) return [];
    const mine = new Map(waiting.filter((w) => w.count === st.id && !w.error).map((w) => [w.home, w.level]));
    const last = st.waves.length;
    return st.visits
      .filter((v) => (again ? redo.keys.has(keyOf(v)) : v.wave === last && v.crew === crew))
      .map((v): VisitStop => ({ ...v, homes: v.homes.map((h) => (mine.has(h.id) ? { ...h, outcome: mine.get(h.id)! } : h)) }));
  }, [list, waiting, crew, again, redo]);

  // written into the kept list too, so it still shows once the server has it
  const mark = (home: string, outcome: Outcome) =>
    setList((l) => {
      if (!l) return l;
      const visits = l.state.visits?.map((v) => ({ ...v, homes: v.homes.map((h) => (h.id === home ? { ...h, outcome } : h)) }));
      const next = { ...l, state: { ...l.state, visits } };
      saveList(next);
      return next;
    });

  const leave = () => {
    saveList(null);
    onLeave();
  };
  if (!list)
    return (
      <div className="mt-6 text-sm text-ink-dim">
        {err ? (
          <>
            <p>{err}</p>
            <Button className="mt-3" onClick={leave}>
              Close this list
            </Button>
          </>
        ) : (
          <Spinner />
        )}
      </div>
    );
  const st = list.state;
  const homes = stops.flatMap((s) => s.homes);
  const done = homes.filter((h) => (again ? rated(h.outcome) : h.outcome)).length;
  const refused = waiting.filter((w) => w.error);
  const unsent = waiting.length - refused.length;
  return (
    <div className="mt-4">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="min-w-0 truncate text-[15px] font-semibold text-ink">{st.name}</h2>
        <button className="shrink-0 py-1 text-[13px] text-ink-dim underline hover:text-ink" onClick={leave}>
          Close list
        </button>
      </div>
      <p className="text-[13px] text-ink-dim">
        {st.drill ? "Drill, made-up damage. " : !st.official && "Practice. "}
        {again && `Homes nobody could rate yet: ${homes.length - done} left`}
        {!again && st.waves.length > 0 && `Wave ${st.waves.length}${st.waves[st.waves.length - 1].crews > 1 ? `, crew ${crew}` : ""}. `}
        {!again && (
          <span className="tnum">
            {done} of {homes.length} homes done
          </span>
        )}
        {unsent > 0 && (sendProblem() ? `, ${unsent} not sent` : `, ${unsent} waiting for signal`)}
      </p>
      {unsent > 0 && sendProblem() && <p className="mt-1 text-[13px] text-st-bad">Not sent: {sendProblem()}. The results are safe on this phone.</p>}
      {err && <p className="mt-1 text-[13px] text-st-warn">{err}</p>}
      {refused.length > 0 && (
        <p className="mt-2 text-[13px] text-st-bad">
          {refused.length} not accepted: {refused[0].error}.{" "}
          <button className="underline" onClick={discardRefused}>
            Discard
          </button>
        </p>
      )}
      {!st.visits ? (
        <p className="mt-4 text-sm text-ink-dim">Single homes are shown only with this county's key (Access key, in the menu).</p>
      ) : !stops.length || st.finished ? (
        <p className="mt-4 text-sm text-ink-dim">{st.finished ? "This count is finished." : again ? "Every home sent out so far has been rated. The next wave appears here when it goes out." : "No homes are assigned to this crew yet."}</p>
      ) : (
        <Stops key={`${st.id}-${st.waves.length}-${st.open}-${crew}`} list={list} stops={stops} again={again} canRate={canRate} onMark={mark} />
      )}
    </div>
  );
}

function Stops({ list, stops, again, canRate, onMark }: { list: CrewList; stops: VisitStop[]; again: boolean; canRate: boolean; onMark: (home: string, o: Outcome) => void }) {
  const kept = useKept(useMemo(() => stops.flatMap((s) => s.homes), [stops]));
  const [tried, setTried] = useState<Set<string>>(() => new Set()); // gone back to, and still not reached
  const open = (h: VisitHome) => (again ? !rated(h.outcome) && !tried.has(h.id) : !h.outcome);
  const undone = (s: VisitStop) => s.homes.some(open);
  const [at, setAt] = useState(() => Math.max(0, stops.findIndex(undone)));
  const [homeId, setHomeId] = useState<string | null>(null);
  const [me, setMe] = useState<{ lon: number; lat: number } | null>(null);
  useEffect(() => {
    if (!navigator.geolocation) return;
    const w = navigator.geolocation.watchPosition(
      (p) => setMe({ lon: p.coords.longitude, lat: p.coords.latitude }),
      () => setMe(null),
      { enableHighAccuracy: true, maximumAge: 10_000 },
    );
    return () => navigator.geolocation.clearWatch(w);
  }, []);
  const stop = stops[Math.min(at, stops.length - 1)];
  const home = stop.homes.find((h) => h.id === homeId) ?? stop.homes.find(open) ?? null;
  const next = stops.findIndex((s, i) => i > at && undone(s));
  const after = next >= 0 ? next : stops.findIndex((s, i) => i !== at && undone(s));
  const go = (i: number) => {
    setAt(i);
    setHomeId(null);
  };
  const save = async (level: Outcome, photo?: File) => {
    if (!home) return;
    const id = uuid();
    const now = new Date().toISOString();
    let photoId: string | undefined;
    if (photo) {
      photoId = uuid();
      const fields: Record<string, string> = {
        lon: String(home.lon),
        lat: String(home.lat),
        level,
        notes: `Damage count: ${list.state.name}`.slice(0, 200),
        taken_utc: now,
      };
      if (home.id.startsWith("fd:")) fields.fd_id = home.id.slice(3);
      else if (list.state.source.kind === "area" && list.state.source.area) {
        fields.area = list.state.source.area;
        fields.ncr_id = home.id;
      }
      try {
        await queueReport({ id: photoId, photo: await shrinkPhoto(photo), fields });
      } catch {
        photoId = undefined;
        toast.error("The photo could not be kept on this phone. The level was saved.");
      }
    }
    if (!recordVisit(list.state.id, { id, home: home.id, level, at: now, photo: photoId })) {
      toast.error("This phone could not save that. Write it down.");
      return;
    }
    onMark(home.id, level);
    setTried((t) => new Set(t).add(home.id));
    setHomeId(null);
  };
  return (
    <>
      <div className="mt-3 flex items-center gap-2">
        <Button size="sm" className="!h-10 !w-10" aria-label="Previous stop" disabled={at === 0} onClick={() => go(at - 1)} icon={<Icon name="chevron" className="h-4 w-4 rotate-180" />} />
        <div className="flex-1 text-center text-sm font-semibold text-ink">
          Stop {at + 1} of {stops.length}
          {me && <span className="ml-2 font-normal text-ink-dim">{far(feet(me, stop.homes[0]))} away</span>}
        </div>
        <Button size="sm" className="!h-10 !w-10" aria-label="Next stop" disabled={at >= stops.length - 1} onClick={() => go(at + 1)} icon={<Icon name="chevron" className="h-4 w-4" />} />
      </div>
      <div className="relative mt-2 h-44 overflow-hidden rounded border border-line">
        <CountMap visits={stop.homes} selected={home?.id} onPick={setHomeId} me={me} close />
      </div>
      {!canRate ? (
        <p className="mt-4 text-sm text-ink-dim">Your key can look but not record visits.</p>
      ) : home ? (
        <Rate key={home.id} n={stop.homes.indexOf(home) + 1} home={home} photos={list.state.official} onSave={save} />
      ) : after >= 0 ? (
        <Button variant="primary" className="mt-4 !h-12 w-full text-base" onClick={() => go(after)}>
          Next stop
        </Button>
      ) : (
        <p className="mt-4 text-sm font-semibold text-ink">Every home on this list is done.</p>
      )}
      <ul className="mt-5 divide-y divide-line border-y border-line">
        {stop.homes.map((h, i) => (
          <li key={h.id}>
            <button
              className={`flex min-h-12 w-full items-center gap-3 px-2 text-left text-sm ${h.id === home?.id ? "bg-surface-2" : ""}`}
              aria-pressed={h.id === home?.id}
              onClick={() => setHomeId(h.id)}
            >
              <span className="tnum w-4 font-mono text-ink-dim">{i + 1}</span>
              <span className="tnum font-semibold text-ink">{h.code}</span>
              <span className="min-w-0 flex-1 truncate text-ink">{describe(h)}</span>
              {h.outcome ? (
                <span className="inline-flex items-center gap-1.5 text-ink">
                  <Chip o={h.outcome} />
                  {OUTCOME_LABEL[h.outcome]}
                </span>
              ) : (
                <span className="text-ink-faint">To visit</span>
              )}
            </button>
          </li>
        ))}
      </ul>
      <a
        className="mt-4 inline-block py-1 text-[13px] text-ink-dim underline hover:text-ink"
        href={`https://maps.apple.com/?daddr=${stop.homes[0].lat},${stop.homes[0].lon}`}
        target="_blank"
        rel="noreferrer"
      >
        Directions to this stop
      </a>
      <p className="mt-2 text-[13px] text-ink-dim">{kept
          ? "This list is on your phone. It opens without signal, even after the page is closed. Results send themselves later."
          : "Going where there is no signal? Keep this page open. Results stay on this phone and send themselves later."}</p>
    </>
  );
}

const Chip = ({ o }: { o: Outcome }) => (
  <span
    className={`h-3 w-3 shrink-0 rounded-sm ${outcomeHex(o) ? "" : "border border-dashed border-ink-faint"}`}
    style={{ background: outcomeHex(o) ?? undefined }}
    aria-hidden
  />
);

function Rate({ n, home, photos, onSave }: { n: number; home: VisitHome; photos: boolean; onSave: (l: Outcome, photo?: File) => Promise<void> }) {
  const [level, setLevel] = useState<Outcome | null>(null);
  const [busy, setBusy] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const save = async (l: Outcome, p?: File) => {
    setBusy(true);
    await onSave(l, p);
    setBusy(false);
    setLevel(null);
  };
  const needsPhoto = photos && (level === "major" || level === "destroyed");
  if (needsPhoto)
    return (
      <div className="mt-4">
        <p className="text-sm font-semibold text-ink">
          Home {n}: {OUTCOME_LABEL[level]}. FEMA will ask for a photo.
        </p>
        <input ref={file} type="file" accept="image/*" capture="environment" className="sr-only" aria-label="Photo of the home" onChange={(e) => e.target.files?.[0] && void save(level, e.target.files[0])} />
        <Button variant="primary" className="mt-2 !h-12 w-full text-base" busy={busy} onClick={() => file.current?.click()}>
          Take the photo and save
        </Button>
        <div className="mt-2 flex justify-between">
          <Button variant="ghost" className="!h-11" onClick={() => setLevel(null)}>
            Back
          </Button>
          <Button variant="ghost" className="!h-11" disabled={busy} onClick={() => void save(level)}>
            Save without a photo
          </Button>
        </div>
      </div>
    );
  return (
    <div className="mt-4">
      <p className="text-sm font-semibold text-ink">
        Home {n} ({home.code}), {describe(home)}{home.outcome && <span className="font-normal text-ink-dim">. Now: {OUTCOME_LABEL[home.outcome]}</span>}
      </p>
      <div className="mt-2 grid grid-cols-2 gap-2">
        {CHOICES.map((o) => (
          <button
            key={o}
            disabled={busy}
            className="flex min-h-12 items-center gap-2 rounded border border-line-strong px-3 text-left text-sm text-ink hover:bg-surface-2"
            onClick={() => (photos && (o === "major" || o === "destroyed") ? setLevel(o) : void save(o))}
          >
            <Chip o={o} />
            {OUTCOME_LABEL[o]}
          </button>
        ))}
      </div>
      <div className="mt-2">
        <Disclosure title="Which level?">
          <LevelGuide mobile={/^RES2/.test(home.what)} />
        </Disclosure>
      </div>
    </div>
  );
}

/** FEMA's own line between the levels; manufactured homes have a different one. */
function LevelGuide({ mobile }: { mobile: boolean }) {
  const [mh, setMh] = useState(mobile);
  return (
    <div className="text-[13px]">
      <label className="flex items-center gap-2 text-ink">
        <input type="checkbox" className="h-4 w-4" checked={mh} onChange={(e) => setMh(e.target.checked)} />
        Manufactured home
      </label>
      <dl className="mt-2 space-y-2">
        {LEVEL_GUIDE.map(([c, house, manufactured]) => (
          <div key={c}>
            <dt className="flex items-center gap-1.5 font-semibold text-ink">
              <Chip o={c} />
              {FEMA_LABEL[c]}
            </dt>
            <dd className="text-ink-dim">{mh ? manufactured : house}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 text-xs text-ink-faint">FEMA Preliminary Damage Assessment Guide, July 2025</p>
    </div>
  );
}
