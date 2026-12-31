// The public check: "is my street OK?". One box for an address. The answer is
// banded for the buildings around a place, never one home's call. Below it, an
// example of the private report an owner can be sent, and what it is good for.
import { useState } from "react";
import { ExampleReport } from "../components/public/ExampleReport";
import { Spinner } from "../components/ui/kit";
import { plainEvent } from "../lib/areas";
import { lookup, type LookupAnswer } from "../lib/owner";
import { HeroTitle, PublicShell } from "./public/Shell";

const BANDS = ["few", "some", "many", "most"] as const;

function Meter({ label, band }: { label: string; band?: (typeof BANDS)[number] }) {
  const at = band ? BANDS.indexOf(band) : -1;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3 text-sm">
        <span className="text-ink-dim">{label}</span>
        <span className="font-medium capitalize text-ink">{band ?? "n/a"}</span>
      </div>
      <div className="mt-1.5 grid grid-cols-4 gap-1" role="img" aria-label={`${label}: ${band ?? "unknown"}`}>
        {BANDS.map((b, i) => (
          <span
            key={b}
            className={`h-1.5 rounded-full ${i <= at ? "bg-ink" : "bg-surface-2"}`}
            style={i <= at ? { opacity: 0.45 + 0.18 * i } : undefined}
          />
        ))}
      </div>
    </div>
  );
}

const USES: [string, string][] = [
  ["Appeal a FEMA denial", "Attach it with your own photos and ask for a new inspection."],
  ["Back up an insurance claim", "Give your adjuster a dated before and after from an independent source."],
  ["Keep your own record", "If your adjuster or caseworker changes, you do not start over."],
];

export default function Check() {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [ans, setAns] = useState<LookupAnswer | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const ask = async (text: string) => {
    if (text.trim().length < 5) return;
    setBusy(true);
    setErr(null);
    setAns(null);
    try {
      setAns(await lookup(text.trim()));
    } catch (ex) {
      setErr((ex as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <PublicShell
      current="check"
      hero={
        <>
          <HeroTitle>Is my street OK?</HeroTitle>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void ask(q);
            }}
            className="mt-8 flex max-w-2xl flex-col gap-3 sm:flex-row"
            role="search"
          >
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="House number and street"
              aria-label="Street address"
              autoComplete="street-address"
              enterKeyHint="search"
              maxLength={120}
              className="field-lg w-full min-w-0 sm:flex-1"
            />
            <button type="submit" className="btn-pill primary justify-center" disabled={busy || q.trim().length < 5}>
              {busy ? <Spinner /> : null} Check
            </button>
          </form>
          {err && (
            <p role="alert" className="mt-4 text-sm text-st-bad">
              {err}
            </p>
          )}
          {ans && (
            <section aria-live="polite" className="mt-8 max-w-2xl border-t border-line pt-6">
              <p className="text-[clamp(1.4rem,2.4vw,1.9rem)] font-medium leading-tight tracking-[-0.025em] text-ink">{ans.text}</p>
              {ans.answer === "which_town" && (
                <div className="mt-4 flex flex-wrap gap-2">
                  {ans.towns?.map((t) => (
                    <button
                      key={t}
                      type="button"
                      className="btn-pill"
                      onClick={() => {
                        const full = `${q.trim()}, ${t}`;
                        setQ(full);
                        void ask(full);
                      }}
                    >
                      {t}
                    </button>
                  ))}
                </div>
              )}
              {ans.answer === "banded" && (
                <>
                  <div className="mt-5 grid gap-5 sm:grid-cols-2">
                    {ans.severe_band && <Meter label="Badly damaged or destroyed" band={ans.severe_band} />}
                    <Meter label={ans.severe_band ? "Any visible damage" : "Damage signs from above"} band={ans.any_damage_band} />
                  </div>
                  {ans.note && <p className="mt-4 text-sm text-ink-dim">{ans.note}</p>}
                  <p className="mt-3 text-xs text-ink-faint">
                    {[
                      ans.place,
                      `${ans.buildings_band} buildings within about ${Math.round(((ans.radius_m ?? 0) * 3.28) / 50) * 50} ft`,
                      ans.event && plainEvent(ans.event),
                      `assessed ${ans.assessed_utc?.slice(0, 10)}`,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                </>
              )}
            </section>
          )}
        </>
      }
    >
      <section aria-labelledby="example">
        <h2 id="example" className="text-[28px] font-medium tracking-[-0.025em]">
          An example report
        </h2>
        <p className="mb-6 mt-2 max-w-[62ch] text-ink-dim">
          A county office or legal aid group can send you one of these, privately, for your own home.
        </p>
        <ExampleReport />
      </section>
      <section aria-labelledby="uses" className="mt-14">
        <h2 id="uses" className="text-[28px] font-medium tracking-[-0.025em]">
          What you can use it for
        </h2>
        <dl className="mt-5 grid border-t border-line md:grid-cols-3 md:gap-10">
          {USES.map(([t, d]) => (
            <div key={t} className="border-b border-line py-5 md:border-b-0">
              <dt className="text-[17px] font-medium">{t}</dt>
              <dd className="mt-1.5 text-ink-dim">{d}</dd>
            </div>
          ))}
        </dl>
      </section>
    </PublicShell>
  );
}
