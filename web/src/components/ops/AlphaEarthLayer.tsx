/**
 * The AlphaEarth change switch beside the Assess imagery bar (data and map
 * layer in lib/alphaearth.ts). Area-level triage, never damage evidence.
 */
import type { AlphaEarthLayerData } from "../../lib/alphaearth";

/** The switch beside the imagery bar, with the attribution and caveats behind an expander. */
export function AlphaEarthToggle({
  on,
  onChange,
  data,
}: {
  on: boolean;
  onChange: (v: boolean) => void;
  data: AlphaEarthLayerData | null;
}) {
  const s = data?.summary;
  const y = s?.years;
  const label = y ? `AlphaEarth change (${y.before} to ${y.after})` : "AlphaEarth change (2023 to 2025)";
  return (
    <div className="panel relative z-20 mt-2 max-w-[22rem] p-1.5 pr-2.5 text-xs">
      <label className="inline-flex cursor-pointer items-center gap-1.5 text-ink-dim" title="Area-level triage layer; never used as a building's damage evidence">
        <input
          type="checkbox"
          checked={on}
          onChange={(e) => onChange(e.target.checked)}
          className="accent-[rgb(var(--accent))]"
        />
        {label}
      </label>
      {on && s && !s.available && (
        <div className="mt-1 text-ink-faint">
          {s.running ? "Computing (about a minute)." : s.refused ? "Not measured on hold-out areas." : `Not available: ${s.error ?? s.detail ?? "not computed"}.`}
        </div>
      )}
      {on && s?.available && (
        <details className="group mt-1">
          <summary className="cursor-pointer list-none text-ink-faint [&::-webkit-details-marker]:hidden">
            Triage only, not damage evidence <span className="underline decoration-dotted">info</span>
          </summary>
          <div className="mt-1 max-h-36 space-y-1 overflow-y-auto pr-1 text-ink-faint">
            <p>
              Shaded where the ground changed more than its normal two-year change ({y?.control[0]} to {y?.control[1]}).
              {s.above_normal != null && s.measured != null && (
                <>
                  {" "}
                  {s.above_normal} of {s.measured} buildings sit in above-normal change.
                </>
              )}
            </p>
            <ul className="list-disc pl-4">
              {(s.caveats ?? []).slice(1, 4).map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
            <p className="text-[11px]">{s.attribution}</p>
          </div>
        </details>
      )}
    </div>
  );
}
