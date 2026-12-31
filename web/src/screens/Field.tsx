/* Field: photograph a building, rate it, send it. Built for a phone in one
 * hand, on a weak signal: the building comes from a list (no map tiles
 * needed), every report waits in an outbox on the phone until the server has
 * it, and a resend never files twice. */
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { Button, Empty, Icon, Segmented, Spinner, Tabs, Tag } from "../components/ui/kit";
import { API_URL } from "../lib/catalog";
import { authHeaders, FEMA_HEX, type FemaClass } from "../lib/ops";
import { Visits } from "../components/count/Visits";
import { savedList } from "../lib/count";
import { PlaceSearch, type Place } from "../components/ui/PlaceSearch";
import {
  discardPending,
  flushOutbox,
  LEVEL_LABEL,
  LEVELS,
  loadFieldSummary,
  loadMeInField,
  savedMe,
  loadNearby,
  loadReports,
  onOutboxChange,
  pendingReports,
  queueReport,
  reportPhoto,
  reviewReport,
  shrinkPhoto,
  suggestLevel,
  usd,
  type FieldReport,
  type FieldSummary,
  type Level,
  type Me,
  type NearBuilding,
  type Pending,
} from "../lib/county";

type Tab = "visits" | "new" | "reports";

const USE: [string, string][] = [
  ["RES1", "Single-family home"],
  ["RES2", "Manufactured home"],
  ["RES3", "Multi-family"],
  ["COM", "Commercial"],
  ["IND", "Industrial"],
  ["GOV", "Government"],
  ["EDU", "School"],
  ["REL", "Church"],
  ["AGR", "Farm building"],
];
const occLabel = (occ: string | null) => USE.find(([k]) => (occ ?? "").startsWith(k))?.[1] ?? "Building";
const areaName = (a: string | null) => (a ? a.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()) : "");

function uuid(): string {
  return crypto.randomUUID ? crypto.randomUUID() : `${Date.now().toString(16)}-${Math.random().toString(16).slice(2)}`;
}

function useOutbox() {
  const [items, setItems] = useState<Pending[]>([]);
  useEffect(() => {
    const load = () => void pendingReports().then(setItems).catch(() => setItems([]));
    load();
    const off = onOutboxChange(load);
    const t = window.setInterval(() => void flushOutbox(), 30_000);
    void flushOutbox();
    return () => {
      off();
      window.clearInterval(t);
    };
  }, []);
  return items;
}

export default function Field({ join }: { join?: { id: string; crew: number } }) {
  // a crew on a count gets its visit list first; everyone else never sees that tab
  const [visits, setVisits] = useState(() => !!join || !!savedList());
  const [tab, setTab] = useState<Tab>(visits ? "visits" : "new");
  const [me, setMe] = useState<Me | null | "none">(savedMe);
  const outbox = useOutbox();
  useEffect(() => {
    // an open server answers without a key; otherwise /me needs one
    void loadMeInField().then(setMe);
  }, []);

  if (me === null)
    return (
      <div className="grid h-full place-items-center">
        <Spinner />
      </div>
    );
  if (me === "none")
    return (
      <div className="mx-auto max-w-lg p-4">
        <Empty icon="key" title="Sign in to file field reports">
          Ask your county admin for your own NC Recon key, then paste it under Access key in the menu, top right.
        </Empty>
      </div>
    );
  const canWrite = me.role !== "viewer";
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-lg px-4 pb-10 pt-3">
        <div className="flex items-baseline justify-between">
          <h1 className="title-display text-[20px] text-ink">Field</h1>
          {me.keyed && (
            <span className="text-xs text-ink-faint">
              {me.name} · {me.role}
            </span>
          )}
        </div>
        <Outbox items={outbox} />
        <Tabs
          className="mt-2"
          label="Field"
          value={tab}
          onChange={setTab}
          items={[
            { id: "visits", label: "Visits", hidden: !visits },
            { id: "new", label: "New report", hidden: !canWrite },
            { id: "reports", label: "Reports" },
          ]}
        />
        {tab === "visits" ? (
          <Visits
            join={join}
            canRate={canWrite}
            onLeave={() => {
              setVisits(false);
              setTab("new");
              window.history.replaceState(null, "", "#/field");
            }}
          />
        ) : tab === "new" && canWrite ? <Capture keyed={!!me.keyed} /> : <Reports me={me} />}
      </div>
    </div>
  );
}

