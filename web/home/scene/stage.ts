import gsap from 'gsap'
import * as THREE from 'three'
import { Earth } from './earth'
import { altForDisc, ll, place, type View } from './geo'
import { Intro, SHOTS } from './intro'
import { Satellites } from './satellites'
import { Valley } from './valley'

const BASE = '/assets/web/home/'
const FOV = 35
/** how evenly lit, and how clear the sky is, at each stop */
const AIR = { orbit: [0, 0], storm: [0.8, 0], state: [1, 1], street: [1, 1] } as const
export type Stop = 'orbit' | 'storm' | 'state' | 'street'
export interface Pin { lon: number; lat: number; el: HTMLElement; w?: number }

/** The opening, the hero and the way down to the street: one canvas, one camera. */
export class Stage {
  stop: Stop = 'orbit'
  private r: THREE.WebGLRenderer
  private scene = new THREE.Scene()
  private cam = new THREE.PerspectiveCamera(FOV, 1, 0.01, 20)
  private earth: Earth
  private sats: Satellites
  private valley: Valley
  private intro: Intro | null = null
  private view: View
  private w = 1
  private h = 1
  private dpr = 1
  private t0 = performance.now()
  private held = 0
  private live = true
  private seen = true
  private ptr = { x: 0, y: 0, tx: 0, ty: 0 }
  private spin = { v: 0, to: 0 }
  private move: gsap.core.Timeline | null = null
  private pins: Pin[] = []
  private stars: THREE.Points

