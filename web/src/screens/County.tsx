/* County: the before and after of a disaster, around the assessment itself.
 *   Baseline   every building in the county, before anything happens
 *   Recovery   debris loads hauled and FEMA Public Assistance projects
 *   Team       one key per person (admin only) */
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { toast } from "sonner";
import { Button, Empty, Spinner, Tabs, Tag } from "../components/ui/kit";
import { responderToken } from "../lib/ops";
import {
  addRecord,
  buildBaseline,
  downloadRecovery,
  issueKey,
  loadBaselines,
  loadCountyHistory,
  loadIncidents,
  loadKeys,
  loadMe,
  loadRecovery,
  revokeKey,
  updateRecord,
  usd,
  voidRecord,
  type BaselineSummary,
  type CountyHistory,
  type DebrisLoad,
  type Me,
  type PaProject,
  type RecoverySummary,
  type Role,
  type TeamKey,
} from "../lib/county";

type Tab = "baseline" | "recovery" | "team";

// NC counties by FIPS (Census order: odd numbers 001..199)
const NC = [
  "Alamance", "Alexander", "Alleghany", "Anson", "Ashe", "Avery", "Beaufort", "Bertie", "Bladen", "Brunswick",
  "Buncombe", "Burke", "Cabarrus", "Caldwell", "Camden", "Carteret", "Caswell", "Catawba", "Chatham", "Cherokee",
  "Chowan", "Clay", "Cleveland", "Columbus", "Craven", "Cumberland", "Currituck", "Dare", "Davidson", "Davie",
  "Duplin", "Durham", "Edgecombe", "Forsyth", "Franklin", "Gaston", "Gates", "Graham", "Granville", "Greene",
  "Guilford", "Halifax", "Harnett", "Haywood", "Henderson", "Hertford", "Hoke", "Hyde", "Iredell", "Jackson",
  "Johnston", "Jones", "Lee", "Lenoir", "Lincoln", "McDowell", "Macon", "Madison", "Martin", "Mecklenburg",
  "Mitchell", "Montgomery", "Moore", "Nash", "New Hanover", "Northampton", "Onslow", "Orange", "Pamlico",
  "Pasquotank", "Pender", "Perquimans", "Person", "Pitt", "Polk", "Randolph", "Richmond", "Robeson", "Rockingham",
  "Rowan", "Rutherford", "Sampson", "Scotland", "Stanly", "Stokes", "Surry", "Swain", "Transylvania", "Tyrrell",
  "Union", "Vance", "Wake", "Warren", "Washington", "Watauga", "Wayne", "Wilkes", "Wilson", "Yadkin", "Yancey",
].map((name, i) => ({ fips: `37${String(2 * i + 1).padStart(3, "0")}`, name }));

export default function County() {
  const [me, setMe] = useState<Me | null | "none">(null);
  const [tab, setTab] = useState<Tab>("recovery");
  useEffect(() => {
    if (!responderToken()) return setMe("none");
    loadMe().then(setMe, () => setMe("none"));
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
        <Empty icon="key" title="Sign in to see county records">
          Paste your NC Recon key with the key button at the top right.
        </Empty>
      </div>
    );
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl px-4 pb-10 pt-3">
        <h1 className="title-display text-[20px] text-ink">County</h1>
        <Tabs
          className="mt-2"
          label="County"
          value={tab}
          onChange={setTab}
          items={[
            { id: "recovery", label: "Recovery" },
            { id: "baseline", label: "Baseline" },
            { id: "team", label: "Team", hidden: me.role !== "admin" },
          ]}
        />
        {tab === "baseline" && <Baseline me={me} />}
        {tab === "recovery" && <Recovery me={me} />}
        {tab === "team" && me.role === "admin" && <Team />}
      </div>
    </div>
  );
}

function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div>
      <div className="text-xs text-ink-dim">{label}</div>
      <div className="tnum font-mono text-xl font-semibold text-ink">{value}</div>
      {sub && <div className="text-xs text-ink-faint">{sub}</div>}
    </div>
  );
}

const n0 = (n: number) => n.toLocaleString();