function Outbox({ items }: { items: Pending[] }) {
  const [busy, setBusy] = useState(false);
  if (!items.length) return null;
  const bad = items.filter((i) => i.error);
  return (
    <div className="mt-3 rounded border border-st-warn/40 bg-st-warn/10 p-2.5 text-[13px]">
      <div className="flex items-center gap-2">
        <Icon name="clock" className="text-st-warn" />
        <span className="flex-1 text-ink">
          {items.length - bad.length > 0 && `${items.length - bad.length} waiting to send`}
          {bad.length > 0 && `${items.length - bad.length > 0 ? " · " : ""}${bad.length} not accepted`}
        </span>
        <Button
          size="sm"
          busy={busy}
          onClick={async () => {
            setBusy(true);
            const r = await flushOutbox();
            setBusy(false);
            toast(r.sent ? `Sent ${r.sent}` : navigator.onLine ? "The server did not take them yet" : "No signal yet");
          }}
        >
          Send now
        </Button>
      </div>
      {bad.map((b) => (
        <div key={b.id} className="mt-1.5 flex items-center gap-2 text-xs text-ink-dim">
          <span className="flex-1">{b.error}</span>
          <button className="text-ink-faint underline hover:text-ink" onClick={() => void discardPending(b.id)}>
            Discard
          </button>
        </div>
      ))}
    </div>
  );
}

// --------------------------------------------------------------------------- //
// capture
// --------------------------------------------------------------------------- //
interface Fix {
  lon: number;
  lat: number;
  acc: number;
}

function useLocation() {
  const [fix, setFix] = useState<Fix | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!navigator.geolocation) {
      setErr("This browser cannot share a location");
      return;
    }
    const id = navigator.geolocation.watchPosition(
      (p) => {
        setErr(null);
        setFix({ lon: p.coords.longitude, lat: p.coords.latitude, acc: p.coords.accuracy });
      },
      (e) => setErr(e.code === 1 ? "Location is blocked. Allow it for this site in the browser settings." : "No location fix yet"),
      { enableHighAccuracy: true, maximumAge: 10_000, timeout: 30_000 },
    );
    return () => navigator.geolocation.clearWatch(id);
  }, [n]);
  return { fix, err, retry: () => setN((v) => v + 1) };
}

