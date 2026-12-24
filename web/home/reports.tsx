import { useEffect, useMemo, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { day, handoff, what, words, type Report } from './feed'

type Kind = 'flood' | 'wind' | 'tornado' | 'other'
const KIND = (h: string): Kind => (/flood|surge/.test(h) ? 'flood' : h === 'wind' ? 'wind' : h === 'tornado' ? 'tornado' : 'other')
const NAME: Record<Kind, string> = { flood: 'Flooding', wind: 'Wind', tornado: 'Tornado', other: 'Other' }

const id = (r: Report) => r.title + r.date
const X = (lon: number) => (lon + 84.4) * 109.4 // plain lon/lat, narrowed for 35.5 degrees north
const Y = (lat: number) => (36.66 - lat) * 134.4
type Ring = [number, number][]
const inside = (r: Ring, x: number, y: number) => {
  let on = false
  for (let i = 0, j = r.length - 1; i < r.length; j = i++)
    if (r[i][1] > y !== r[j][1] > y && x < ((r[j][0] - r[i][0]) * (y - r[i][1])) / (r[j][1] - r[i][1]) + r[i][0]) on = !on
  return on
}

/** The Weather Service's storm reports as a working log: map, table, and the report itself. */
export function Reports({ reports }: { reports: Report[] }) {
  const [rings, setRings] = useState<Ring[]>([])
  const [kind, setKind] = useState<Kind | 'all'>('all')
  const [all, setAll] = useState(false)
  const [pick, setPick] = useState<string | null>(null)
  const [over, setOver] = useState<string | null>(null)
  useEffect(() => {
    fetch('/assets/web/home/counties.json').then((r) => (r.ok ? r.json() : [])).then(setRings).catch(() => {})
  }, [])

  const sorted = useMemo(() => [...reports].sort((a, b) => b.date.localeCompare(a.date) || b.count - a.count), [reports])
  const kinds = (Object.keys(NAME) as Kind[]).map((k) => [k, sorted.filter((r) => KIND(r.hazard) === k).length] as const).filter(([, n]) => n)
  const list = sorted.filter((r) => kind === 'all' || KIND(r.hazard) === kind)
  const seen = all ? list : list.slice(0, 7)
  // the newest one with something to read comes first
  const now = list.find((r) => id(r) === pick) ?? list.find((r) => words(r)) ?? list[0]
  const where = useMemo(() => {
    const m = new Map<string, number>()
    for (const r of reports) m.set(id(r), rings.findIndex((g) => inside(g, r.lon, r.lat)))
    return m
  }, [reports, rings])
  const lit = new Map<number, Report>()
  for (const r of [...list].reverse()) lit.set(where.get(id(r)) ?? -1, r)
  if (now) lit.set(where.get(id(now)) ?? -1, now)
  const quote = now && words(now)

  return (
    <div className="wrap log">
      <div className="log-map">
        <svg viewBox="0 0 986 384" aria-hidden="true">
          {rings.map((g, i) => {
            const r = lit.get(i)
            return (
              <path
                key={i} d={`M${g.map(([x, y]) => `${X(x).toFixed(1)} ${Y(y).toFixed(1)}`).join('L')}Z`}
                className={r ? `hit ${KIND(r.hazard)}` : undefined}
                data-on={r && now && id(r) === id(now) ? '' : undefined} data-over={r && id(r) === over ? '' : undefined}
                onClick={r && (() => setPick(id(r)))} onPointerEnter={r && (() => setOver(id(r)))} onPointerLeave={r && (() => setOver(null))}
              />
            )
          })}
          {now && <circle key={id(now)} className="ping" cx={X(now.lon)} cy={Y(now.lat)} r="7" />}
        </svg>
        {now && (
          <AnimatePresence mode="wait" initial={false}>
            <motion.div key={id(now)} className="said" aria-live="polite" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}>
              {quote ? <blockquote>{quote}</blockquote> : <blockquote>{what(now)} reported in {now.county} County.</blockquote>}
              <p>National Weather Service, {now.county} County, {day(now.date)}</p>
              <a className="btn" href="/app/" onClick={() => handoff(now)}>Assess {now.county} County</a>
            </motion.div>
          </AnimatePresence>
        )}
      </div>

      <div className="log-list">
        <div className="kinds" role="group" aria-label="Show">
          {([['all', sorted.length], ...kinds] as [Kind | 'all', number][]).map(([k, n]) => (
            <button key={k} type="button" aria-pressed={kind === k} className={k} onClick={() => { setKind(k); setPick(null); setAll(false) }}>
              {k === 'all' ? 'All' : NAME[k]} <span>{n}</span>
            </button>
          ))}
        </div>
        <table>
          <thead><tr><th scope="col">Date</th><th scope="col">County</th><th scope="col">Event</th><th scope="col">Reports</th></tr></thead>
          <tbody>
            {seen.map((r, i) => (
              <tr key={id(r)} data-on={now && id(r) === id(now) ? '' : undefined} data-over={id(r) === over ? '' : undefined} data-new={i && seen[i - 1].date === r.date ? undefined : ''} onClick={() => setPick(id(r))} onPointerEnter={() => setOver(id(r))} onPointerLeave={() => setOver(null)}>
                <td>{i && seen[i - 1].date === r.date ? <span className="hid">{day(r.date)}</span> : day(r.date)}</td>
                <td><button type="button" aria-pressed={!!now && id(r) === id(now)}>{r.county}</button></td>
                <td>{what(r)}</td>
                <td>{r.count}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {list.length > 7 && <button type="button" className="more" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${list.length}`}</button>}
      </div>
    </div>
  )
}