  private canvas: HTMLCanvasElement

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas
    this.r = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: 'high-performance' })
    this.r.outputColorSpace = THREE.LinearSRGBColorSpace // the shaders write display colours
    this.r.autoClear = false
    this.r.setClearColor(0x04070a, 1)
    const loader = new THREE.TextureLoader()
    const an = Math.min(8, this.r.capabilities.getMaxAnisotropy())
    this.earth = new Earth(BASE, loader, an)
    this.valley = new Valley('/assets/web/', loader, an)
    this.sats = new Satellites(this.r, this.earth.sun.value, canvas.clientWidth < canvas.clientHeight * 0.8)
    this.stars = stars()
    this.scene.add(this.stars, this.earth.group, this.sats.group)
    this.resize()
    this.view = this.pose('orbit')
    addEventListener('resize', this.resize)
    new IntersectionObserver(([e]) => (this.seen = e.isIntersecting)).observe(canvas)
    addEventListener('pointermove', (e) => {
      if (e.pointerType === 'touch') return
      this.ptr.tx = (e.clientX / innerWidth) * 2 - 1
      this.ptr.ty = (e.clientY / innerHeight) * 2 - 1
    }, { passive: true })
    this.dragging()
  }

  private get tall() { return this.w / this.h < 0.8 }
  private get disc() { return this.tall ? this.w * 0.37 : Math.min(this.h * 0.3, this.w * 0.3) }

  private pose(s: Stop | 'disc'): View {
    const tall = this.tall
    if (s === 'disc') return { lat: 22, lon: -84, alt: Math.log(altForDisc(this.disc, this.h, FOV)), pitch: 0, shift: 0 }
    if (s === 'orbit') return { lat: 27, lon: -84, alt: Math.log(tall ? 1.3 : 0.95), pitch: 53, shift: tall ? 0.3 : 0.4 }
    if (s === 'storm') return { lat: tall ? 28 : 29, lon: tall ? -83.5 : -82.5, alt: Math.log(tall ? 1.05 : 0.72), pitch: 20, shift: 0.03 }
    if (s === 'state') return { lat: 35.2, lon: -79.9, alt: Math.log(tall ? 0.56 : Math.max(0.2, (0.172 * this.h) / this.w / 0.63)), pitch: 8, shift: 0.02 }
    return { lat: 35.59741, lon: -82.40087, alt: Math.log(9 / 6371), pitch: 0, shift: 0 }
  }

  async load(withIntro: boolean) {
    const jobs: Promise<unknown>[] = [this.earth.loadGlobe(this.w * this.dpr > 1100)]
    if (withIntro) {
      this.intro = new Intro()
      jobs.push(this.intro.load(BASE, new THREE.TextureLoader()))
    }
    await Promise.all(jobs)
    this.intro?.warm(this.r)
    this.earth.loadCounties().catch(() => {})
  }

  /** Without the opening it starts at the moment the still picture shows, so the two match. */
  start(opening: boolean) {
    if (!opening && this.intro) {
      this.intro.dispose()
      this.intro = null
    }
    this.t0 = performance.now() - (opening ? 0 : 8000)
    this.r.setAnimationLoop(this.frame)
  }
  freeze() { // reduced motion: one finished picture per change
    this.live = false
    this.held = 8
    this.r.setAnimationLoop(null)
    this.draw(this.held)
  }

  /** The opening: about five seconds, never more than three picture changes a second. */
  open(done: () => void) {
    const it = this.intro
    if (!it) return done()
    Object.assign(this.view, this.pose('disc'))
    const end = () => {
      it.dispose()
      this.intro = null
    }
    const tl = gsap.timeline()
    this.move = tl
    const n = SHOTS.length
    tl.to(it.play, { at: 0, duration: 0.6, ease: 'power2.out' })
    for (let i = 1; i < n; i++) tl.to(it.play, { at: i, duration: 0.31, ease: 'power1.inOut' }, i === 1 ? '+=0.35' : `+=${Math.max(0.05, 0.13 - i * 0.012)}`)
    tl.to(it.play, { out: 1, duration: 0.9, ease: 'power1.inOut' }, '+=0.12')
    tl.add(end)
    tl.to(this.view, { ...this.pose('orbit'), duration: 2.4, ease: 'power3.inOut' }, '-=0.35')
    tl.add(done, '-=1.25')
    this.skip = () => {
      tl.kill()
      if (this.intro) end()
      gsap.to(this.view, { ...this.pose('orbit'), duration: 1.1, ease: 'power3.out' })
      done()
    }
    return tl
  }
  skip: () => void = () => {}

  go(s: Stop, still = false) {
    if (s === this.stop) return
    const from = this.stop
    this.stop = s
    if (s !== 'orbit') this.earth.loadNest()
    this.move?.kill()
    this.spin.to = 0
    const v = this.pose(s)
    const val = this.valley
    if (still) {
      Object.assign(this.view, v)
      this.earth.even.value = AIR[s][0]
      this.earth.clear.value = AIR[s][1]
      const show = () => {
        val.fade.value = s === 'street' ? 1 : 0
        val.low = s === 'street' ? 1 : 0
        this.earth.loadNest()
        this.draw(this.held)
      }
      if (s === 'street') val.load().then(show).catch(() => {})
      else show()
      setTimeout(show, 900)
      setTimeout(show, 2500)
      return
    }
    const tl = (this.move = gsap.timeline())
    if (from === 'street') {
      tl.to(val, { low: 0, duration: 0.9, ease: 'power2.inOut' })
      tl.to(val.fade, { value: 0, duration: 0.5 }, '-=0.15')
    }
    const far = Math.abs(v.alt - this.view.alt)
    gsap.to(this.earth.even, { value: AIR[s][0], duration: 1.6, ease: 'power1.inOut', overwrite: true })
    gsap.to(this.earth.clear, { value: AIR[s][1], duration: 1.8, delay: s === 'state' ? 0.5 : 0, ease: 'power1.inOut', overwrite: true })
    if (s === 'street') {
      const got = val.load()
      // over the valley first, then straight down
      tl.to(this.view, { lat: v.lat, lon: v.lon, pitch: 0, shift: 0, duration: 1.7, ease: 'power2.inOut' })
      tl.to(this.view, { alt: v.alt, duration: 1.2 + far * 0.5, ease: 'power2.inOut' }, 0.25)
      tl.addPause('+=0', () => {
        got.then(() => tl.play()).catch(() => { this.stop = 'state'; this.onfail() })
      })
      tl.to(val.fade, { value: 1, duration: 0.7 })
      tl.to(val, { low: 1, duration: 2.6, ease: 'power2.inOut' }, '-=0.2')
    } else {
      tl.to(this.view, { ...v, duration: 1.4 + far * 0.35, ease: 'power2.inOut' })
    }
  }
  onfail: () => void = () => {}

  setPins(p: Pin[]) { this.pins = p; if (!this.live) this.draw(this.held) }

  private dragging() {
    let x = 0
    let on = false
    this.canvas.addEventListener('pointerdown', (e) => { on = true; x = e.clientX; this.canvas.setPointerCapture(e.pointerId) })
    this.canvas.addEventListener('pointermove', (e) => {
      if (!on) return
      this.spin.to = Math.max(-1.4, Math.min(1.4, this.spin.to - ((e.clientX - x) / this.w) * 1.6))
      x = e.clientX
      if (!this.live) { this.spin.v = this.spin.to; this.draw(this.held) }
    })
    const off = () => (on = false)
    this.canvas.addEventListener('pointerup', off)
    this.canvas.addEventListener('pointercancel', off)
  }

  private resize = () => {
    const b = this.canvas.parentElement!.getBoundingClientRect()
    this.w = Math.max(1, b.width)
    this.h = Math.max(1, b.height)
    this.dpr = Math.min(devicePixelRatio || 1, this.w < 700 ? 1.5 : 1.6, Math.sqrt(4.2e6 / (this.w * this.h)))
    this.r.setPixelRatio(this.dpr)
    this.r.setSize(this.w, this.h, false)
    if (this.view && !this.intro && !this.move?.isActive()) Object.assign(this.view, this.pose(this.stop))
    if (!this.live) this.draw(this.held)
  }

  private frame = () => {
    if (!this.seen || document.hidden) return
    const k = 0.045
    this.ptr.x += (this.ptr.tx - this.ptr.x) * k
    this.ptr.y += (this.ptr.ty - this.ptr.y) * k
    this.spin.v += (this.spin.to - this.spin.v) * 0.1
    this.draw((performance.now() - this.t0) / 1000)
  }

  private v = new THREE.Vector3()
  private draw(t: number) {
    const { w, h, view } = this
    const wide = 1 - Math.min(1, Math.max(0, (-view.alt - 0.2) / 3)) // pans fade out near the ground
    const v = { ...view, lon: view.lon + this.spin.v * 30 * wide + Math.sin(t * 0.05) * 1.6 * wide }
    place(this.cam, v, w, h, this.ptr.x * 0.03, this.ptr.y * 0.8)
    this.earth.update(t, view.alt, this.cam)
    this.sats.update(t, view.alt)
    this.stars.position.copy(this.cam.position)
    const near = this.stop === 'state' && !this.intro
    const lm = this.earth.counties.material as THREE.LineBasicMaterial
    const lineTo = this.earth.clear.value > 0.4 && view.alt > -3.6 ? 0.7 : 0
    lm.opacity += (lineTo - lm.opacity) * (this.live ? 0.08 : 1)
    this.earth.counties.visible = lm.opacity > 0.01

    this.r.clear()
    const f = this.valley.ready ? this.valley.fade.value : 0
    if (f < 1) this.r.render(this.scene, this.cam)
    if (f > 0) {
      this.valley.update(t, w, h, Math.exp(view.alt) * 6371, this.ptr.x, this.ptr.y, this.spin.v * 1.2)
      this.r.clearDepth()
      this.r.render(this.valley.scene, this.valley.cam)
    }
    if (this.intro) {
      this.intro.update(t, w, h, this.r.getPixelRatio(), this.disc)
      this.r.clearDepth()
      this.r.render(this.intro.scene, this.intro.cam)
    }
    const show = near && Math.abs(view.alt - this.pose('state').alt) < 0.5
    const kept: number[][] = []
    if (show) for (const p of this.pins) {
      ll(p.lat, p.lon, 1, this.v).project(this.cam)
      const x = (this.v.x * 0.5 + 0.5) * w
      kept.push([x - 2, x + 2, (-this.v.y * 0.5 + 0.5) * h])
    }
    for (const p of this.pins) {
      ll(p.lat, p.lon, 1, this.v).project(this.cam)
      const x = (this.v.x * 0.5 + 0.5) * w
      const y = (-this.v.y * 0.5 + 0.5) * h
      p.el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`
      if (show !== p.el.hasAttribute('data-on')) p.el.toggleAttribute('data-on', show)
      if (!show) continue
      // a label goes right, else left, else waits for the pointer
      const tw = (p.w ??= (p.el.firstElementChild as HTMLElement).offsetWidth)
      const fits = (x0: number) => x0 > 8 && x0 + tw < w - 8 && !kept.some((k) => x0 < k[1] + 6 && x0 + tw + 6 > k[0] && Math.abs(y - k[2]) < (k[1] - k[0] < 5 ? 22 : 38))
      const side = fits(x + 15) ? 'r' : fits(x - 15 - tw) ? 'l' : 'n'
      if (side !== 'n') kept.push([side === 'r' ? x + 15 : x - 15 - tw, side === 'r' ? x + 15 + tw : x - 15, y])
      if (p.el.dataset.side !== side) p.el.dataset.side = side
    }
  }
}

function stars() {
  const n = 1400
  const pos = new Float32Array(n * 3)
  const col = new Float32Array(n * 3)
  let s = 7
  const rnd = () => ((s = (s * 16807) % 2147483647) / 2147483647)
  for (let i = 0; i < n; i++) {
    const z = rnd() * 2 - 1
    const a = rnd() * Math.PI * 2
    const q = Math.sqrt(1 - z * z) * 9
    pos.set([q * Math.cos(a), z * 9, q * Math.sin(a)], i * 3)
    const b = 0.15 + 0.75 * rnd() ** 5
    col.set([b, b * 0.95, b * 0.85], i * 3)
  }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  g.setAttribute('color', new THREE.BufferAttribute(col, 3))
  const p = new THREE.Points(g, new THREE.PointsMaterial({ size: 1.6, sizeAttenuation: false, vertexColors: true, depthWrite: false }))
  p.renderOrder = -1
  return p
}
