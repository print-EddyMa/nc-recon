/* Shown in the frame when the server runs without a network. */
import { Dot, Popover } from "../ui/kit";
import { useOffline } from "../../lib/offline";

/** Shown only when the server runs from an offline pack: what still works,
 * what does not, and where labels made here end up. */
export function OfflineButton() {
  const off = useOffline();
  if (!off?.offline) return null;
  return (
    <Popover
      label="Offline"
      trigger={({ open, toggle, id }) => (
        <button
          onClick={toggle}
          aria-expanded={open}
          aria-controls={id}
          className="pressable inline-flex h-8 items-center gap-1.5 rounded border border-st-warn/50 bg-st-warn/10 px-2 text-[13px] font-medium text-ink sm:px-2.5"
        >
          <Dot status="warn" />
          Offline
        </button>
      )}
    >
      <div className="text-sm font-semibold text-ink">Working offline</div>
      <p className="mt-1 text-xs leading-relaxed text-ink-dim">
        Packed areas open with their own imagery and results.{" "}
        {off.basemap.available ? "The base map is the packed USGS topo." : "No base map was packed, so only the area imagery shows."}
      </p>
      <div className="mt-3 text-xs font-semibold text-ink">Not available</div>
      <ul className="mt-1 list-disc space-y-1 pl-4 text-xs leading-relaxed text-ink-dim">
        {off.unavailable_offline.map((x) => (
          <li key={x}>{x}</li>
        ))}
      </ul>
      {off.labels && <p className="mt-3 border-t border-line pt-2 text-xs leading-relaxed text-ink-dim">{off.labels}</p>}
      {off.packs.length > 0 && (
        <div className="mt-3 border-t border-line pt-2 text-xs text-ink-faint">
          {off.packs.length} pack{off.packs.length > 1 ? "s" : ""}:{" "}
          {off.packs.map((p) => `${p.area}${p.pack_created_utc ? ` (${p.pack_created_utc.slice(0, 10)})` : ""}`).join(", ")}
        </div>
      )}
    </Popover>
  );
}