function Capture({ keyed }: { keyed: boolean }) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [photo, setPhoto] = useState<Blob | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [taken, setTaken] = useState<string | null>(null);
  const { fix: gps, err, retry } = useLocation();
  // a phone that will not share its location, or a report made from a desk
  const [place, setPlace] = useState<Place | null>(null);
  const [finding, setFinding] = useState(false);
  const fix: Fix | null = useMemo(() => (place ? { lon: place.lon, lat: place.lat, acc: 30 } : gps), [place, gps]);
  const [near, setNear] = useState<NearBuilding[] | null>(null);
  const [aiOn, setAiOn] = useState(false);
  const [pick, setPick] = useState<string>("auto");
  const [level, setLevel] = useState<Level | null>(null);
  const [sugg, setSugg] = useState<{ level?: Level; reason?: string; model?: string; error?: string } | null>(null);
  const [suggBusy, setSuggBusy] = useState(false);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const askedAt = useRef<string>("");

  // buildings near the fix (online only); refreshed when the fix moves ~10 m
  useEffect(() => {
    if (!fix || !navigator.onLine) return;
    const key = `${fix.lon.toFixed(4)},${fix.lat.toFixed(4)}`;
    if (askedAt.current === key) return;
    askedAt.current = key;
    loadNearby(fix.lon, fix.lat).then(
      (r) => {
        setNear(r.buildings);
        setAiOn(r.ai);
      },
      () => setNear(null),
    );
  }, [fix]);

  useEffect(() => () => (preview ? URL.revokeObjectURL(preview) : undefined), [preview]);

  const onFile = useCallback(
    async (f: File | undefined) => {
      if (!f) return;
      const small = await shrinkPhoto(f);
      setPhoto(small);
      setPreview(URL.createObjectURL(small));
      setTaken(new Date(f.lastModified || Date.now()).toISOString());
      setSugg(null);
      if (aiOn && navigator.onLine) {
        setSuggBusy(true);
        const s = await suggestLevel(small);
        setSuggBusy(false);
        setSugg(s);
        if (s.level) setLevel((cur) => cur ?? s.level!);
      }
    },
    [aiOn],
  );

  const chosen = useMemo(() => near?.find((b) => (b.ncr_id ?? `fd${b.fd_id}`) === pick) ?? null, [near, pick]);

  const reset = () => {
    setPhoto(null);
    setPreview(null);
    setLevel(null);
    setSugg(null);
    setNotes("");
    setPick("auto");
    setPlace(null);
    setFinding(false);
    if (fileRef.current) fileRef.current.value = "";
  };

  const submit = async () => {
    if (!photo || !fix || !level) return;
    setBusy(true);
    const fields: Record<string, string> = {
      lon: String(fix.lon),
      lat: String(fix.lat),
      accuracy_m: String(Math.round(fix.acc)),
      level,
      notes,
      taken_utc: taken ?? new Date().toISOString(),
    };
    if (chosen?.area) fields.area = chosen.area;
    if (chosen?.ncr_id) fields.ncr_id = chosen.ncr_id;
    if (chosen?.fd_id != null) fields.fd_id = String(chosen.fd_id);
    if (sugg?.level) {
      fields.ai_level = sugg.level;
      if (sugg.model) fields.ai_model = sugg.model;
    }
    try {
      await queueReport({ id: uuid(), photo, fields });
      toast(navigator.onLine ? "Report saved. Sending…" : "Saved on this phone. It sends when you have signal.");
      reset();
    } catch {
      toast.error("Could not save the report on this phone");
    } finally {
      setBusy(false);
    }
  };

  const ready = !!photo && !!fix && !!level;
  return (
    <div className="mt-4 space-y-5">
      {/* 1. photo */}
      <section>
        <StepTitle n={1} done={!!photo}>
          Photo
        </StepTitle>
        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          capture="environment"
          className="sr-only"
          id="field-photo"
          onChange={(e) => void onFile(e.target.files?.[0])}
        />
        {preview ? (
          <div className="mt-2 flex items-start gap-3">
            <img src={preview} alt="The photo for this report" className="h-28 w-28 rounded border border-line object-cover" />
            <label htmlFor="field-photo" className={`${btnLike} mt-1`}>
              Retake
            </label>
          </div>
        ) : (
          <label
            htmlFor="field-photo"
            className="mt-2 flex h-28 cursor-pointer flex-col items-center justify-center gap-1.5 rounded border border-dashed border-line-strong text-sm text-ink-dim hover:bg-surface-2"
          >
            <Icon name="plus" className="h-5 w-5" />
            Take a photo of the building
          </label>
        )}
      </section>

      {/* 2. building */}
      <section>
        <StepTitle n={2} done={!!fix}>
          Building
        </StepTitle>
        {!fix ? (
          <div className="mt-2 flex items-center gap-2 text-[13px] text-ink-dim">
            {err ? (
              <>
                <Icon name="alert" className="text-st-warn" />
                <span className="flex-1">{err}</span>
                <Button size="sm" onClick={retry}>
                  Try again
                </Button>
              </>
            ) : (
              <>
                <Spinner /> Finding your location…
              </>
            )}
          </div>
        ) : (
          <>
            <p className="mt-1 text-xs text-ink-faint">
              {place ? (
                <>At {place.label}</>
              ) : (
                <>
                  Location within about {Math.round(fix.acc * 3.28)} ft
                  {fix.acc > 40 && " (move into the open for a better fix)"}
                </>
              )}
            </p>
            <div className="mt-2 space-y-1.5" role="radiogroup" aria-label="Which building">
              <Choice on={pick === "auto"} onClick={() => setPick("auto")}>
                <span className="text-ink">The nearest building</span>
                <span className="text-xs text-ink-faint">
                  {near === null ? "found when the report is sent" : near.length ? "" : "none known within 400 ft"}
                </span>
              </Choice>
              {(near ?? []).map((b) => {
                const id = b.ncr_id ?? `fd${b.fd_id}`;
                return (
                  <Choice key={id} on={pick === id} onClick={() => setPick(id)}>
                    <span className="flex items-center gap-2 text-ink">
                      {occLabel(b.occupancy)}
                      <span className="tnum font-mono text-xs text-ink-faint">{Math.round(b.distance_m * 3.28)} ft</span>
                    </span>
                    <span className="text-xs text-ink-faint">
                      {b.area ? areaName(b.area) : "County baseline"}
                      {b.level && ` · from imagery: ${LEVEL_LABEL[b.level]}`}
                    </span>
                  </Choice>
                );
              })}
            </div>
          </>
        )}
      </section>

      {(err || finding || place) && !(!finding && place) ? (
        <div className="-mt-2">
          <PlaceSearch
            label={err ? "Or type the building's address" : "Address of the building"}
            placeholder="200 Main St, Marion NC"
            onPick={(p) => {
              setPlace(p);
              setFinding(false);
            }}
          />
        </div>
      ) : (
        fix && (
          <button type="button" className="-mt-2 block py-1 text-[13px] font-medium text-accent hover:underline" onClick={() => setFinding(true)}>
            Not here? Use an address
          </button>
        )
      )}

      {/* 3. level */}
      <section>
        <StepTitle n={3} done={!!level}>
          Damage
        </StepTitle>
        {suggBusy && (
          <p className="mt-1 flex items-center gap-2 text-xs text-ink-faint">
            <Spinner /> Looking at the photo…
          </p>
        )}
        {sugg?.level && (
          <p className="mt-1 text-xs text-ink-dim">
            Suggested: <b className="text-ink">{LEVEL_LABEL[sugg.level]}</b>
            {sugg.reason && `. ${sugg.reason}`} You decide.
          </p>
        )}
        <div className="mt-2 grid grid-cols-2 gap-2 min-[420px]:grid-cols-3">
          {LEVELS.map((l) => (
            <button
              key={l}
              type="button"
              aria-pressed={level === l}
              onClick={() => setLevel(l)}
              className={`flex h-12 items-center gap-2 rounded border px-3 text-left text-sm ${
                level === l ? "border-accent bg-accent-soft font-semibold text-ink" : "border-line text-ink-dim hover:bg-surface-2"
              }`}
            >
              {l !== "cannot_tell" ? (
                <span className="h-3 w-3 shrink-0 rounded-sm" style={{ background: FEMA_HEX[l as FemaClass] }} />
              ) : (
                <span className="h-3 w-3 shrink-0 rounded-sm border border-dashed border-ink-faint" />
              )}
              {LEVEL_LABEL[l]}
            </button>
          ))}
        </div>
      </section>

      {/* 4. notes */}
      <section>
        <label htmlFor="field-notes" className="text-sm font-semibold text-ink">
          Notes <span className="font-normal text-ink-faint">(optional)</span>
        </label>
        <textarea
          id="field-notes"
          rows={2}
          maxLength={1000}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          className="field mt-1.5 min-h-16"
          placeholder="Water line height, people still inside, road blocked…"
        />
      </section>

      <Button variant="primary" className="h-12 w-full justify-center text-base" disabled={!ready} busy={busy} onClick={() => void submit()}>
        Save report
      </Button>
      {!ready && (
        <p className="-mt-3 text-center text-xs text-ink-faint">
          {!photo ? "Take a photo to start" : !fix ? "Add the location or an address" : "Choose a damage level"}
        </p>
      )}
      {!keyed && (
        <p className="text-center text-xs text-ink-faint">
          The county confirms this before it counts. Only the county sees the photo and notes. In danger? Call 911.
        </p>
      )}
    </div>
  );
}

