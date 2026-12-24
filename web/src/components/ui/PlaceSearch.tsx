import { useId, useState, type FormEvent } from "react";
import { API_URL } from "../../lib/catalog";
import { authHeaders } from "../../lib/ops";
import { Button } from "./kit";

export interface Place {
  label: string;
  lon: number;
  lat: number;
}

/** Find a town or a street address. Asks the server once, on submit; the
 * server asks OpenStreetMap, so nothing is sent while someone is typing. */
export function PlaceSearch({
  onPick,
  label = "Town or address",
  placeholder = "Hendersonville, or 200 Main St, Marion",
}: {
  onPick: (p: Place) => void;
  label?: string;
  placeholder?: string;
}) {
  const id = useId();
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<Place[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const run = async (e: FormEvent) => {
    e.preventDefault();
    if (q.trim().length < 3) return;
    setBusy(true);
    setMsg(null);
    setRows(null);
    try {
      const r = await fetch(`${API_URL}/ops/geocode?q=${encodeURIComponent(q.trim())}`, {
        headers: authHeaders(),
        signal: AbortSignal.timeout(20_000),
      });
      const j = (await r.json()) as { results?: Place[]; detail?: string };
      if (!r.ok) throw new Error(j.detail ?? "The search is not answering.");
      const found = j.results ?? [];
      if (found.length === 1) onPick(found[0]);
      else if (!found.length) setMsg("Nothing found. Try the town and the state, or a street and a town.");
      else setRows(found);
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div>
      <form onSubmit={run} role="search">
        <label htmlFor={id} className="text-xs text-ink-dim">
          {label}
        </label>
        <div className="mt-1 flex gap-2">
          <input id={id} className="field min-w-0 flex-1" value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder} enterKeyHint="search" autoComplete="off" />
          <Button type="submit" busy={busy} disabled={q.trim().length < 3}>
            Find
          </Button>
        </div>
      </form>
      {msg && (
        <p className="mt-1.5 text-xs text-st-warn" role="status">
          {msg}
        </p>
      )}
      {rows && (
        <ul className="mt-1.5 divide-y divide-line rounded border border-line" aria-label="Places found">
          {rows.map((p) => (
            <li key={`${p.lon},${p.lat}`}>
              <button
                type="button"
                className="w-full px-2.5 py-2 text-left text-[13px] text-ink hover:bg-surface-2"
                onClick={() => {
                  setRows(null);
                  setQ(p.label);
                  onPick(p);
                }}
              >
                {p.label}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
