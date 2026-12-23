import './style.css'
import { animate, hover } from 'motion'
import { handoff, watch, type Feed, type Report } from './feed'

const $ = <T extends Element>(s: string) => document.querySelector<T>(s)
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
const root = document.documentElement

const islands = import('./islands')
const pins: { report: Report; el: HTMLAnchorElement }[] = []
let stage: import('./scene/stage').Stage | null = null

function pinUp(f: Feed) {
  const box = $('#pins')!
  box.textContent = ''
  pins.length = 0
  for (const r of f.reports) {
    if (!Number.isFinite(r.lon) || !Number.isFinite(r.lat)) continue
    const a = document.createElement('a')
    a.className = 'pin'
    a.href = '/app/'
    const b = document.createElement('b')
    b.textContent = r.title.replace(/ in (.*) County$/, ', $1')
    a.append(b)
    a.addEventListener('click', () => handoff(r))
    box.append(a)
    pins.push({ report: r, el: a })
  }
  stage?.setPins(pins.map((p) => ({ lon: p.report.lon, lat: p.report.lat, el: p.el })))
}
watch((f) => {
  islands.then((m) => m.showLive(f)).catch(() => {})
  pinUp(f)
})
islands.then((m) => m.showFlow()).catch(() => {})

/* ---- hero ---- */
const say: Record<string, string> = { storm: 'The storm, from orbit', state: 'Recent storm reports', street: 'Then every building' }
let settled = false
function settle() {
  if (settled) return
  settled = true
  // a title that is already on screen never blinks: only the opening brings it in
  const hidden = root.dataset.intro === 'on'
  clearTimeout((window as { ncrLate?: number }).ncrLate)
  delete root.dataset.intro
  $('#skip')?.remove()
  if (calm || !hidden) return
  const o = { duration: 1.3, ease: [0.2, 0.7, 0.2, 1] as const }
  animate('.hero h1', { opacity: [0, 1], y: [26, 0], filter: ['blur(10px)', 'blur(0px)'] }, o)
  animate('.hero .sub, .hero .cta', { opacity: [0, 1], y: [14, 0] }, { ...o, delay: 0.35 })
  animate('.depth', { opacity: [0, 1] }, { ...o, delay: 0.7 })
}

const stops = [...document.querySelectorAll<HTMLButtonElement>('.depth button')]
function dive(b: HTMLButtonElement) {
  const s = b.dataset.stop as 'orbit' | 'storm' | 'state' | 'street'
  for (const x of stops) x.setAttribute('aria-pressed', String(x === b))
  $<HTMLElement>('.hero')!.dataset.stop = s
  const line = $('#say')!
  line.textContent = s === 'state' && !pins.length ? 'All 100 counties' : (say[s] ?? '')
  if (!calm && s !== 'orbit') animate(line, { opacity: [0, 1], y: [16, 0] }, { duration: 0.9, delay: 0.5 })
  stage?.go(s, calm)
}
stops.forEach((b) => b.addEventListener('click', () => dive(b)))

async function hero() {
  const intro = root.dataset.intro === 'on'
  if (!intro) settle()
  const canvas = $<HTMLCanvasElement>('#stage')!
  try {
    const { Stage } = await import('./scene/stage')
    stage = new Stage(canvas)
    await stage.load(intro)
    // a slow line never keeps the page waiting: past 2.5 seconds there is no opening
    const play = intro && root.dataset.intro === 'on'
    clearTimeout((window as { ncrLate?: number }).ncrLate)
    stage.onfail = () => dive(stops[2])
    stage.setPins(pins.map((p) => ({ lon: p.report.lon, lat: p.report.lat, el: p.el })))
    if (calm) stage.freeze()
    else stage.start(play)
    root.dataset.stage = 'on'
    if (!play) return settle()
    const skip = $<HTMLButtonElement>('#skip')!
    skip.hidden = false
    skip.addEventListener('click', () => stage!.skip())
    addEventListener('keydown', (e) => { if (e.key === 'Escape' && !settled) stage!.skip() })
    stage.open(settle)
  } catch {
    // no WebGL, or a file missing: the still picture and the text are the page
    delete root.dataset.stage
    root.dataset.flat = 'on'
    settle()
  }
}
hero()

/* ---- before, during, after: the panel under the pointer opens up ---- */
const panels = [...document.querySelectorAll<HTMLElement>('.world')]
const fine = matchMedia('(hover: hover) and (min-width: 961px)')
if (!calm)
  for (const p of panels)
    hover(p, () => {
      if (!fine.matches) return
      for (const q of panels) animate(q, { flexGrow: q === p ? 1.5 : 0.75 }, { type: 'spring', stiffness: 120, damping: 24 })
      animate(p.querySelector('.tex')!, { scale: 1.07 }, { duration: 1.4, ease: 'easeOut' })
      return () => {
        for (const q of panels) animate(q, { flexGrow: 1 }, { type: 'spring', stiffness: 120, damping: 24 })
        animate(p.querySelector('.tex')!, { scale: 1 }, { duration: 1.1, ease: 'easeOut' })
      }
    })

/* ---- heavier drawings load when they are close ---- */
function near(el: Element | null, f: () => Promise<unknown>) {
  if (!el) return
  const io = new IntersectionObserver(([e]) => {
    if (!e.isIntersecting) return
    io.disconnect()
    f().catch(() => {})
  }, { rootMargin: '900px' })
  io.observe(el)
}
near($('#veins'), async () => {
  const m = await import('./veins')
  m.veins($<HTMLElement>('#veins')!, ['/assets/web/chip_pre.jpg', '/assets/web/chip_post.jpg'], [0, 0, 0.026, 0.215, 0.759], calm)
})
near($('#records'), async () => {
  const m = await import('./records')
  m.records($<HTMLCanvasElement>('#records')!, calm)
})
// clips play only while on screen, and never for people who ask for less motion
const clips = new IntersectionObserver((es) => {
  for (const e of es) {
    const v = e.target as HTMLVideoElement
    if (e.isIntersecting && !calm) v.play().catch(() => {})
    else v.pause()
  }
})
document.querySelectorAll('video').forEach((v) => clips.observe(v))
