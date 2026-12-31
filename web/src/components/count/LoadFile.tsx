/* Results from the crews' own form: a CSV out of Survey123, CrisisTrack or a
 * spreadsheet. Nothing is saved until the person has seen what it would do. */
import { useState } from "react";
import { toast } from "sonner";
import { loadFile, OUTCOME_LABEL, type CountState, type FileAsk, type FileResult, type Outcome } from "../../lib/count";
import { Button, Spinner } from "../ui/kit";

const n0 = (n: number) => n.toLocaleString();
const of = (n: number, one: string, many = `${one}s`) => `${n0(n)} ${n === 1 ? one : many}`;
const LEVELS = Object.entries(OUTCOME_LABEL) as [Outcome, string][];
const ROLE: [string, string][] = [
  ["level", "Damage level"],
  ["lat", "Latitude (y)"],
  ["lon", "Longitude (x)"],
];

export function LoadFile({ st, onState }: { st: CountState; onState: (s: CountState) => void }) {
  const [file, setFile] = useState<{ name: string; csv: string } | null>(null);
  const [ask, setAsk] = useState<Omit<FileAsk, "csv">>({});
  const [got, setGot] = useState<FileResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const look = async (csv: string, a: Omit<FileAsk, "csv">, save = false) => {
    setBusy(true);
    setErr(null);
    setAsk(a);
    try {
      const r = await loadFile(st.id, { csv, ...a, save });
      if (save && r.state) {
        onState(r.state);
        toast(r.new + r.changed ? `${of(r.new + r.changed, "result")} saved` : "Nothing new in this file");
        setFile(null);
        setGot(null);
        setAsk({});
      } else setGot(r);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const change = (a: Omit<FileAsk, "csv">) => file && void look(file.csv, { ...ask, ...a });
  const left = (n: number, text: string) => n > 0 && <li>{text}</li>;
  const save = got ? got.new + got.changed : 0;
  const pins = got && got.columns.level ? got.homes - got.coded : 0;
  return (
    <div className="text-[13px] text-ink-dim">
      <label className="block">
        A CSV out of Survey123, CrisisTrack or a spreadsheet. Load it as often as you like: nothing is counted twice, and records corrected there are corrected here.
        <input
          type="file"
          accept=".csv,text/csv"
          className="mt-2 block w-full text-sm text-ink file:mr-3 file:h-10 file:rounded file:border file:border-line-strong file:bg-surface file:px-3 file:text-ink"
          onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            const csv = await f.text();
            setFile({ name: f.name, csv });
            setGot(null);
            void look(csv, {});
          }}
        />
      </label>
      {file && <p className="mt-2 truncate font-semibold text-ink">{file.name}</p>}
      {err && <p className="mt-2 text-st-bad">{err}</p>}
      {busy && !got && <Spinner className="mt-3" />}
      {got && file && (
        <div className={busy ? "pointer-events-none opacity-60" : ""}>
          {(!got.columns.level || !got.columns.lat || !got.columns.lon) && (
            <p className="mt-2 text-ink">{got.columns.level ? "No column with coordinates was found. Results need a home code to be placed." : "Which column holds the damage level?"}</p>
          )}
          <div className="mt-2 grid grid-cols-2 gap-2">
            {ROLE.map(([k, label]) => (
              <label key={k} className={`min-w-0 text-xs ${k === "level" ? "col-span-2" : ""}`}>
                {label}
                <select className="field mt-1 w-full" value={got.columns[k] ?? ""} onChange={(e) => change({ columns: { ...ask.columns, [k]: e.target.value } })}>
                  <option value="">None</option>
                  {got.headers.map((h) => (
                    <option key={h}>{h}</option>
                  ))}
                </select>
              </label>
            ))}
          </div>
          {got.events.length > 0 && (
            <label className="mt-2 block text-xs">
              Event
              <select className="field mt-1 w-full" value={got.event ?? ""} onChange={(e) => change({ event: e.target.value })}>
                {got.events.map((e) => (
                  <option key={e.name} value={e.name}>
                    {e.name} ({n0(e.records)})
                  </option>
                ))}
                <option value="">All of them</option>
              </select>
            </label>
          )}
          {got.levels.length > 0 && (
            <table className="mt-3 w-full">
              <caption className="pb-1 text-left text-xs">What the form says, and what it counts as</caption>
              <tbody>
                {got.levels.map((l) => (
                  <tr key={l.value} className="border-t border-line text-ink">
                    <td className="py-1 pr-2">{l.value}</td>
                    <td className="tnum py-1 pr-2 text-right">{n0(l.records)}</td>
                    <td className="w-36 py-1">
                      <select
                        className="field !h-9 w-full"
                        aria-label={`${l.value} counts as`}
                        value={l.as ?? "skip"}
                        disabled={l.value === "(blank)"}
                        onChange={(e) => change({ levels: { ...ask.levels, [l.value]: e.target.value } })}
                      >
                        <option value="skip">Leave out</option>
                        {LEVELS.map(([k, t]) => (
                          <option key={k} value={k}>
                            {t}
                          </option>
                        ))}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {got.columns.level && (
            <>
              <p className="mt-3 text-[15px] text-ink">
                <b>{save ? `${of(save, "result")} to save` : "Nothing new to save"}</b>
                {got.changed > 0 && `, ${n0(got.changed)} of them corrections`}. The file covers {n0(got.homes)} of the {n0(got.of)} homes sent out.
              </p>
              <ul className="mt-1 list-disc space-y-0.5 pl-4">
                {left(got.same, `${of(got.same, "record")} already here`)}
                {left(got.undrawn, `${of(got.undrawn, "record")} of homes that were not on the visit list. They do not count: crews chose them, chance did not.`)}
                {left(got.off, `${of(got.off, "badly damaged home")} that the list does not have. The statement will say so.`)}
                {left(got.outside, `${of(got.outside, "record")} somewhere else`)}
                {left(got.nowhere, `${of(got.nowhere, "record")} without a place or a home code`)}
                {left(got.unrated, `${of(got.unrated, "record")} without a damage level`)}
                {left(got.other_event, `${of(got.other_event, "record")} from other events`)}
                {left(got.disagree.length, `Rated twice with different levels: ${got.disagree.slice(0, 12).join(", ")}${got.disagree.length > 12 ? " and more" : ""}. The latest one counts.`)}
              </ul>
              {(got.older > 0 || ask.older) && (
                <label className="mt-2 flex items-center gap-2 text-ink">
                  <input type="checkbox" checked={!!ask.older} onChange={(e) => change({ older: e.target.checked })} />
                  {ask.older ? "Including records made before the list was drawn" : `Include ${of(got.older, "record")} made before the list was drawn`}
                </label>
              )}
              {pins > got.homes * 0.2 && got.homes > 10 && (
                <p className="mt-2 text-st-warn">
                  Only {n0(got.coded)} of {n0(got.homes)} homes were matched by their code. The rest went by the map pin, which can land on the house next door. Ask crews to type the code from the visit list in the comments.
                </p>
              )}
              {got.ask.length > 0 && (
                <div className="mt-3">
                  <p className="font-semibold text-ink">{of(got.ask.length, "record")} could be more than one home</p>
                  <p>Pick the home, or leave it: a record you leave is not saved.</p>
                  <ul className="mt-1 max-h-72 divide-y divide-line overflow-y-auto border-y border-line">
                    {got.ask.slice(0, 200).map((r) => (
                      <li key={r.src} className="flex items-center gap-2 py-1.5">
                        <span className="min-w-0 flex-1 text-ink">
                          <span className="block truncate">{r.what || `Row ${r.row}`}</span>
                          <span className="text-xs text-ink-dim">{OUTCOME_LABEL[r.level]}</span>
                        </span>
                        <select
                          className="field !h-9 w-44"
                          aria-label={`Home for ${r.what || `row ${r.row}`}`}
                          value=""
                          onChange={(e) => change({ picks: { ...ask.picks, [r.src]: e.target.value } })}
                        >
                          <option value="">Not sure</option>
                          {r.homes.map((h) => (
                            <option key={h.id} value={h.id}>
                              {h.code ?? "Not on the visit list"}
                              {h.feet != null ? `, ${n0(h.feet)} ft` : ""}
                              {h.what && !/^RES\d/.test(h.what) ? `, ${h.what.split(",")[0]}` : ""}
                            </option>
                          ))}
                          <option value="none">None of these</option>
                        </select>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <div className="mt-3 flex gap-2">
                <Button variant="primary" className="!h-10" busy={busy} disabled={busy || !(save || got.off)} onClick={() => void look(file.csv, ask, true)}>
                  Save {save ? of(save, "result") : "them"}
                </Button>
                <Button variant="ghost" className="!h-10" onClick={() => (setFile(null), setGot(null), setAsk({}))}>
                  Cancel
                </Button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