// --------------------------------------------------------------------------- //
// baseline
// --------------------------------------------------------------------------- //
function Baseline({ me }: { me: Me }) {
  const [rows, setRows] = useState<BaselineSummary[] | null>(null);
  const [fips, setFips] = useState("37199");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const load = () => loadBaselines().then(setRows, (e: Error) => toast.error(e.message));
  useEffect(() => void load(), []);
  return (
    <div className="mt-4">
      <p className="max-w-[65ch] text-sm text-ink-dim">
        A record of every building in the county from the USACE National Structure Inventory: use, stories, value
        and flood zone. With it in place, inspectors can file reports on day one and every confirmed report carries
        a dollar value.
      </p>
      {me.role === "admin" && (
        <form
          className="mt-3 flex flex-wrap items-end gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            try {
              const s = await buildBaseline(fips);
              toast(`${s.county} County: ${n0(s.buildings)} buildings`);
              await load();
            } catch (err) {
              toast.error((err as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <label className="text-xs font-medium text-ink-dim">
            County
            <select className="field mt-1 w-48" value={fips} onChange={(e) => setFips(e.target.value)}>
              {NC.map((c) => (
                <option key={c.fips} value={c.fips}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
          <Button type="submit" variant="primary" busy={busy}>
            {busy ? "Building (a minute or two)" : "Build baseline"}
          </Button>
        </form>
      )}
      {rows === null && <div className="skel mt-4 h-20" />}
      {rows?.length === 0 && <p className="mt-4 text-sm text-ink-dim">No county baseline yet.</p>}
      <History />
      <ul className="mt-4 space-y-2">
        {rows?.map((b) => (
          <li key={b.fips} className="rounded border border-line p-3">
            <button className="flex w-full items-baseline justify-between text-left" onClick={() => setOpen(open === b.fips ? null : b.fips)}>
              <span className="text-sm font-semibold text-ink">{b.county} County</span>
              <span className="text-xs text-ink-faint">as of {b.generated_utc.slice(0, 10)}</span>
            </button>
            <div className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Stat label="Buildings" value={n0(b.buildings)} />
              <Stat label="Value" value={usd(b.value_usd)} />
              <Stat label="In a flood zone" value={n0(b.in_flood_zone)} />
              <Stat label="People at night" value={n0(b.night_population)} />
            </div>
            {open === b.fips && (
              <table className="tnum mt-3 w-full text-[13px]">
                <tbody>
                  {b.by_use.map((u) => (
                    <tr key={u.use} className="border-t border-line">
                      <td className="py-1 capitalize text-ink">{u.use}</td>
                      <td className="py-1 text-right font-mono">{n0(u.buildings)}</td>
                      <td className="py-1 text-right font-mono text-ink-dim">{usd(u.value_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

// Past disasters for one county from OpenFEMA: declarations, what FEMA's inspectors
// found, and flood insurance claims. Collapsed until asked for.
function History() {
  const [open, setOpen] = useState(false);
  const [fips, setFips] = useState("37021");
  const [h, setH] = useState<CountyHistory | null | "none">(null);
  useEffect(() => {
    if (!open) return;
    let live = true;
    loadCountyHistory(fips).then(
      (d) => live && setH(d),
      () => live && setH("none"),
    );
    return () => {
      live = false;
    };
  }, [open, fips]);
  const name = NC.find((c) => c.fips === fips)?.name ?? fips;
  const dash = (v: number | null | undefined) => (v == null ? "<10" : n0(v));
  const shown = h && h !== "none" && h.fips === fips ? h : null;
  return (
    <div className="mt-4 rounded border border-line p-3">
      <button className="flex w-full items-baseline justify-between text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="text-sm font-semibold text-ink">History</span>
        <span className="text-xs text-ink-faint">{open ? "Hide" : "Past disasters, FEMA inspections, flood claims"}</span>
      </button>
      {open && (
        <div className="mt-3">
          <select className="field w-48" value={fips} onChange={(e) => setFips(e.target.value)} aria-label="County">
            {NC.map((c) => (
              <option key={c.fips} value={c.fips}>
                {c.name}
              </option>
            ))}
          </select>
          {h === "none" && <p className="mt-3 text-sm text-ink-dim">No history loaded on this server yet.</p>}
          {!shown && h !== "none" && <div className="skel mt-3 h-16" />}
          {shown && (
            <div className="mt-3 space-y-3">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                <Stat label="Major disasters declared" value={n0(shown.declarations?.length ?? 0)} />
                <Stat label="Flood claims" value={dash(shown.nfip?.claims)} />
                <Stat label="Flood claims paid" value={shown.nfip?.paid_usd == null ? "None" : usd(shown.nfip.paid_usd)} />
              </div>
              {!!shown.inspections?.length && (
                <Table
                  head={["Disaster", "Inspected", "Affected", "Minor", "Major", "Destroyed"]}
                  rows={shown.inspections.slice(0, 6).map((r) => {
                    const d = shown.declarations?.find((x) => x.disasterNumber === r.disasterNumber);
                    return [
                      <span key="d" title={d?.title}>
                        {d ? `${d.declaration.slice(0, 7)} ${d.declared.slice(0, 4)}` : `DR-${r.disasterNumber}`}
                      </span>,
                      dash(r.inspected),
                      dash(r.affected),
                      dash(r.minor),
                      dash(r.major),
                      dash(r.destroyed),
                    ];
                  })}
                  empty=""
                />
              )}
              <p className="text-xs text-ink-faint">
                {name} County. Sources: OpenFEMA declarations, Individuals and Households Program inspections, NFIP
                claims. Counts under {shown.suppression_min_cell} are withheld. Levels are read from inspection
                fields by NC Recon, not assigned by FEMA.
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------- //
// recovery
// --------------------------------------------------------------------------- //
function Recovery({ me }: { me: Me }) {
  const [list, setList] = useState<string[] | null>(null);
  const [incident, setIncident] = useState<string>(() => localStorage.getItem("ncr:incident") ?? "");
  const [draft, setDraft] = useState("");
  const [data, setData] = useState<{ summary: RecoverySummary; loads: DebrisLoad[]; projects: PaProject[] } | null>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    loadIncidents().then((l) => {
      setList(l);
      setIncident((cur) => cur || l[0] || "");
    }, () => setList([]));
  }, []);
  useEffect(() => {
    if (!incident) return setData(null);
    try {
      localStorage.setItem("ncr:incident", incident);
    } catch {
      /* private window */
    }
    loadRecovery(incident).then(setData, (e: Error) => toast.error(e.message));
  }, [incident, n]);
  const refresh = () => setN((v) => v + 1);
  const canLoad = me.role !== "viewer";
  const admin = me.role === "admin";
  return (
    <div className="mt-4">
      <div className="flex flex-wrap items-end gap-2">
        <label className="text-xs font-medium text-ink-dim">
          Incident
          <select className="field mt-1 w-56" value={incident} onChange={(e) => setIncident(e.target.value)}>
            {!incident && <option value="">Choose…</option>}
            {[...new Set([...(list ?? []), ...(incident ? [incident] : [])])].map((i) => (
              <option key={i} value={i}>
                {i}
              </option>
            ))}
          </select>
        </label>
        {canLoad && (
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const v = draft.trim().toLowerCase().replace(/\s+/g, "-");
              if (!/^[a-z0-9][a-z0-9_-]{0,59}$/.test(v)) return toast.error("Use letters, digits and dashes, e.g. helene-yancey");
              setIncident(v);
              setDraft("");
            }}
          >
            <label className="text-xs font-medium text-ink-dim">
              New incident
              <input className="field mt-1 w-44" placeholder="helene-yancey" value={draft} onChange={(e) => setDraft(e.target.value)} />
            </label>
            <Button type="submit">Start</Button>
          </form>
        )}
        {incident && data && (
          <Button className="ml-auto" onClick={() => downloadRecovery(incident).catch((e: Error) => toast.error(e.message))}>
            Download Excel
          </Button>
        )}
      </div>

      {!incident && <p className="mt-4 text-sm text-ink-dim">Start an incident to track debris and reimbursement.</p>}
      {incident && !data && <div className="skel mt-4 h-24" />}
      {incident && data && (
        <>
          <div className="mt-4 grid grid-cols-2 gap-4 rounded border border-line p-3 sm:grid-cols-4">
            <Stat label="Debris hauled" value={`${n0(data.summary.debris.cy)} CY`} sub={`${n0(data.summary.debris.loads)} loads`} />
            <Stat label="PA estimated" value={usd(data.summary.projects.totals.estimated_usd)} sub={`${data.summary.projects.count} projects`} />
            <Stat label="Obligated" value={usd(data.summary.projects.totals.obligated_usd)} />
            <Stat label="Paid" value={usd(data.summary.projects.totals.paid_usd)} />
          </div>

          <section className="mt-6">
            <h2 className="text-sm font-semibold text-ink">Debris loads</h2>
            {canLoad && <LoadForm incident={incident} materials={data.summary.materials} onAdded={refresh} />}
            <Table
              empty="No loads logged yet."
              head={["Date", "Ticket", "Truck", "Material", "Volume", "Site", ""]}
              rows={data.loads.slice(0, 200).map((l) => [
                l.date,
                l.ticket || "-",
                l.truck || "-",
                data.summary.materials[l.material],
                `${l.cy} CY (${l.load_pct}% of ${l.capacity_cy})`,
                l.site || "-",
                admin ? (
                  <button
                    key="v"
                    className="text-xs text-ink-faint hover:text-st-bad"
                    onClick={() => voidRecord(incident, "load", l.id).then(refresh, (e: Error) => toast.error(e.message))}
                  >
                    Void
                  </button>
                ) : null,
              ])}
            />
          </section>

          <section className="mt-6">
            <h2 className="text-sm font-semibold text-ink">Public Assistance projects</h2>
            {admin && <ProjectForm incident={incident} categories={data.summary.categories} onAdded={refresh} />}
            <Table
              empty="No projects yet."
              head={["Cat.", "Project", "Status", "Estimated", "Obligated", "Paid"]}
              rows={data.projects.map((p) => [
                <span key="c" title={data.summary.categories[p.category]}>{p.category}</span>,
                <span key="t">
                  {p.title}
                  {p.applicant && <span className="block text-xs text-ink-faint">{p.applicant}</span>}
                </span>,
                admin ? (
                  <select
                    key="s"
                    className="field h-7 w-28 py-0 text-xs"
                    value={p.status}
                    onChange={(e) => updateRecord(incident, "project", p.id, { status: e.target.value }).then(refresh, (er: Error) => toast.error(er.message))}
                  >
                    {data.summary.statuses.map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                ) : (
                  <Tag key="s">{p.status}</Tag>
                ),
                <Money key="e" v={p.estimated_usd} edit={admin} onSave={(v) => updateRecord(incident, "project", p.id, { estimated_usd: v }).then(refresh)} />,
                <Money key="o" v={p.obligated_usd} edit={admin} onSave={(v) => updateRecord(incident, "project", p.id, { obligated_usd: v }).then(refresh)} />,
                <Money key="p" v={p.paid_usd} edit={admin} onSave={(v) => updateRecord(incident, "project", p.id, { paid_usd: v }).then(refresh)} />,
              ])}
            />
          </section>
        </>
      )}
    </div>
  );
}

function Money({ v, edit, onSave }: { v: number | null; edit: boolean; onSave: (v: number | null) => Promise<unknown> }) {
  const [s, setS] = useState(v == null ? "" : String(v));
  useEffect(() => setS(v == null ? "" : String(v)), [v]);
  if (!edit) return <span className="font-mono">{usd(v)}</span>;
  return (
    <input
      inputMode="decimal"
      className="field h-7 w-28 py-0 text-right font-mono text-xs"
      value={s}
      aria-label="Amount in dollars"
      onChange={(e) => setS(e.target.value.replace(/[^\d.]/g, ""))}
      onBlur={() => {
        const next = s === "" ? null : Number(s);
        if (next !== v) onSave(next).catch((e: Error) => toast.error(e.message));
      }}
    />
  );
}

function Table({ head, rows, empty }: { head: string[]; rows: ReactNode[][]; empty: string }) {
  if (!rows.length) return <p className="mt-2 text-sm text-ink-dim">{empty}</p>;
  return (
    <div className="mt-2 overflow-x-auto">
      <table className="tnum w-full min-w-[560px] text-[13px]">
        <thead>
          <tr className="text-left text-xs text-ink-faint">
            {head.map((h, i) => (
              <th key={i} className="pb-1 pr-3 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-line align-top">
              {r.map((c, j) => (
                <td key={j} className="py-1.5 pr-3 text-ink">
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LoadForm({ incident, materials, onAdded }: { incident: string; materials: Record<string, string>; onAdded: () => void }) {
  const [f, setF] = useState({ ticket: "", truck: "", capacity_cy: "", load_pct: "100", material: "vegetative", site: "" });
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await addRecord(incident, "load", { ...f, capacity_cy: Number(f.capacity_cy), load_pct: Number(f.load_pct) });
      setF({ ...f, ticket: "" });
      onAdded();
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit} className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-7">
      <input className="field" placeholder="Ticket" value={f.ticket} onChange={set("ticket")} aria-label="Ticket number" />
      <input className="field" placeholder="Truck" value={f.truck} onChange={set("truck")} aria-label="Truck" />
      <input className="field" required inputMode="decimal" placeholder="Capacity CY" value={f.capacity_cy} onChange={set("capacity_cy")} aria-label="Truck capacity in cubic yards" />
      <input className="field" required inputMode="numeric" placeholder="Load %" value={f.load_pct} onChange={set("load_pct")} aria-label="How full, percent" />
      <select className="field" value={f.material} onChange={set("material")} aria-label="Material">
        {Object.entries(materials).map(([k, v]) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </select>
      <input className="field" placeholder="Site" value={f.site} onChange={set("site")} aria-label="Disposal or staging site" />
      <Button type="submit" variant="primary" busy={busy}>
        Log load
      </Button>
    </form>
  );
}

function ProjectForm({ incident, categories, onAdded }: { incident: string; categories: Record<string, string>; onAdded: () => void }) {
  const [f, setF] = useState({ title: "", category: "A", applicant: "", estimated_usd: "" });
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <form
      className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-5"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        try {
          await addRecord(incident, "project", { ...f, estimated_usd: f.estimated_usd ? Number(f.estimated_usd) : null });
          setF({ title: "", category: f.category, applicant: "", estimated_usd: "" });
          onAdded();
        } catch (err) {
          toast.error((err as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <input className="field col-span-2" required placeholder="Project (e.g. Main St bridge)" value={f.title} onChange={set("title")} aria-label="Project title" />
      <select className="field" value={f.category} onChange={set("category")} aria-label="FEMA category">
        {Object.entries(categories).map(([k, v]) => (
          <option key={k} value={k}>
            {k}: {v}
          </option>
        ))}
      </select>
      <input className="field" inputMode="decimal" placeholder="Estimated $" value={f.estimated_usd} onChange={set("estimated_usd")} aria-label="Estimated cost in dollars" />
      <Button type="submit" variant="primary" busy={busy}>
        Add project
      </Button>
    </form>
  );
}

// --------------------------------------------------------------------------- //
// team
// --------------------------------------------------------------------------- //
function Team() {
  const [rows, setRows] = useState<TeamKey[] | null>(null);
  const [f, setF] = useState<{ name: string; role: Role; county: string }>({ name: "", role: "inspector", county: "" });
  const [fresh, setFresh] = useState<{ name: string; key: string } | null>(null);
  const load = () => loadKeys().then(setRows, (e: Error) => toast.error(e.message));
  useEffect(() => void load(), []);
  return (
    <div className="mt-4">
      <p className="max-w-[65ch] text-sm text-ink-dim">
        Give each person their own key, so every report and change has a name on it. A key is shown once; revoke it
        when someone leaves.
      </p>
      <form
        className="mt-3 flex flex-wrap items-end gap-2"
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            const k = await issueKey(f.name, f.role, f.county);
            setFresh({ name: k.name, key: k.key });
            setF({ ...f, name: "" });
            await load();
          } catch (err) {
            toast.error((err as Error).message);
          }
        }}
      >
        <label className="text-xs font-medium text-ink-dim">
          Name
          <input className="field mt-1 w-48" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        </label>
        <label className="text-xs font-medium text-ink-dim">
          Role
          <select className="field mt-1 w-32" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value as Role })}>
            <option value="inspector">Inspector</option>
            <option value="viewer">Viewer</option>
            <option value="admin">Admin</option>
          </select>
        </label>
        <label className="text-xs font-medium text-ink-dim">
          County <span className="font-normal">(optional)</span>
          <input className="field mt-1 w-36" value={f.county} onChange={(e) => setF({ ...f, county: e.target.value })} />
        </label>
        <Button type="submit" variant="primary">
          Issue key
        </Button>
      </form>
      {fresh && (
        <div className="mt-3 rounded border border-accent/50 bg-accent-soft p-3 text-sm">
          <div className="font-semibold text-ink">Key for {fresh.name}. It is not shown again.</div>
          <div className="mt-2 flex items-center gap-2">
            <code className="min-w-0 flex-1 truncate rounded bg-surface px-2 py-1 font-mono text-xs text-ink">{fresh.key}</code>
            <Button size="sm" onClick={() => navigator.clipboard.writeText(fresh.key).then(() => toast("Copied"))}>
              Copy
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setFresh(null)}>
              Done
            </Button>
          </div>
        </div>
      )}
      <Table
        empty="No personal keys yet."
        head={["Name", "Role", "County", "Issued", ""]}
        rows={(rows ?? []).map((k) => [
          k.name,
          k.role,
          k.county || "-",
          k.created_utc.slice(0, 10),
          k.revoked_utc ? (
            <span key="r" className="text-xs text-ink-faint">revoked</span>
          ) : (
            <button
              key="r"
              className="text-xs text-ink-faint hover:text-st-bad"
              onClick={() => revokeKey(k.id).then(load, (e: Error) => toast.error(e.message))}
            >
              Revoke
            </button>
          ),
        ])}
      />
    </div>
  );
}
