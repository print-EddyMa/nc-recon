/* Hallmark · screen: Sources · macrostructure: ledger. One row per connector
 * the service checks: state, when it was last checked, licence, and what NC
 * Recon uses it for. The trust page for an emergency manager deciding whether
 * the numbers can go into a report. */
import { useMemo } from "react";
import { API_URL } from "../lib/catalog";
import { ago, fmtAge, type HealthRow } from "../lib/ops";
import { HIDDEN, ROW_STATUS, STATUS_WORD, useHealth } from "../lib/health";
import { Button, Dot, Empty } from "../components/ui/kit";

const ORDER: Record<HealthRow["status"], number> = { down: 0, stale: 1, unconfigured: 2, ok: 3 };

// display names; anything not listed is derived from the connector id
const NAMES: Record<string, string> = {
  damage_model: "Damage model",
  usgs_water: "USGS Water Data",
  nwps: "NOAA NWPS river forecasts",
  fiman: "NC FIMAN gauges",
  nws_alerts: "NWS alerts",
  openfema: "OpenFEMA",
  nsi: "USACE National Structure Inventory",
  usa_structures: "FEMA USA Structures",
  nc_orthos: "NC OneMap orthoimagery",
  noaa_eri: "NOAA emergency response imagery",
  ncem_peak_stage: "NCEM Helene peak stages",
  cap_photos: "Civil Air Patrol photos",
  nc_lidar_2025: "NC lidar 2025 and USGS 3DEP",
  duke_outages: "Duke Energy outages",
  fema_shelters: "FEMA open shelters",
  google_earth_engine: "Google Earth Engine",
  nasa_earthdata: "NASA Earthdata",
  nasa_opera: "NASA OPERA",
  alphaearth: "AlphaEarth embeddings",
  wpc_ero: "WPC excessive rainfall outlook",
  faa_tfr: "FAA flight restrictions",
  adsb_lol: "adsb.lol aircraft",
  nasa_firms: "NASA FIRMS fire detections",
  drivenc_cameras: "NCDOT DriveNC cameras",
};
const pretty = (s: string) => NAMES[s] ?? s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

export default function Sources() {
  const { h, err, load, refreshing } = useHealth();
  const rows = useMemo(
    () =>
      (h?.sources ?? [])
        .filter((s) => !HIDDEN.has(s.source))
        .sort((a, b) => ORDER[a.status] - ORDER[b.status] || a.source.localeCompare(b.source)),
    [h],
  );
  const counts = useMemo(() => {
    const c = { ok: 0, stale: 0, down: 0, unconfigured: 0 };
    for (const r of rows) c[r.status] += 1;
    return c;
  }, [rows]);

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl px-5 py-8">
        <header className="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-4">
          <div className="min-w-0">
            <h1 className="text-xl font-semibold text-ink">Data sources</h1>
            <p className="mt-1 max-w-2xl text-sm text-ink-dim">
              Every source the service checks, its licence and what NC Recon uses it for. Sources that need an
              account show as not set up.
            </p>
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
            The source board comes from the NC Recon service. The full list is in docs/ops/DATA_SOURCES.md.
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
            <p className="tnum mt-4 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-ink-dim" role="status">
              <span>{counts.ok} OK</span>
              {counts.stale > 0 && <span>{counts.stale} stale</span>}
              {counts.down > 0 && <span className="text-st-bad">{counts.down} down</span>}
              {counts.unconfigured > 0 && <span>{counts.unconfigured} not set up</span>}
            </p>
            <ul className="mt-3 divide-y divide-line border-y border-line">
              {rows.map((s) => (
                <li
                  key={s.source}
                  className="grid gap-x-6 gap-y-1 py-3 md:grid-cols-[minmax(0,14rem)_minmax(0,1fr)_minmax(0,16rem)]"
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <Dot status={ROW_STATUS[s.status]} pulse={s.status === "down"} />
                    <span className="truncate text-sm text-ink">{pretty(s.source)}</span>
                  </div>
                  <div className="min-w-0 text-[13px] text-ink-dim">
                    {s.used_for || <span className="text-ink-faint">Use not recorded</span>}
                    {s.license && <div className="mt-0.5 text-xs text-ink-faint">Licence: {s.license}</div>}
                  </div>
                  <div className="min-w-0 text-xs text-ink-faint md:text-right">
                    <span className={s.status === "down" ? "text-st-bad" : "text-ink-dim"}>
                      {STATUS_WORD[s.status]}
                    </span>
                    {s.status === "ok" && s.data_age_s != null && <span> · data {fmtAge(s.data_age_s)}</span>}
                    {s.latency_ms != null && <span className="tnum"> · {Math.round(s.latency_ms)} ms</span>}
                    <div className="mt-0.5">checked {ago(s.checked_utc)}</div>
                    {s.status !== "ok" && s.detail && !/^https?:/.test(s.detail) && (
                      <div className="mt-0.5 break-words">{s.detail}</div>
                    )}
                    {s.homepage && /^https:\/\//.test(s.homepage) && (
                      <a
                        href={s.homepage}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-0.5 inline-block text-ink-dim underline hover:text-ink"
                      >
                        Source site ↗
                      </a>
                    )}
                  </div>
                </li>
              ))}
            </ul>
            <p className="mt-4 text-xs text-ink-faint">
              Licences as recorded in docs/ops/DATA_SOURCES.md, with the date each source was checked. Sources with
              unstated terms are used for context or comparison only until their owner confirms the terms.
            </p>
          </>
        )}
      </div>
    </div>
  );
}
