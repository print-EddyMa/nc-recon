import { createRef, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { motion } from 'motion/react'
import { AnimatedBeam, Marquee } from './magic'
import { ago, COLOR, day, handoff, safe, WORD, type Feed, type News } from './feed'

function Story({ n }: { n: News }) {
  const href = safe(n.url)
  const [src, setSrc] = useState(safe(n.image))
  return (
    <motion.a className="story" href={href ?? undefined} target="_blank" rel="noopener noreferrer" whileHover={{ y: -4 }} transition={{ type: 'spring', stiffness: 380, damping: 28 }}>
      {src ? (
        <img src={`${src}&w=640&h=360&c=7&rs=1`} alt="" loading="lazy" decoding="async" onError={() => setSrc(null)} />
      ) : (
        <span className="noimg" style={{ background: COLOR[n.hazard] ?? '#33414F' }}>{WORD[n.hazard] ?? 'Storm'}</span>
      )}
      <span className="src">{[n.outlet, day(n.date)].filter(Boolean).join(' · ')}</span>
      <h3>{n.title}</h3>
    </motion.a>
  )
}

function Live({ feed }: { feed: Feed }) {
  const reports = feed.reports
  const news = [...feed.news.filter((n) => n.image), ...feed.news.filter((n) => !n.image)]
  const [, tick] = useState(0)
  useEffect(() => {
    const i = setInterval(() => tick((x) => x + 1), 60_000)
    return () => clearInterval(i)
  }, [])
  return (
    <>
      <div className="wrap live-head">
        <h2 id="live-h">Happening in North Carolina</h2>
        <p><i className="dot" aria-hidden="true" />{feed.generated_utc ? ago(feed.generated_utc) : 'live'}</p>
      </div>
      {reports.length > 0 && (
        <div className="wrap reports" role="group" aria-label="National Weather Service storm reports: pick one to assess it">
          {reports.map((r) => (
            <motion.a key={r.title + r.date} className="chip" href="/app/" title="Assess this" onClick={() => handoff(r)} whileTap={{ scale: 0.97 }}>
              <i style={{ background: COLOR[r.hazard] ?? '#8A867C' }} />
              <b>{r.title}</b>
              <span>{day(r.date)} · {r.count} report{r.count > 1 ? 's' : ''}</span>
            </motion.a>
          ))}
        </div>
      )}
      {news.length > 0 && (
        <Marquee seconds={Math.max(40, news.length * 8)} label="News about storms and damage in North Carolina">
          {news.map((n) => <Story key={n.url} n={n} />)}
        </Marquee>
      )}
    </>
  )
}

const IN = ['FEMA', 'NOAA', 'USGS', 'NASA', 'USACE']
const OUT = ['FEMA packet', 'Situation brief', 'GIS export']

function Flow() {
  const box = useRef<HTMLDivElement>(null)
  const hub = useRef<HTMLDivElement>(null)
  const [refs] = useState(() => [...IN, ...OUT].map(() => createRef<HTMLLIElement>()))
  const [down, setDown] = useState(() => innerWidth < 720)
  useEffect(() => {
    const f = () => setDown(innerWidth < 720)
    addEventListener('resize', f)
    return () => removeEventListener('resize', f)
  }, [])
  return (
    <div className="flow" ref={box}>
      {IN.map((_, i) => <AnimatedBeam key={i} box={box} from={refs[i]} to={hub} delay={i * 0.55} duration={3.4} down={down} />)}
      {OUT.map((_, i) => <AnimatedBeam key={i} box={box} from={hub} to={refs[IN.length + i]} delay={1.6 + i * 0.7} duration={3.4} down={down} />)}
      <ul aria-label="Public data in">{IN.map((n, i) => <li key={n} ref={refs[i]}>{n}</li>)}</ul>
      <div className="hub" ref={hub}><img src="/logo.svg" alt="NC Recon" width="44" height="44" /></div>
      <ul aria-label="What comes out">{OUT.map((n, i) => <li key={n} ref={refs[IN.length + i]}>{n}</li>)}</ul>
    </div>
  )
}

let live: ReturnType<typeof createRoot> | null = null
export function showLive(feed: Feed) {
  const sec = document.getElementById('live')!
  live ??= createRoot(sec)
  live.render(<Live feed={feed} />)
  sec.hidden = false
}
export function showFlow() {
  const el = document.getElementById('flow')
  if (el) createRoot(el).render(<Flow />)
}
