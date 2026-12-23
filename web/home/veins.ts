// p5.js, only the parts this drawing uses
import P5 from 'p5/core'
import shape from 'p5/shape'
import color from 'p5/color'
import image from 'p5/image'
import math from 'p5/math'
import type p5 from 'p5'

const Ctor = P5 as unknown as { new (s: (p: p5) => void, el: HTMLElement): p5; registerAddon(a: unknown): void }
let wired = false
const DOTS = 42 // each photo is shown as 42 by 42 of its own pixels

/** The damage model drawn as a leaf: two photos at the tips, five FEMA levels
 * at the stem. Widths and the traffic into each level are the model's own
 * chances for this building (no damage 0, affected 0, minor 3, major 22,
 * destroyed 76 percent). The branching itself is a drawing, not the weights. */
interface N { x: number; y: number; up: number; kids: number[]; n: number; w: number }

export function veins(host: HTMLElement, photos: [string, string], odds: number[], still: boolean) {
  if (!wired) {
    wired = true
    for (const a of [shape, color, image, math]) (a as unknown as (p: unknown) => void)(P5)
    // the page describes the drawing itself, so p5's text output stays out
    Object.assign((P5 as { prototype: object }).prototype, { _addAccsOutput: () => false })
  }
  let run = true
  const io = new IntersectionObserver(([e]) => { run = e.isIntersecting })
  io.observe(host)

  return new Ctor((p) => {
    let W = 0, H = 0, tall = false
    let nodes: N[] = []
    let tips: number[] = []
    let loops: [number, number][] = []
    let rim: { x: number; y: number }[] = []
    let bed: p5.Graphics | null = null
    let ends: { x: number; y: number }[] = []
    let root = { x: 0, y: 0 }
    let frames: { x: number; y: number; s: number }[] = []
    const px: [number, number, number][][] = []
    interface Pulse { path: number[]; i: number; f: number; v: number; c: [number, number, number]; lvl: number; fly: number; x0: number; y0: number }
    let pulses: Pulse[] = []
    let last = 0
    const ptr = { x: -1, y: -1 }
    const track = (e: PointerEvent) => {
      const b = host.getBoundingClientRect()
      ptr.x = e.clientX - b.left
      ptr.y = e.clientY - b.top
    }
    host.addEventListener('pointermove', track, { passive: true })
    host.addEventListener('pointerdown', track, { passive: true })
    host.addEventListener('pointerleave', () => (ptr.x = ptr.y = -1))

    const size = () => {
      W = host.clientWidth
      H = host.clientHeight
      tall = W < 720
    }
    const line = (g: p5 | p5.Graphics, a: { x: number; y: number }, b: { x: number; y: number }, bend: number) => {
      const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2
      g.bezier(a.x, a.y, tall ? a.x : mx, tall ? my : a.y, tall ? b.x : mx + bend, tall ? my : b.y, b.x, b.y)
    }

    function grow() {
      p.randomSeed(11)
      // leaf coordinates: u along the leaf (tips to stem), v across it
      const at = (u: number, v: number) => (tall ? { x: v * W, y: u * H } : { x: u * W, y: v * H })
      const s = tall ? Math.min(W * 0.4, 170) : Math.min(H * 0.36, W * 0.2, 240)
      frames = tall
        ? [{ x: W * 0.27 - s / 2, y: 8, s }, { x: W * 0.73 - s / 2, y: 8, s }]
        : [{ x: W * 0.02, y: H * 0.27 - s / 2, s }, { x: W * 0.02, y: H * 0.73 - s / 2, s }]
      const u0 = tall ? (s + 22) / H : (W * 0.02 + s + 14) / W
      const u1 = tall ? 0.72 : 0.7
      root = at(u1, 0.5)
      ends = odds.map((_, i) => at(tall ? 0.9 : 0.86, tall ? 0.1 + i * 0.2 : 0.12 + i * 0.19))

      // a leaf: midrib, curved side veins, then fine ones that grow towards free
      // points in the blade (space colonisation)
      const span = u1 - u0
      const half = (u: number) => 0.47 * Math.pow(Math.max(0, Math.sin(Math.PI * Math.pow(u, 0.94))), 0.98)
      const on = (u: number, off: number) => {
        const q = at(u0 + span * u, 0.5 + off)
        const bow = Math.sin(u * 3.1 + 0.3) * 0.02
        return tall ? { x: q.x + bow * W, y: q.y } : { x: q.x, y: q.y + bow * H }
      }
      root = on(1, 0)
      const pull: { x: number; y: number }[] = []
      const count = tall ? 2600 : 6400
      while (pull.length < count) {
        const u = p.random(0.015, 0.985), v = p.random(-0.5, 0.5)
        if (Math.abs(v) < half(u) * 0.985) pull.push(on(u, v))
      }
      const step = tall ? 3.4 : 4.6
      const reach = tall ? 44 : 60
      nodes = [{ ...root, up: -1, kids: [], n: 0, w: 0 }]
      const run = (from: number, path: (k: number) => { x: number; y: number }, len: number) => {
        let up = from
        for (let d = step; d < len; d += step) {
          nodes.push({ ...path(d / len), up, kids: [], n: 0, w: 0 })
          up = nodes.length - 1
        }
      }
      const long = (tall ? H : W) * span
      const wide = tall ? W : H
      run(0, (k) => on(1 - k, 0), long)
      const rib = nodes.length
      const pairs = tall ? 9 : 12
      for (let i = 0; i < pairs * 2; i++) {
        const side = i % 2 ? 1 : -1
        const u = 0.955 - (0.83 * (i + 0.5)) / (pairs * 2) - p.random(0.006)
        const from = Math.min(rib - 1, Math.max(1, Math.round((1 - u) * (rib - 1))))
        const lean = 0.25 * Math.min(1, u * 1.6)
        const end = u - lean
        const far = half(Math.max(0.02, end)) * 0.93
        const len = Math.hypot(lean * long, far * wide) * 1.06
        run(from, (k) => {
          const uu = u - lean * (0.55 * k + 0.45 * k * k * k)
          return on(uu, side * Math.min(far * Math.sin((k * Math.PI) / 2) ** 0.94, half(uu) * 0.95))
        }, len)
      }
      const cell = 20
      const grid = new Map<string, number[]>()
      const put = (i: number) => {
        const k = `${Math.floor(nodes[i].x / cell)},${Math.floor(nodes[i].y / cell)}`
        const g = grid.get(k)
        if (g) g.push(i)
        else grid.set(k, [i])
      }
      nodes.forEach((_, i) => put(i))
      const near = (q: { x: number; y: number }) => {
        let best = -1, bd = reach * reach
        const cx = Math.floor(q.x / cell), cy = Math.floor(q.y / cell)
        const R = Math.ceil(reach / cell)
        for (let r = 0; r <= R; r++) {
          for (let i = -r; i <= r; i++)
            for (let j = -r; j <= r; j++) {
              if (Math.max(Math.abs(i), Math.abs(j)) !== r) continue
              for (const n of grid.get(`${cx + i},${cy + j}`) ?? []) {
                const d = (nodes[n].x - q.x) ** 2 + (nodes[n].y - q.y) ** 2
                if (d < bd) { bd = d; best = n }
              }
            }
          if (best >= 0 && bd < (r * cell) ** 2) break
        }
        return [best, Math.sqrt(bd)] as const
      }
      let free = pull
      const made: number[] = []
      for (let it = 0; it < 46 && free.length; it++) {
        const want = new Map<number, [number, number]>()
        const keep: typeof free = []
        for (const q of free) {
          const [n, d] = near(q)
          if (n < 0) continue
          if (d < step * 1.35) continue
          keep.push(q)
          const w = want.get(n) ?? [0, 0]
          w[0] += (q.x - nodes[n].x) / d
          w[1] += (q.y - nodes[n].y) / d
          want.set(n, w)
        }
        free = keep
        for (const [n, [dx, dy]] of want) {
          if ((made[n] = (made[n] ?? 0) + 1) > 3) continue // a vein forks, it does not bunch up
          const m = Math.hypot(dx, dy) || 1
          nodes.push({ x: nodes[n].x + (dx / m) * step, y: nodes[n].y + (dy / m) * step, up: n, kids: [], n: 0, w: 0 })
          put(nodes.length - 1)
        }
      }
      nodes.forEach((n, i) => { if (n.up >= 0) nodes[n.up].kids.push(i) })
      // each vein carries what its branches carry
      for (let i = nodes.length - 1; i >= 0; i--) {
        if (!nodes[i].kids.length) nodes[i].n += 1
        if (nodes[i].up >= 0) nodes[nodes[i].up].n += nodes[i].n
      }
      const top = nodes[0].n
      tips = nodes.flatMap((n, i) => (n.kids.length ? [] : [i]))
      for (const n of nodes) n.w = 0.45 + 7 * Math.pow(n.n / top, 0.56)
      // the finest veins close into loops, as a leaf's do
      loops = []
      for (const i of tips) {
        const n = nodes[i]
        let best = -1, bd = (step * 3.4) ** 2
        const cx = Math.floor(n.x / cell), cy = Math.floor(n.y / cell)
        for (let gx = cx - 1; gx <= cx + 1; gx++)
          for (let gy = cy - 1; gy <= cy + 1; gy++)
            for (const j of grid.get(`${gx},${gy}`) ?? []) {
              let a = i, kin = false
              for (let h = 0; h < 7 && a >= 0; h++) { if (a === j) kin = true; a = nodes[a].up }
              if (kin) continue
              const d = (nodes[j].x - n.x) ** 2 + (nodes[j].y - n.y) ** 2
              if (d < bd) { bd = d; best = j }
            }
        if (best >= 0) loops.push([i, best])
      }
      rim = Array.from({ length: 121 }, (_, i) => { const k = i / 60; const u = k <= 1 ? k : 2 - k; return on(u, (k <= 1 ? 1 : -1) * half(u)) })
      paint()
      pulses = []
      if (still) for (let i = 0; i < 160; i++) { const q = spawn(); q.fly = 1; q.i = Math.floor(p.random(q.path.length - 1)); pulses.push(q) }
    }

    function paint() {
      bed?.remove()
      const g = (bed = p.createGraphics(W, H))
      g.pixelDensity(Math.min(2, devicePixelRatio || 1))
      g.clear()
      g.noFill()
      g.strokeCap(p.ROUND)
      g.fill(110, 175, 255, 34)
      g.stroke(190, 220, 255, 120)
      g.strokeWeight(1)
      g.beginShape()
      for (const q of rim) g.vertex(q.x, q.y)
      g.endShape(p.CLOSE)
      g.noFill()
      g.stroke(200, 226, 255, 105)
      g.strokeWeight(0.6)
      for (const [i, j] of loops) g.line(nodes[i].x, nodes[i].y, nodes[j].x, nodes[j].y)
      for (const pass of [0, 1]) {
        for (const n of nodes) {
          if (n.up < 0) continue
          const u = nodes[n.up]
          if (!pass && n.w < 1.4) continue
          if (pass) g.stroke(228, 242, 255, 135 + 120 * Math.min(1, n.w / 2.2))
          else g.stroke(110, 170, 255, 26)
          g.strokeWeight(pass ? n.w : n.w * 3.4 + 2)
          g.line(n.x, n.y, u.x, u.y)
        }
        odds.forEach((o, i) => {
          if (pass) g.stroke(226, 241, 255, o ? 250 : 70)
          else g.stroke(110, 170, 255, 26)
          const w = Math.max(0.8, 7.5 * Math.pow(o, 0.6))
          g.strokeWeight(pass ? w : w * 3 + 2)
          line(g, root, ends[i], 0)
        })
      }
      frames.forEach((f, k) => {
        const n = DOTS
        const c = f.s / n
        g.noStroke()
        for (let y = 0; y < n; y++)
          for (let x = 0; x < n; x++) {
            const [r, gg, b] = px[k]?.[y * n + x] ?? [90, 130, 190]
            g.fill(r, gg, b)
            g.circle(f.x + (x + 0.5) * c, f.y + (y + 0.5) * c, c * 0.92)
          }
        g.noFill()
      })
    }

    function spawn(tip = tips[Math.floor(p.random(tips.length))]): Pulse {
      const path = [tip]
      while (nodes[path[path.length - 1]].up >= 0) path.push(nodes[path[path.length - 1]].up)
      let r = p.random(), lvl = odds.length - 1
      for (let i = 0; i < odds.length; i++) { r -= odds[i]; if (r <= 0) { lvl = i; break } }
      const k = p.random() < 0.5 ? 0 : 1
      const n = Math.floor(p.random(DOTS * DOTS))
      const c = px[k]?.[n] ?? [255, 240, 210]
      const f = frames[k]
      const d = f.s / DOTS
      return { path, i: 0, f: 0, v: p.random(0.7, 1.35), c, lvl, fly: 0, x0: f.x + ((n % DOTS) + 0.5) * d, y0: f.y + (Math.floor(n / DOTS) + 0.5) * d }
    }

    const sample = async (url: string) => {
      const im = new Image()
      im.src = url
      await im.decode()
      const c = document.createElement('canvas')
      c.width = c.height = DOTS
      const x = c.getContext('2d', { willReadFrequently: true })!
      x.drawImage(im, 0, 0, DOTS, DOTS)
      const d = x.getImageData(0, 0, DOTS, DOTS).data
      return Array.from({ length: DOTS * DOTS }, (_, i) => [d[i * 4], d[i * 4 + 1], d[i * 4 + 2]] as [number, number, number])
    }

    p.setup = () => {
      size()
      p.createCanvas(W, H)
      p.pixelDensity(Math.min(2, devicePixelRatio || 1))
      p.frameRate(60)
      grow()
      Promise.all(photos.map(sample)).then((a) => { px.push(...a); paint(); if (still) p.redraw() }).catch(() => {})
      if (still) p.noLoop()
      let wait = 0
      new ResizeObserver(() => {
        clearTimeout(wait)
        wait = window.setTimeout(() => {
          if (host.clientWidth === W && host.clientHeight === H) return
          size(); p.resizeCanvas(W, H); grow(); if (still) p.redraw()
        }, 160)
      }).observe(host)
    }

    p.draw = () => {
      if (!run && !still) return
      const now = performance.now()
      const dt = Math.min(50, now - last)
      last = now
      p.clear()
      if (bed) p.image(bed, 0, 0, W, H)
      // light where the pointer is
      const r = 90
      const over = ptr.x >= 0
      if (over) {
        p.strokeCap(p.ROUND)
        for (const n of nodes) {
          if (n.up < 0) continue
          const d = Math.hypot(n.x - ptr.x, n.y - ptr.y)
          if (d > r) continue
          p.stroke(255, 196, 120, 230 * (1 - d / r))
          p.strokeWeight(n.w + 1.4)
          p.line(n.x, n.y, nodes[n.up].x, nodes[n.up].y)
          if (!n.kids.length && pulses.length < 760 && p.random() < 0.02) { const q = spawn(nodes.indexOf(n)); q.fly = 1; pulses.push(q) }
        }
      }
      if (!still) for (let i = 0; i < 3; i++) if (pulses.length < (tall ? 260 : 620)) pulses.push(spawn())
      p.noStroke()
      pulses = pulses.filter((q) => {
        const end = q.path.length - 1
        let x: number, y: number, s = 2.2
        if (q.fly < 1) {
          // a pixel lifts off its photo and lands on the blade
          q.fly += (dt / 1700) * q.v
          const e = Math.min(1, q.fly)
          const m = e * e * (3 - 2 * e)
          const a = nodes[q.path[0]]
          const arc = Math.sin(m * Math.PI) * (tall ? 14 : 34) * (q.v - 1) * 2.4
          p.fill(Math.min(255, q.c[0] + 50), Math.min(255, q.c[1] + 45), Math.min(255, q.c[2] + 40))
          p.circle(q.x0 + (a.x - q.x0) * m + (tall ? arc : 0), q.y0 + (a.y - q.y0) * m + (tall ? 0 : arc), 4.6 - 1.8 * m)
          return true
        }
        if (q.i < end) {
          if (!still) q.f += (dt / 16) * q.v * (0.3 + 0.4 * (q.i / end))
          while (q.f >= 1 && q.i < end) { q.f -= 1; q.i++ }
          const a = nodes[q.path[q.i]], b = nodes[q.path[Math.min(end, q.i + 1)]]
          x = a.x + (b.x - a.x) * q.f
          y = a.y + (b.y - a.y) * q.f
          s = 1.7 + a.w * 0.32
        } else {
          q.f += dt / 900
          if (q.f >= 1) return false
          const a = root, b = ends[q.lvl]
          const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2
          x = p.bezierPoint(a.x, tall ? a.x : mx, tall ? b.x : mx, b.x, q.f)
          y = p.bezierPoint(a.y, tall ? my : a.y, tall ? my : b.y, b.y, q.f)
          s = 3.6
        }
        p.fill(255, 150, 70, 70)
        p.circle(x, y, s * 2.3)
        p.fill(Math.min(255, q.c[0] + 90), Math.min(255, q.c[1] + 70), Math.min(255, q.c[2] + 30))
        p.circle(x, y, s)
        return true
      })
    }
  }, host)
}