const btnLike =
  "inline-flex h-8 cursor-pointer items-center gap-1.5 rounded border border-line-strong bg-surface px-3 text-[13px] text-ink hover:bg-surface-2";

function StepTitle({ n, done, children }: { n: number; done: boolean; children: string }) {
  return (
    <h2 className="flex items-center gap-2 text-sm font-semibold text-ink">
      <span
        className={`grid h-5 w-5 place-items-center rounded-full font-mono text-[11px] ${
          done ? "bg-st-ok/15 text-st-ok" : "border border-line-strong text-ink-dim"
        }`}
      >
        {done ? <Icon name="check" className="h-3 w-3" /> : n}
      </span>
      {children}
    </h2>
  );
}

function Choice({ on, onClick, children }: { on: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={on}
      onClick={onClick}
      className={`flex w-full flex-col items-start rounded border px-3 py-2 text-left text-sm ${
        on ? "border-accent bg-accent-soft" : "border-line hover:bg-surface-2"
      }`}
    >
      {children}
    </button>
  );
}

// --------------------------------------------------------------------------- //
// reports
// --------------------------------------------------------------------------- //
async function downloadReferrals(): Promise<void> {
  const r = await fetch(`${API_URL}/ops/field/referrals.csv`, { headers: authHeaders() });
  if (!r.ok) throw new Error(`volunteer list failed (${r.status})`);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await r.blob());
  a.download = "ncrecon-volunteer-referrals.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

