/* Results from paper lists, typed in at the office: one row per home, saved as
 * each level is chosen. */
import { useMemo, useState } from "react";
import { OUTCOME_LABEL, sendTyped, type CountState, type Outcome } from "../../lib/count";

const LEVELS = Object.entries(OUTCOME_LABEL) as [Outcome, string][];

export function TypeIn({ st, onSaved }: { st: CountState; onSaved: () => void }) {
  const [find, setFind] = useState("");
  const [mine, setMine] = useState<Record<string, Outcome>>({});
  const [err, setErr] = useState<string | null>(null);
  const homes = useMemo(() => (st.visits ?? []).filter((v) => v.wave === st.waves.length).flatMap((v) => v.homes), [st]);
  const q = find.trim().toUpperCase().replace(/^R?(?=\d)/, "R");
  const shown = homes.filter((h) => (q ? h.code.startsWith(q) : !h.outcome || mine[h.id]));
  const save = async (home: string, level: Outcome) => {
    setMine((m) => ({ ...m, [home]: level }));
    setErr(null);
    try {
      await sendTyped(st.id, home, level);
      onSaved();
    } catch (e) {
      setMine(({ [home]: _, ...m }) => m);
      setErr((e as Error).message);
    }
  };
  return (
    <div className="text-[13px] text-ink-dim">
      <label className="block">
        Home code
        <input className="field mt-1 w-32 uppercase" value={find} placeholder="17B" autoComplete="off" onChange={(e) => setFind(e.target.value)} />
      </label>
      {err && <p className="mt-2 text-st-bad">Not saved: {err}</p>}
      <ul className="mt-2 max-h-80 divide-y divide-line overflow-y-auto border-y border-line">
        {shown.map((h) => (
          <li key={h.id} className="flex items-center gap-2 py-1.5">
            <span className="tnum w-14 font-semibold text-ink">{h.code}</span>
            <span className="min-w-0 flex-1 truncate">{/^RES\d/.test(h.what) ? "" : h.what.split(",")[0]}</span>
            <select className="field !h-10 w-36" aria-label={`Level for ${h.code}`} value={mine[h.id] ?? h.outcome ?? ""} onChange={(e) => void save(h.id, e.target.value as Outcome)}>
              <option value="" disabled>
                Choose
              </option>
              {LEVELS.map(([k, t]) => (
                <option key={k} value={k}>
                  {t}
                </option>
              ))}
            </select>
          </li>
        ))}
        {!shown.length && <li className="py-2">{q ? "No home on this wave's list has that code." : "Every home in this wave has a result."}</li>}
      </ul>
    </div>
  );
}
