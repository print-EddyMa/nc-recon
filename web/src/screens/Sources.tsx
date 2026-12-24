/* Hallmark · screen: Sources · macrostructure: ledger. One row per connector
 * the service checks: state, when it was last checked, licence, and what NC
 * Recon uses it for. The trust page for an emergency manager deciding whether
 * the numbers can go into a report. */
import { useMemo } from "react";
import { API_URL } from "../lib/catalog";
import { ago, fmtAge, type HealthRow } from "../lib/ops";
import { ROW_STATUS, STATUS_WORD, WITHOUT, pretty, shownSources, useHealth } from "../lib/health";
import { Button, Dot, Empty } from "../components/ui/kit";

const ORDER: Record<HealthRow["status"], number> = { down: 0, stale: 1, unconfigured: 2, ok: 3 };

export default function Sources() {
  const { h, err, load, refreshing } = useHealth();
  const rows = useMemo(
    () =>
      shownSources(h)
        .sort((a, b) => ORDER[a.status] - ORDER[b.status] || a.source.localeCompare(b.source)),
    [h],
  );
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl px-5 py-8">
        <header className="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-4">
          <div className="min-w-0">
            <h1 className="text-xl font-semibold text-ink">Data sources</h1>
          </div>
          {h && (
            <div className="flex items-center gap-3">
              <span className="text-xs text-ink-faint">
                {refreshing ? "checking…" : `checked ${ago(h.checked_utc)}`}
              </span>
              <Button size="sm" disabled={refreshing} busy={refreshing} onClick={() => load(true)}>
                Check again
              </Button>
            </div>
          )}
        </header>

        {!API_URL ? (
          <Empty title="No assessment service connected">
            The list comes from the NC Recon service.
          </Empty>
        ) : err && !h ? (
          <Empty title="The service did not answer">Try again in a minute.</Empty>
        ) : !h ? (
          <div className="mt-6 space-y-2">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="skel h-12" />
            ))}
          </div>
        ) : (
          <>
            <ul className="mt-3 divide-y divide-line border-y border-line">
              {rows.map((s) => (
                <li
                  key={s.source}
                  className="grid gap-x-6 gap-y-1 py-3 md:grid-cols-[minmax(0,14rem)_minmax(0,1fr)_minmax(0,16rem)]"
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <Dot status={ROW_STATUS[s.status]} />
                    <span className="truncate text-sm text-ink">{pretty(s.source)}</span>
                  </div>
                  <div className="min-w-0 text-[13px] text-ink-dim">
                    {s.used_for}
                    {s.license && <div className="mt-0.5 text-xs text-ink-faint">{s.license}</div>}
                  </div>
                  <div className="min-w-0 text-xs text-ink-faint md:text-right">
                    <span className={s.status === "down" ? "text-st-bad" : "text-ink-dim"}>
                      {STATUS_WORD[s.status]}
                    </span>
                    {s.status === "ok" && s.data_age_s != null && <span> · data {fmtAge(s.data_age_s)}</span>}
                    {s.status !== "ok" && WITHOUT[s.source] && <div className="mt-0.5">{WITHOUT[s.source]}</div>}
                    {s.homepage && /^https:\/\//.test(s.homepage) && (
                      <a
                        href={s.homepage}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-0.5 block text-ink-dim underline hover:text-ink md:text-right"
                      >
                        Source ↗
                      </a>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}