function Reports({ me }: { me: Me }) {
  const [status, setStatus] = useState<"" | "unconfirmed" | "confirmed" | "unrated">("");
  const [rows, setRows] = useState<FieldReport[] | null>(null);
  const [sum, setSum] = useState<FieldSummary | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    setRows(null);
    loadReports({ status }).then(setRows, (e: Error) => setErr(e.message));
    loadFieldSummary().then(setSum, () => setSum(null));
  }, [status, n]);
  useEffect(() => onOutboxChange(() => setN((v) => v + 1)), []);
  return (
    <div className="mt-4">
      {sum && (
        <div className="grid grid-cols-2 gap-3 rounded border border-line p-3">
          <div>
            <div className="text-xs text-ink-dim">Major or Destroyed</div>
            <div className="tnum font-mono text-2xl font-semibold text-ink">{sum.major_or_destroyed}</div>
          </div>
          <div>
            <div className="text-xs text-ink-dim" title={sum.loss_usd.method}>
              Building losses
            </div>
            {sum.loss_usd.buildings_valued ? (
              <div className="tnum font-mono text-lg font-semibold text-ink">
                {usd(sum.loss_usd.low)}–{usd(sum.loss_usd.high)}
              </div>
            ) : (
              <div className="mt-1 text-xs text-ink-faint">{sum.buildings ? "Load this county's buildings under County first" : "None confirmed yet"}</div>
            )}
          </div>
          <div className="col-span-2 flex flex-wrap items-center justify-between gap-2 text-xs text-ink-faint">
            <span>
              {sum.buildings} {sum.buildings === 1 ? "building" : "buildings"} confirmed
              {sum.unconfirmed > 0 && ` · ${sum.unconfirmed} to check`}
            </span>
            {me.role !== "viewer" && me.keyed && (
              <button
                onClick={() => void downloadReferrals().catch((e: Error) => toast.error(e.message))}
                title="Homes needing muck-out, tarps, trees or debris help, for NC VOAD partners. No names, notes or photos."
                className="h-7 whitespace-nowrap rounded border border-line px-3 text-ink-dim hover:text-ink"
              >
                Volunteer list (CSV)
              </button>
            )}
          </div>
        </div>
      )}
      <div className="mt-3">
        <Segmented
          label="Show"
          value={status}
          onChange={setStatus}
          items={[
            { id: "", label: "All" },
            { id: "unconfirmed", label: "To check" },
            { id: "confirmed", label: "Confirmed" },
            { id: "unrated", label: "Can't tell" },
          ]}
        />
      </div>
      {!me.keyed && !!rows?.length && (
        <p className="mt-3 text-xs text-ink-faint">Photos, notes and confirming a report need a county key (Access key, in the menu).</p>
      )}
      {err && <p className="mt-3 text-sm text-st-bad">{err}</p>}
      {rows === null && !err && <div className="skel mt-3 h-24" />}
      {rows?.length === 0 && (
        <p className="mt-4 text-sm text-ink-dim">No reports{status ? " with this status" : " yet"}.</p>
      )}
      <ul className="mt-3 space-y-2">
        {rows?.map((r) => (
          <ReportRow key={r.id} r={r} canReview={me.role !== "viewer" && !!me.keyed} onChanged={() => setN((v) => v + 1)} />
        ))}
      </ul>
    </div>
  );
}

