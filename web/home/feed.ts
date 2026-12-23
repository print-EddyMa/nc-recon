export interface Report { kind: string; hazard: string; county: string; count: number; title: string; date: string; lon: number; lat: number }
export interface News { hazard: string; title: string; outlet: string; url: string; date: string; image: string | null }
export interface Feed { generated_utc: string | null; reports: Report[]; news: News[] }

export const COLOR: Record<string, string> = { tornado: '#C2410C', flash_flood: '#2563EB', riverine_flood: '#1D4ED8', coastal_surge: '#0E7490', wind: '#A16207', landslide: '#7C2D12', wildfire: '#DC2626', winter: '#64748B' }
export const WORD: Record<string, string> = { tornado: 'Tornado', flash_flood: 'Flash flooding', riverine_flood: 'Flooding', coastal_surge: 'Coastal flooding', wind: 'Storm damage', landslide: 'Landslide', wildfire: 'Wildfire', winter: 'Ice storm' }

export const day = (d: string) => (d ? new Date(`${d}T12:00:00Z`).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }) : '')
export const safe = (u: string | null) => (/^https:\/\//.test(u ?? '') ? u : null)
export function ago(iso: string) {
  const s = (Date.now() - Date.parse(iso)) / 1000
  return s < 90 ? 'updated just now' : s < 3600 ? `updated ${Math.round(s / 60)} min ago` : `updated ${Math.round(s / 3600)} h ago`
}
/** the app opens its form with this event filled in */
export function handoff(r: Report) {
  try { sessionStorage.setItem('ncr:assess', JSON.stringify(r)) } catch { /* private window */ }
}

/** Storm reports and news, refreshed every 10 minutes; nothing shows while the server is off. */
export function watch(show: (f: Feed) => void) {
  const pull = async (tries: number) => {
    try {
      const r = await fetch('/ops/suggestions?state=NC')
      if (!r.ok) return
      const d = await r.json()
      if (!d.generated_utc && tries < 6) { setTimeout(() => pull(tries + 1), 8000); return }
      const f: Feed = {
        generated_utc: d.generated_utc,
        reports: (d.reports ?? []).filter((x: Report) => Date.now() - Date.parse(x.date) < 21 * 864e5).slice(0, 6),
        news: (d.news ?? []).slice(0, 12),
      }
      if (f.reports.length || f.news.length) show(f)
    } catch { /* offline: the section stays hidden */ }
  }
  pull(0)
  setInterval(() => pull(6), 600_000)
}
