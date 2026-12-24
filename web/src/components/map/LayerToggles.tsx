import { cn } from "../../lib/utils";

export interface LayerRow {
  id: string;
  label: string;
  /** trailing eyebrow chip, e.g. a phase tag "E2" */
  chip?: string;
  /** the count · source line; shown on hover, not under the label */
  meta: string;
  /** a short value at the right of the row (a count, a date) */
  value?: string;
  /** legend swatch colour before the label */
  dotColor?: string;
  checked: boolean;
  disabled?: boolean;
  /** hover title / a11y hint when disabled */
  reason?: string;
  onToggle: () => void;
}

function Row({ r }: { r: LayerRow }) {
  const tip = [r.meta, r.reason].filter(Boolean).join(". ");
  return (
    <li>
      <label
        className={cn("flex items-center gap-2", r.disabled ? "opacity-45" : "cursor-pointer")}
        title={tip || undefined}
      >
        <input
          type="checkbox"
          className="accent-accent"
          checked={r.checked && !r.disabled}
          disabled={r.disabled}
          onChange={r.onToggle}
        />
        {r.dotColor && <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: r.dotColor }} />}
        <span className="min-w-0 flex-1 truncate text-ink">{r.label}</span>
        {r.value && <span className="tnum shrink-0 font-mono text-2xs text-ink-faint">{r.value}</span>}
      </label>
    </li>
  );
}

/**
 * The map dashboard's layer switchboard: one line per layer (checkbox, name,
 * a short value at the right). Sources and reasons are in the hover title.
 * Layers that cannot be shown fold into one "not available" line.
 */
export default function LayerToggles({ rows }: { rows: LayerRow[] }) {
  const live = rows.filter((r) => !r.disabled);
  const off = rows.filter((r) => r.disabled);
  return (
    <>
      <ul className="space-y-1.5 text-xs">
        {live.map((r) => (
          <Row key={r.id} r={r} />
        ))}
      </ul>
      {off.length > 0 && (
        <details className="group mt-1.5 text-2xs text-ink-faint">
          <summary className="cursor-pointer list-none hover:text-ink [&::-webkit-details-marker]:hidden">
            {off.length} not available now
          </summary>
          <ul className="mt-1.5 space-y-1.5 text-xs">
            {off.map((r) => (
              <li key={r.id} className="flex items-baseline justify-between gap-3">
                <span className="text-ink-dim">{r.label}</span>
                <span className="text-right text-2xs text-ink-faint">{r.reason ?? r.meta}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}