function ReportRow({ r, canReview, onChanged }: { r: FieldReport; canReview: boolean; onChanged: () => void }) {
  const [src, setSrc] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!canReview) return; // photos are private: only a key opens them
    let url: string | null = null;
    reportPhoto(r.id).then((u) => setSrc((url = u)), () => setSrc(null));
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [r.id, canReview]);
  const when = new Date(r.taken_utc || r.received_utc);
  return (
    <li className="rounded border border-line p-2.5">
      <div className="flex gap-3">
        {src ? (
          <img src={src} alt="" className="h-16 w-16 shrink-0 rounded object-cover" />
        ) : canReview ? (
          <div className="h-16 w-16 shrink-0 rounded bg-surface-2" />
        ) : null}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-sm font-semibold text-ink">{LEVEL_LABEL[r.level]}</span>
            {r.status === "unconfirmed" && <Tag tone="review">To check</Tag>}
            {r.remote_level && r.remote_level !== r.level && r.level !== "cannot_tell" && (
              <span className="text-xs text-ink-faint">imagery said {LEVEL_LABEL[r.remote_level]}</span>
            )}
          </div>
          <div className="truncate text-xs text-ink-dim">
            {r.area ? areaName(r.area) : r.county_fips ? "County baseline" : "Not linked to a building"}
          </div>
          <div className="truncate text-xs text-ink-faint">
            {r.reporter ? `${r.reporter} · ` : ""}{when.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}
          </div>
          {r.notes && <p className="mt-1 text-xs text-ink-dim">{r.notes}</p>}
        </div>
      </div>
      {canReview && (
        <div className="mt-2">
          {!open ? (
            <button className="text-xs text-accent hover:underline" onClick={() => setOpen(true)}>
              {r.status === "confirmed" ? "Correct the level" : "Confirm a level"}
            </button>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {LEVELS.map((l) => (
                <button
                  key={l}
                  className="h-8 rounded border border-line px-2.5 text-xs text-ink hover:bg-surface-2"
                  onClick={async () => {
                    try {
                      await reviewReport(r.id, l);
                      toast(`Set to ${LEVEL_LABEL[l]}`);
                      onChanged();
                    } catch (e) {
                      toast.error((e as Error).message);
                    }
                  }}
                >
                  {LEVEL_LABEL[l]}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </li>
  );
}
